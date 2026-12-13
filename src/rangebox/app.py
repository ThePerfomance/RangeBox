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
    """Собрать приложение с каталогом, шаблоном и трассировкой."""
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
        try:
            yield
        finally:
            if provider is not None:
                provider.shutdown()

    app = FastAPI(title="RangeBox", version="1.0.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=_ASSETS / "static"), name="static")
    templates = Jinja2Templates(directory=_ASSETS)

    def file_items() -> list[FileItem]:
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
        """Опубликовать тело запроса под новым именем с локального компьютера."""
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
        return {"status": "ok"}

    @app.get("/api/files")
    def list_files() -> list[FileItem]:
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
        """Скачать файл или узнать его метаданные через HEAD."""
        entry = Catalog(folder).get(file_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Файл не найден")
        return DownloadResponse(entry, inline, transfer_tracer)

    return app
