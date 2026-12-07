# RangeBox · ИТЗ, вариант 18

Веб-приложение на FastAPI для потоковой передачи видео и наборов данных. Сервер поддерживает докачку через HTTP Range. В браузере можно скачать файл, перемотать видео и проверить ответ на запрос первых 1024 байтов.

## Локальный запуск

Нужны Python 3.12+ и [uv](https://docs.astral.sh/uv/getting-started/installation/).

```text
uv sync --locked --python 3.12
uv run --locked python scripts/demo_data.py
uv run --locked uvicorn rangebox.app:create_app --factory
```

Откройте [каталог](http://127.0.0.1:8000/) или [Swagger UI](http://127.0.0.1:8000/docs). Для своих файлов используйте папку `data/` или переменную окружения `RANGEBOX_DATA`. Индекс строится при запуске. Публикуйте готовые файлы и перезапускайте приложение после добавления новых имён.

## Запуск в Docker

```text
docker build -t rangebox:ci .
docker run --rm -p 127.0.0.1:8000:8000 rangebox:ci
```

Демо-файлы входят в образ. Используйте каталог, доступный контейнеру на чтение, если заменяете данные через bind mount.

## Проверка HTTP Range

Возьмите поле `url` нужного файла из [GET /api/files](http://127.0.0.1:8000/api/files) и подставьте его вместо `/files/FILE_ID`. В PowerShell используйте `curl.exe`.

```text
curl -I http://127.0.0.1:8000/files/FILE_ID
curl -i -H "Range: bytes=0-15" http://127.0.0.1:8000/files/FILE_ID
curl -i -H "Range: bytes=-16" http://127.0.0.1:8000/files/FILE_ID
```

Для автоматической проверки обеих частей и контрольной суммы оставьте сервер запущенным и выполните во втором терминале:

```text
uv run --locked python scripts/verify_resume.py
```

Скрипт получает `ETag` через `HEAD`, запрашивает две части с `If-Range` и сравнивает их общий SHA-256 с хешем полного ответа. Второй диапазон начинается сразу за последним байтом первого.

## Проверки и материалы

```text
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
uv run --locked pre-commit install
uv sync --locked --group docker
uv run --locked --group docker pytest -o addopts= tests_container
```

Для последней команды нужен запущенный Docker и образ `rangebox:ci`. Порог покрытия в pytest равен 80%. Включите `RANGEBOX_TRACE=console`, чтобы вывести трассы OpenTelemetry в терминал.

- [Техническое задание](docs/TASK.md)
- [Проектирование и диаграммы](docs/DESIGN.md)
- [Отчёт о проверках](docs/REPORT.md)
- [Слайды для защиты](docs/slides.html) и [сценарий выступления](docs/DEFENSE.md)
- [Описание для pull request](docs/PULL_REQUEST.md)
