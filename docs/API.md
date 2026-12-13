# HTTP API и докачка

Примеры используют `http://127.0.0.1:8000` и данные из [руководства пользователя](USER_GUIDE.md). Swagger UI находится на `/docs`, схема — на `/openapi.json`.

## Маршруты и данные

| Метод и путь | Ответ |
| --- | --- |
| `GET /` | HTML-каталог |
| `GET /api/files` | JSON-массив доступных файлов. Для пустого каталога возвращает `[]` |
| `GET /healthz` | JSON `{"status":"ok"}`. Проверяет ответ процесса, а доступность файла проверяет сам запрос на скачивание |
| `GET /files/{id}` | Бинарный поток целого файла или одного диапазона |
| `HEAD /files/{id}` | Заголовки целого файла без тела. Входящий `Range` игнорируется |

Запись из стандартного демонстрационного каталога:

```json
{
  "id": "c1f28cd74ff5006693304306527f684bc4c7a45051118146916887eea5d54e4b",
  "name": "measurements.csv",
  "size": 3655586,
  "url": "/files/c1f28cd74ff5006693304306527f684bc4c7a45051118146916887eea5d54e4b",
  "preview": false
}
```

Клиент использует возвращаемый `url`. Идентификатор вычисляется из имени и служит ключом индекса. Размер задаётся в байтах. Для файлов с `preview: true` параметр `?inline=true` включает `Content-Disposition: inline` и соответствующий тип `video/mp4` или `video/webm`. Обычная загрузка использует `application/octet-stream` и `Content-Disposition: attachment`. Имя файла передаётся в UTF-8 через `filename*`.

## Загрузка со страницы владельца

`PUT /api/files?name=report.csv` принимает байты одного файла непосредственно в теле запроса. В имени используйте URL-кодирование. Пример для PowerShell из каталога проекта:

```powershell
curl.exe --upload-file ./data/measurements.csv 'http://127.0.0.1:8000/api/files?name=copy.csv'
```

Успешный ответ `201` содержит объект файла с полем `url`. Код `400` означает недопустимое имя, `403` — удалённый доступ к записи, `409` — имя занято, `503` — ошибка записи. Сервер записывает поток во временный скрытый файл и публикует его через жёсткую ссылку в том же каталоге. Файловая система должна поддерживать жёсткие ссылки, например NTFS или ext4.

## Один диапазон байтов

Позиции отсчитываются с нуля. Концы диапазона включаются в ответ.

| Заголовок запроса | Что вернёт сервер для файла из 10 байтов |
| --- | --- |
| `Range: bytes=0-3` | `206`, позиции 0–3, длина 4 |
| `Range: bytes=4-` | `206`, позиции 4–9, длина 6 |
| `Range: bytes=-3` | `206`, позиции 7–9, длина 3 |
| `Range: bytes=8-100` | `206`, позиции 8–9, длина 2 |
| `Range: bytes=-20` | `206`, весь файл в виде диапазона 0–9 |
| `Range: bytes=10-` или `Range: bytes=-0` | `416`, пустое тело и `Content-Range: bytes */10` |
| `Range: bytes=8-2`, `Range: items=0-2` или `Range: bytes=0-1,3-4` | `200`, весь файл. Некорректные и неподдерживаемые запросы диапазонов игнорируются |

Правило выбора одного диапазона описано в [архитектуре](DESIGN.md). Семантика заголовков приведена в [RFC 9110, §13.1.5 и §14](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5).

### Заголовки ответа

| Заголовок | Значение |
| --- | --- |
| `Accept-Ranges: bytes` | Ресурс поддерживает запросы диапазонов в байтах |
| `Content-Length` | Число байтов в теле GET. Для HEAD показывает полную длину файла. Для `416` равен `0` |
| `Content-Range` | Для `206` содержит `bytes start-end/total`. Для `416` содержит `bytes */total` |
| `ETag` | Валидатор версии. Передавайте его в `If-Range` целиком, сохраняя кавычки |
| `Cache-Control: no-store` | Клиентские и промежуточные кеши не должны сохранять ответ как кешируемый ресурс |
| `X-Content-Type-Options: nosniff` | Просит браузер придерживаться объявленного типа содержимого |

