"""Проверить докачку по HTTP и посчитать SHA-256 двух копий."""

import argparse
import hashlib
import logging
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)
CHUNK = 64 * 1024


class Hasher(Protocol):
    """Операция обновления состояния хеша."""

    def update(self, data: bytes, /) -> None:
        """Добавить блок к текущему состоянию хеша.

        Args:
            data: Очередная порция содержимого HTTP-ответа.
        """


def hash_response(
    client: httpx.Client, url: str, headers: dict[str, str], expected: int, digest: Hasher
) -> None:
    """Обновить хеш по блокам HTTP-ответа с ожидаемым статусом.

    Args:
        client: Клиент с базовым адресом сервиса.
        url: Путь к опубликованному файлу.
        headers: Заголовки полного или частичного запроса.
        expected: Ожидаемый код HTTP.
        digest: Обновляемое состояние хеша.

    Raises:
        RuntimeError: Полученный статус отличается от ожидаемого.
        httpx.HTTPError: Запрос или чтение ответа завершились ошибкой.
    """
    with client.stream("GET", url, headers=headers) as response:
        if response.status_code != expected:
            raise RuntimeError(f"Ожидался HTTP {expected}, получен HTTP {response.status_code}")
        for block in response.iter_bytes(CHUNK):
            digest.update(block)


def main() -> None:
    """Сравнить SHA-256 полной копии и двух последовательных диапазонов.

    Raises:
        SystemExit: Некорректные аргументы, неподходящий файл или несовпадение хешей.
        RuntimeError: Сервер вернул неожиданный статус скачивания.
        httpx.HTTPError: Не удалось получить каталог, метаданные или содержимое.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--name", default="measurements.csv")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    with httpx.Client(base_url=args.base, timeout=30) as client:
        listing = client.get("/api/files")
        listing.raise_for_status()
        url: str | None = next(
            (entry["url"] for entry in listing.json() if entry["name"] == args.name), None
        )
        if url is None:
            raise SystemExit(f"Файл {args.name} отсутствует в каталоге")
        metadata = client.head(url)
        metadata.raise_for_status()
        size = int(metadata.headers["content-length"])
        etag = metadata.headers["etag"]
        split = size // 2
        if split < 1:
            raise SystemExit("Для проверки нужны хотя бы два байта")

        complete, resumed = hashlib.sha256(), hashlib.sha256()
        hash_response(client, url, {}, 200, complete)
        hash_response(
            client, url, {"Range": f"bytes=0-{split - 1}", "If-Range": etag}, 206, resumed
        )
        hash_response(client, url, {"Range": f"bytes={split}-", "If-Range": etag}, 206, resumed)
        if complete.digest() != resumed.digest():
            raise SystemExit("SHA-256 не совпал")
        logger.info("Получено %d байт: HTTP 200 совпал с двумя частями HTTP 206", size)
        logger.info("SHA-256 %s", complete.hexdigest())


if __name__ == "__main__":
    main()
