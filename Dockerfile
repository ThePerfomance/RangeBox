FROM ghcr.io/astral-sh/uv:0.12.24 AS uv
FROM python:3.12-slim

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1 RANGEBOX_DATA=/app/data
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable
COPY scripts/demo_data.py scripts/demo_data.py
COPY demo/sample.mp4 demo/sample.mp4
RUN .venv/bin/python scripts/demo_data.py && chown 10001:10001 /app/data

USER 10001:10001
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "rangebox.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