Неподдерживаемый `Range` приводит к полному ответу `200`. Запрос с `If-Range` обрабатывается как диапазон только при точном совпадении ETag. Дата или слабый валидатор вида `W/"…"` приводят к `200`. При недостижимом диапазоне пустого файла сервер возвращает `416` с `bytes */0`. При отсутствии файла или недоступных метаданных обычного файла API возвращает `404`. При ошибке открытия файла после успешного чтения метаданных возможен `503`. Ошибки `404` и `503` при GET обычно содержат текст в JSON-поле `detail`.

## Проверка через curl

Следующие команды предназначены для PowerShell. Сначала получите ссылку на демонстрационный CSV из списка:

```powershell
$base = 'http://127.0.0.1:8000'
$file = Invoke-RestMethod "$base/api/files" | Where-Object { $_.name -eq 'measurements.csv' }
$url = "$base$($file.url)"

curl.exe -I $url
curl.exe -i -H 'Range: bytes=0-15' $url
curl.exe -i -H 'Range: bytes=-16' $url
curl.exe -i -H 'Range: bytes=999999999-' $url
```

В Linux или macOS используйте `curl` и подставьте полный адрес из `GET /api/files`. При неизменённом демонстрационном CSV первый запрос диапазона вернёт `206`, `Content-Length: 16` и `Content-Range: bytes 0-15/3655586`. Последний запрос вернёт `416` и `Content-Range: bytes */3655586`.

## Как клиент продолжает загрузку

1. Сохраните неполное тело и `ETag` того ответа, из которого оно получено. Определите длину локального фрагмента `N`.
2. Отправьте `Range: bytes=N-` и `If-Range` со **старым** сохранённым ETag. Если брать свежий ETag перед докачкой прежней копии, можно смешать две версии файла.
3. При `206` проверьте, что `Content-Range` начинается с `N`, а `ETag` совпадает. Допишите тело к фрагменту. Проверьте количество байтов, чтобы обнаружить новую прерванную передачу.
4. При `200` запишите тело с нулевого смещения как отдельную полную копию. Не дописывайте его к старому фрагменту.
5. При `416` сравните локальный размер с `total` из `Content-Range` и ETag с сохранённым. Совпадение размеров само по себе не подтверждает целостность.

### Минимальный пример на Python

Сохраните пример в отдельной папке, запустите в окружении проекта и используйте стандартный демонстрационный CSV. Скрипт создаёт `measurements-resumed.csv`; режим `xb` защищает существующую копию от перезаписи.

```python
from pathlib import Path

import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30) as client:
    catalog = client.get("/api/files")
    catalog.raise_for_status()
    item = next(entry for entry in catalog.json() if entry["name"] == "measurements.csv")

    with client.stream("GET", item["url"], headers={"Range": "bytes=0-1023"}) as response:
        if response.status_code != 206:
            raise RuntimeError(f"Ожидался 206, получен {response.status_code}")
        etag = response.headers["etag"]
        prefix = response.read()

    offset = len(prefix)
    headers = {"Range": f"bytes={offset}-", "If-Range": etag}
    with client.stream("GET", item["url"], headers=headers) as response:
        if response.status_code == 206:
            start = f"bytes {offset}-"
            if not response.headers["content-range"].startswith(start):
                raise RuntimeError("Сервер вернул другое начальное смещение")
            if response.headers["etag"] != etag:
                raise RuntimeError("Версия файла изменилась")
        elif response.status_code != 200:
            raise RuntimeError(f"Докачка завершилась с HTTP {response.status_code}")

        with Path("measurements-resumed.csv").open("xb") as target:
            if response.status_code == 206:
                target.write(prefix)
            for block in response.iter_bytes(64 * 1024):
                target.write(block)
```

Для воспроизводимого сравнения полного файла и двух скачанных частей используйте `uv run --locked python scripts/verify_resume.py` из корня проекта. Скрипт сверяет SHA-256 и обрабатывает данные порциями. Его параметры `--base` и `--name` позволяют проверить другой адрес или файл размером от двух байтов.
