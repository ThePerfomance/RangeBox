"""Проверка собранного Docker-образа по сети с помощью Testcontainers."""

import httpx
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import HttpWaitStrategy

LARGE_FILE_SIZE = 5 * 1024**3


def test_demo_image_supports_resume() -> None:
    # Sparse-файл позволяет проверить 64-битное смещение без передачи 5 ГиБ.
    """Проверить склейку диапазонов и смещение более 4 ГиБ через TCP в Docker."""
    command = (
        "mkdir /tmp/catalog && cp /app/data/* /tmp/catalog/ && "
        "truncate -s 5G /tmp/catalog/large.bin && "
        "exec /app/.venv/bin/uvicorn rangebox.app:create_app --factory "
        "--host 0.0.0.0 --port 8000"
    )
    image = (
        DockerContainer("rangebox:ci")
        .with_exposed_ports(8000)
        .with_env("RANGEBOX_DATA", "/tmp/catalog")
        .with_command(["sh", "-c", command])
    )
    with image.waiting_for(HttpWaitStrategy(8000, "/healthz").for_status_code(200)) as app:
        base = f"http://{app.get_container_host_ip()}:{app.get_exposed_port(8000)}"
        with httpx.Client(base_url=base, timeout=5.0) as client:
            listing = client.get("/api/files")
            listing.raise_for_status()
            files = {row["name"]: row["url"] for row in listing.json()}
            path = files["measurements.csv"]
            head = client.head(path)
            assert head.status_code == 200 and head.content == b""
            first = client.get(path, headers={"Range": "bytes=0-29"})
            resumed = client.get(
                path, headers={"Range": "bytes=30-39", "If-Range": head.headers["etag"]}
            )
            expected = client.get(path, headers={"Range": "bytes=0-39"})
            assert first.status_code == resumed.status_code == expected.status_code == 206
            assert (
                resumed.headers["content-range"] == f"bytes 30-39/{head.headers['content-length']}"
            )
            assert first.content + resumed.content == expected.content

            tail = client.get(files["large.bin"], headers={"Range": "bytes=-32"})
            assert tail.status_code == 206
            assert tail.headers["content-range"] == (
                f"bytes {LARGE_FILE_SIZE - 32}-{LARGE_FILE_SIZE - 1}/{LARGE_FILE_SIZE}"
            )
            assert tail.content == bytes(32)
