"""HTTP-ответ с ограниченным буфером и владением файловым дескриптором."""

import hashlib
import logging
import os
import stat
from collections.abc import AsyncIterator
from typing import IO, override
from urllib.parse import quote

import anyio
from opentelemetry.trace import Tracer
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.types import Receive, Scope, Send

from rangebox.catalog import PublishedFile
from rangebox.ranges import ByteRange, UnsatisfiableRange, select_range

CHUNK_SIZE = 64 * 1024
VIDEO_TYPES = {".mp4": "video/mp4", ".webm": "video/webm"}
logger = logging.getLogger("uvicorn.error.rangebox")


async def stream_bytes(
    file: anyio.AsyncFile[bytes], start: int, count: int
) -> AsyncIterator[bytes]:
    """Передать выбранный участок файла блоками до 64 КиБ.

    Args:
        file: Открытый двоичный файл с исходной позицией в начале.
        start: Смещение первого байта от начала файла.
        count: Количество байтов для передачи.

    Yields:
        Очередной блок в пределах запрошенного участка.

    Raises:
        OSError: Ошибка ввода-вывода или преждевременное окончание файла.
    """
    if start:
        await file.seek(start)
    while count:
        block = await file.read(min(CHUNK_SIZE, count))
        if not block:
            raise OSError("Published file ended before the advertised length")
        count -= len(block)
        yield block


def _file_stat(file: IO[bytes]) -> os.stat_result:
    """Получить метаданные по открытому дескриптору.

    Args:
        file: Открытый двоичный файл.

    Returns:
        Снимок метаданных того объекта, из которого читается ответ.

    Raises:
        OSError: Система не смогла прочитать метаданные.
    """
    return os.fstat(file.fileno())


def _etag(info: os.stat_result) -> str:
    """Сформировать валидатор версии из метаданных открытого файла.

    Args:
        info: Результат fstat с размером, идентификатором и временными метками.

    Returns:
        Значение ETag в двойных кавычках для сравнения с If-Range.
    """
    version = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return f'"{hashlib.sha256(repr(version).encode()).hexdigest()}"'


class DownloadResponse(Response):
    """Открывает файл перед отправкой заголовков и закрывает при завершении."""

    def __init__(self, entry: PublishedFile, preview: bool, tracer: Tracer) -> None:
        """Сохранить параметры ответа до начала отправки.

        Args:
            entry: Запись выбранного файла.
            preview: Признак запроса на встроенный просмотр видео.
            tracer: Трассировщик операции передачи.
        """
        super().__init__()
        self.entry = entry
        self.preview = preview
        self.tracer = tracer

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Отправить ответ ASGI и закрыть файл даже при отмене передачи.

        Args:
            scope: Метод, заголовки и другие данные HTTP-запроса.
            receive: Канал входящих событий ASGI.
            send: Канал отправки заголовков и тела клиенту.

        Raises:
            OSError: Ошибка чтения метаданных или содержимого открытого файла.
        """
        if await anyio.to_thread.run_sync(self.entry.metadata) is None:
            await JSONResponse({"detail": "Файл не найден"}, status_code=404)(scope, receive, send)
            return
        try:
            file = await anyio.open_file(self.entry.path, mode="rb")
        except FileNotFoundError:
            await JSONResponse({"detail": "Файл не найден"}, status_code=404)(scope, receive, send)
            return
        except OSError:
            logger.warning("file_open_failed id=%s", self.entry.id)
            error = JSONResponse({"detail": "Файл временно недоступен"}, status_code=503)
            await error(scope, receive, send)
            return

        with self.tracer.start_as_current_span("file.transfer") as span:
            span.set_attribute("file.id", self.entry.id)
            try:
                info = await anyio.to_thread.run_sync(_file_stat, file.wrapped)
                response = self._prepare(scope, file, info)
                span.set_attribute("http.response.status_code", response.status_code)
                span.set_attribute("file.response_length", int(response.headers["content-length"]))
                logger.info(
                    "file_response id=%s status=%d bytes=%s",
                    self.entry.id,
                    response.status_code,
                    response.headers["content-length"],
                )
                await response(scope, receive, send)
            except ClientDisconnect:
                span.add_event("client_disconnected")
                logger.debug("client_disconnected id=%s", self.entry.id)
            finally:
                with anyio.CancelScope(shield=True):
                    await file.aclose()

    def _prepare(
        self, scope: Scope, file: anyio.AsyncFile[bytes], info: os.stat_result
    ) -> Response:
        """Выбрать статус, заголовки и тело для открытого файла.

        Args:
            scope: Контекст ASGI с методом и исходными заголовками.
            file: Дескриптор для ленивого чтения тела.
            info: Метаданные того же дескриптора.

        Returns:
            Ответ с метаданными, потоком байтов или статусом ошибки.
        """
        if not stat.S_ISREG(info.st_mode):
            return Response(status_code=404)

        size = info.st_size
        media = VIDEO_TYPES.get(self.entry.path.suffix.lower()) if self.preview else None
        disposition = "inline" if media else "attachment"
        etag = _etag(info)
        encoded = quote(self.entry.path.name, safe="")
        base = {
            "accept-ranges": "bytes",
            "etag": etag,
            "cache-control": "no-store",
            "x-content-type-options": "nosniff",
            "content-disposition": f"{disposition}; filename*=UTF-8''{encoded}",
        }
        headers = Headers(scope=scope)
        if scope["method"] == "HEAD":
            return Response(
                headers={**base, "content-length": str(size)},
                media_type=media or "application/octet-stream",
            )

        selected: ByteRange | None = None
        if headers.getlist("if-range") in ([], [etag]):
            try:
                raw = headers.getlist("range")
                selected = select_range(",".join(raw) if raw else None, size)
            except UnsatisfiableRange:
                return Response(
                    status_code=416,
                    headers={**base, "content-range": f"bytes */{size}"},
                )

        status, start, count = 200, 0, size
        if selected is not None:
            status, start, count = 206, selected.start, selected.length
            base["content-range"] = f"bytes {start}-{selected.end}/{size}"
        return StreamingResponse(
            stream_bytes(file, start, count),
            status_code=status,
            headers={**base, "content-length": str(count)},
            media_type=media or "application/octet-stream",
        )
