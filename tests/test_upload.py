"""Публикация через браузер и скачивание с другого экземпляра."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rangebox.app import create_app


def test_share(tmp_path: Path) -> None:
    """Проверить доступ гостя к публикации и защиту от перезаписи.

    Args:
        tmp_path: Изолированная временная папка теста.
    """
    owner = TestClient(create_app(tmp_path), client=("127.0.0.1", 5000))
    guest = TestClient(create_app(tmp_path), client=("192.168.31.25", 5000))
    params = {"name": "данные 01.csv"}
    assert guest.get("/api/files").json() == []
    assert guest.put("/api/files", params=params, content=b"x").status_code == 403
    result = owner.put("/api/files", params=params, content=b"abcdef")
    assert result.status_code == 201
    assert guest.get("/api/files").json() == [result.json()]
    assert owner.put("/api/files", params=params, content=b"other").status_code == 409
    url = result.json()["url"]
    assert guest.get(url).content == b"abcdef"
    assert guest.get(url, headers={"Range": "bytes=2-"}).content == b"cdef"
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("name", ["../file", ".env", "a/b", "a:stream", "CON.txt", "a.", "x" * 260])
def test_bad_name(tmp_path: Path, name: str) -> None:
    """Проверить отказ до создания файла с недопустимым именем.

    Args:
        tmp_path: Изолированная временная папка теста.
        name: Проверяемое недопустимое имя.
    """
    owner = TestClient(create_app(tmp_path), client=("127.0.0.1", 5000))
    assert owner.put("/api/files", params={"name": name}, content=b"x").status_code == 400
    assert not list(tmp_path.iterdir())
