"""Маршруты FastAPI и подключение зависимостей сервиса."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.trace import Tracer, get_tracer
from pydantic import BaseModel

from rangebox.catalog import Catalog
from rangebox.transfer import VIDEO_TYPES, DownloadResponse
from rangebox.upload import can_upload, publish

_ASSETS = Path(__file__).parent / "web"


class FileItem(BaseModel):
    """Метаданные файла для каталога и браузера."""

    id: str
    name: str
    size: int
    url: str
    preview: bool


def create_app(root: Path | None = None, tracer: Tracer | None = None) -> FastAPI:
    """Собрать приложение с каталогом и трассировкой.

    Args:
        root: Каталог публикаций. По умолчанию берётся RANGEBOX_DATA или data.
        tracer: Внешний трассировщик. При его отсутствии используется настройка RANGEBOX_TRACE.

    Returns:
        Приложение FastAPI с маршрутами каталога, публикации и скачивания.
    """
    folder = root if root is not None else Path(os.environ.get("RANGEBOX_DATA", "data"))
    folder = folder.resolve()
    share_base = os.getenv("RANGEBOX_SHARE_URL", "").rstrip("/")
    provider: TracerProvider | None = None
    if tracer is None and os.environ.get("RANGEBOX_TRACE") == "console":
        provider = TracerProvider(resource=Resource.create({"service.name": "rangebox"}))
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        tracer = provider.get_tracer("rangebox")
    transfer_tracer = tracer if tracer is not None else get_tracer("rangebox")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        """Завершить работу собственного провайдера трассировки при остановке.

        Args:
            _: Экземпляр FastAPI, переданный менеджером жизненного цикла.

        Yields:
            Управление серверу на время обслуживания запросов.
        """
        try:
            yield
        finally:
            if provider is not None:
                provider.shutdown()

    app = FastAPI(title="Perfxmance Relay", version="1.0.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=_ASSETS / "static"), name="static")
    templates = Jinja2Templates(directory=_ASSETS)

    def file_items() -> list[FileItem]:
        """Подготовить актуальный список файлов для HTML и JSON.

        Returns:
            Метаданные доступных файлов в порядке отображения.
        """
        files = []
        for entry in Catalog(folder).entries():
            size = entry.metadata()
            if size is not None:
                files.append(
                    FileItem(
                        id=entry.id,
                        name=entry.path.name,
                        size=size,
                        url=f"/files/{entry.id}",
                        preview=entry.path.suffix.lower() in VIDEO_TYPES,
                    )
                )
        return files

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home(request: Request) -> Response:
        """Отобразить каталог с доступными клиенту действиями.

        Args:
            request: Запрос страницы с адресом клиента и заголовком Host.

        Returns:
            HTML-каталог с формой отправки для локального клиента.
        """
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "files": file_items(),
                "owner": can_upload(request),
                "share_base": share_base if can_upload(request) else "",
            },
        )

    @app.put("/api/files", status_code=201)
    async def upload(request: Request, name: str) -> FileItem:
        """Опубликовать один файл из тела PUT-запроса.

        Args:
            request: Запрос с потоком байтов файла.
            name: Имя публикации из строки запроса.

        Returns:
            Метаданные созданного файла для ответа со статусом 201.

        Raises:
            HTTPException: Клиенту запрещена запись, имя неверно или занято либо запись не удалась.
        """
        entry, size = await publish(request, folder, name)
        return FileItem(
            id=entry.id,
            name=name,
            size=size,
            url=f"/files/{entry.id}",
            preview=entry.path.suffix.lower() in VIDEO_TYPES,
        )

    @app.get("/healthz")
    def health() -> dict[str, str]:
        """Подтвердить доступность HTTP-процесса без обращения к диску.

        Returns:
            Словарь со значением ok в поле status.
        """
        return {"status": "ok"}

    @app.get("/api/files")
    def list_files() -> list[FileItem]:
        """Перечислить публикации, доступные на момент запроса.

        Returns:
            Список записей каталога с относительными ссылками на скачивание.
        """
        return file_items()

    @app.get(
        "/files/{file_id}",
        response_class=Response,
        responses={
            200: {"description": "Полный файл"},
            206: {"description": "Частичное содержимое"},
            404: {"description": "Файл не найден"},
            416: {"description": "Недостижимый диапазон"},
            503: {"description": "Файл временно недоступен"},
        },
    )
    @app.head("/files/{file_id}", response_class=Response)
    def download(
        file_id: str,
        inline: bool = False,
        range_header: Annotated[str | None, Header(alias="Range")] = None,
        if_range: Annotated[str | None, Header(alias="If-Range")] = None,
    ) -> Response:
        """Выбрать публикацию для GET или HEAD.

        Args:
            file_id: Ключ из каталога публикаций.
            inline: Запрос встроенного просмотра поддерживаемого видео.
            range_header: Значение Range для схемы API. Обработчик читает все заголовки из ASGI.
            if_range: Валидатор If-Range, который обработчик сверяет после открытия файла.

        Returns:
            ASGI-ответ, открывающий файл при отправке.

        Raises:
            HTTPException: В каталоге отсутствует запрошенный ключ.
        """
        entry = Catalog(folder).get(file_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Файл не найден")
        return DownloadResponse(entry, inline, transfer_tracer)

    return app
