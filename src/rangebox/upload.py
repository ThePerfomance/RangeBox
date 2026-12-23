"""Потоковая запись в скрытый файл с атомарной публикацией."""

import os
import re
import uuid
from pathlib import Path, PureWindowsPath

import anyio
from fastapi import HTTPException, Request

from rangebox.catalog import PublishedFile


def can_upload(request: Request) -> bool:
    """Проверить адрес клиента и имя хоста перед записью.

    Args:
        request: Прямой запрос к экземпляру приложения.

    Returns:
        True для локального клиента или настроенного шлюза Docker с локальным Host.
    """
    if request.client is None:
        return False
    peer = request.client.host
    host = request.url.hostname
    if peer in {"127.0.0.1", "::1"}:
        return host in {"localhost", "127.0.0.1", "::1", "testserver"}
    # Только для порта Docker, опубликованного на 127.0.0.1.
    gateway = os.getenv("RANGEBOX_UPLOAD_GATEWAY")
    return bool(gateway) and peer == gateway and host in {"localhost", "127.0.0.1", "::1"}


async def publish(request: Request, root: Path, name: str) -> tuple[PublishedFile, int]:
    """Записать поток во временный файл и опубликовать его под свободным именем.

    Args:
        request: PUT-запрос с необработанным телом файла.
        root: Папка с поддержкой жёстких ссылок.
        name: Имя файла без компонентов пути.

    Returns:
        Запись публикации и число записанных байтов.

    Raises:
        HTTPException: Неверное имя (400), запрет записи (403), конфликт (409) или ошибка диска (503).
        ClientDisconnect: Клиент прервал отправку тела запроса.
    """
    if not can_upload(request):
        raise HTTPException(403, "Загрузка доступна только на компьютере сервера")
    if (
        not name
        or name.startswith(".")
        or name != name.strip()
        or name.endswith(".")
        or len(name.encode()) > 240
        or PureWindowsPath(name).is_reserved()
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
    ):
        raise HTTPException(400, "Выберите другое имя без служебных символов")
    temporary = root / f".{uuid.uuid4().hex}.part"
    final = root / name
    size = 0
    try:
        await anyio.Path(root).mkdir(parents=True, exist_ok=True)
        try:
            async with await anyio.open_file(temporary, "xb") as output:
                async for block in request.stream():
                    size += await output.write(block)
            await anyio.to_thread.run_sync(os.link, temporary, final)
        finally:
            with anyio.CancelScope(shield=True):
                await anyio.Path(temporary).unlink(missing_ok=True)
    except FileExistsError as exc:
        raise HTTPException(409, "Такой файл уже есть. Переименуйте новый файл.") from exc
    except OSError as exc:
        raise HTTPException(
            503, "Ошибка записи. Проверьте свободное место и права каталога."
        ) from exc
    return PublishedFile.from_path(final), size
