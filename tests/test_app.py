from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import anyio
import pytest
from fastapi.testclient import TestClient

from rangebox.app import create_app
from rangebox.transfer import CHUNK_SIZE, stream_bytes


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    (tmp_path / "данные.csv").write_bytes(b"abcdefghij")
    (tmp_path / "empty.bin").touch()
    (tmp_path / ".hidden").touch()
    (tmp_path / "nested").mkdir()
    with TestClient(create_app(tmp_path)) as browser:
        yield browser


def get_url(client: TestClient, name: str = "данные.csv") -> str:
    return next(str(row["url"]) for row in client.get("/api/files").json() if row["name"] == name)


def test_catalog_and_assets(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/").status_code == 200
    assert client.get("/static/site.css").status_code == 200
    assert {row["name"] for row in client.get("/api/files").json()} == {"данные.csv", "empty.bin"}


def test_resume_reconstructs_body(client: TestClient) -> None:
    url = get_url(client)
    full = client.get(url)
    head = client.head(url, headers={"Range": "bytes=1-2"})
    assert full.status_code == head.status_code == 200
    assert full.headers["content-length"] == head.headers["content-length"] == "10"
    assert head.headers["accept-ranges"] == "bytes"
    assert head.content == b""
    assert "filename*=UTF-8''" in full.headers["content-disposition"]
    first = client.get(url, headers={"Range": "bytes=0-3"})
    rest = client.get(url, headers={"Range": "bytes=4-", "If-Range": full.headers["etag"]})
    assert first.status_code == rest.status_code == 206
    assert rest.headers["content-range"] == "bytes 4-9/10"
    assert rest.headers["content-length"] == "6"
    assert first.content + rest.content == full.content == b"abcdefghij"


def test_stale_or_weak_validator_returns_whole_file(client: TestClient) -> None:
    url = get_url(client)
    etag = client.head(url).headers["etag"]
    for validator in ('"old"', f"W/{etag}"):
        response = client.get(url, headers={"Range": "bytes=5-", "If-Range": validator})
        assert response.status_code == 200
        assert response.content == b"abcdefghij"


def test_unsatisfiable_and_empty(client: TestClient) -> None:
    for name, size in [("данные.csv", 10), ("empty.bin", 0)]:
        url = get_url(client, name)
        response = client.get(url, headers={"Range": "bytes=10-"})
        assert response.status_code == 416
        assert response.headers["content-range"] == f"bytes */{size}"
        assert response.content == b""
    assert client.get(get_url(client, "empty.bin")).content == b""


def test_missing_or_removed_file(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/files/" + "0" * 64).status_code == 404
    url = get_url(client)
    (tmp_path / "данные.csv").unlink()
    assert client.get(url).status_code == 404


def test_browser_playback_is_restricted_to_known_formats(tmp_path: Path) -> None:
    (tmp_path / "demo.mp4").write_bytes(b"demo")
    (tmp_path / "x.html").write_text("<b>Demo</b>", encoding="utf-8")
    with TestClient(create_app(tmp_path)) as client:
        video = client.get(get_url(client, "demo.mp4") + "?inline=true")
        html = client.get(get_url(client, "x.html") + "?inline=true")
        assert video.headers["content-type"] == "video/mp4"
        assert video.headers["content-disposition"].startswith("inline")
        assert html.headers["content-type"] == "application/octet-stream"
        assert html.headers["content-disposition"].startswith("attachment")


def test_stream_reads_bounded_blocks(tmp_path: Path) -> None:
    path = tmp_path / "big.bin"
    payload = b"a" * (CHUNK_SIZE + 7) + b"tail"
    path.write_bytes(payload)

    async def collect() -> None:
        async with await anyio.open_file(path, "rb") as file:
            blocks = [block async for block in stream_bytes(file, 2, CHUNK_SIZE + 5)]
        assert list(map(len, blocks)) == [CHUNK_SIZE, 5]
        assert b"".join(blocks) == payload[2 : CHUNK_SIZE + 7]

    anyio.run(collect)


def test_open_error_returns_service_unavailable(client: TestClient) -> None:
    url = get_url(client)
    with patch("rangebox.transfer.anyio.open_file", side_effect=PermissionError):
        assert client.get(url).status_code == 503
