# Deribit Price Collector

[![CI](https://github.com/MartsenkoVS/deribit-price-collector/actions/workflows/ci.yml/badge.svg)](https://github.com/MartsenkoVS/deribit-price-collector/actions/workflows/ci.yml)

Backend-сервис, который каждую минуту получает индексные цены `btc_usd` и `eth_usd` с биржи Deribit, сохраняет их в PostgreSQL и предоставляет REST API для просмотра истории, последней цены и цен за выбранную дату.

## Технологический стек

Python 3.12 · FastAPI · Pydantic · SQLAlchemy 2.0 · asyncpg · PostgreSQL · Alembic · aiohttp · Celery · Redis · Docker Compose · uv · Ruff · pytest · GitHub Actions

## Запуск приложения

Для запуска потребуются Git, Docker с плагином Compose и доступ к публичному API Deribit. API-ключи биржи не нужны.

### 1. Запуск сервисов

```bash
git clone https://github.com/MartsenkoVS/deribit-price-collector.git
cd deribit-price-collector
cp .env.example .env
docker compose up --build -d
```

Docker Compose собирает образ приложения и запускает все сервисы в фоновом режиме. Контейнер `migrate` автоматически применяет миграции Alembic перед запуском API, Worker и Beat.

Для локального запуска достаточно стандартных настроек из `.env.example`. При необходимости параметры PostgreSQL и базовый URL Deribit можно изменить в файле `.env`.

### 2. Проверка состояния сервисов

```bash
docker compose ps --all
```

Ожидаемые статусы:

| Сервис | Статус |
| --- | --- |
| `postgres`, `redis` | `Up (healthy)` |
| `api`, `worker`, `beat` | `Up` |
| `migrate` | `Exited (0)` |

Статус `Exited (0)` для `migrate` означает, что миграции успешно применены.

### 3. Проверка работы приложения

1. Откройте [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health). HTTP 200 означает, что API доступен.
2. Подождите 1–2 минуты, пока приложение получит первые цены с Deribit.
3. Откройте [Swagger UI](http://127.0.0.1:8000/docs) — интерактивную документацию для выполнения запросов к API прямо из браузера.
4. Выберите нужный GET-метод, нажмите **Try it out**, заполните параметры и нажмите **Execute**.

Проверьте все три метода:

| Метод | Параметры | Ожидаемый результат |
| --- | --- | --- |
| `/api/v1/prices/latest` | `ticker=btc_usd` | Последняя цена |
| `/api/v1/prices` | `ticker=btc_usd` | Массив сохранённых цен |
| `/api/v1/prices/by-date` | `ticker=btc_usd`, `date` — текущая дата по UTC (YYYY-MM-DD) | Массив цен за указанный день |

Ожидается HTTP 200 и данные в ответе. Повторите проверку для `eth_usd`. Через 1–2 минуты снова запросите историю обоих тикеров: появление новых записей с более поздними `timestamp` подтверждает работу периодического сбора и сохранения цен в PostgreSQL.

### 4. Просмотр логов

Если данные не появились или нужно проверить работу сервисов:

```bash
docker compose logs -f beat worker api
```

Команда показывает логи планировщика, сборщика цен и API. При успешном сборе в логах Worker появляются сообщения `Price observation stored` для каждого тикера. Ctrl+C завершает просмотр логов, не останавливая приложение.

### 5. Остановка приложения

```bash
docker compose down
```

Команда останавливает и удаляет контейнеры, но сохраняет данные в томе `postgres-data`. Для полного сброса данных используйте `docker compose down -v` (все сохранённые цены будут удалены).

API доступен только на локальном интерфейсе, порт 8000. PostgreSQL и Redis доступны внутри сети Compose.

## REST API

Все три метода работы с ценами — GET. В каждом обязателен query-параметр `ticker` со значением `btc_usd` или `eth_usd`.

| Маршрут | Описание | Дополнительные параметры |
| --- | --- | --- |
| `/api/v1/prices` | История цен от новых к старым | `limit` (1–1000), `offset` (≥ 0) |
| `/api/v1/prices/latest` | Последняя сохранённая цена | — |
| `/api/v1/prices/by-date` | История за календарный день по UTC | `date` (YYYY-MM-DD, обязательный) |

Примеры запросов:

```bash
curl -sS 'http://127.0.0.1:8000/api/v1/prices?ticker=btc_usd'
curl -sS 'http://127.0.0.1:8000/api/v1/prices/latest?ticker=eth_usd'
curl -sS "http://127.0.0.1:8000/api/v1/prices/by-date?ticker=btc_usd&date=$(date -u +%F)"
```

Пример ответа на запрос последней цены (условные данные):

```json
{
  "ticker": "btc_usd",
  "price": "95000.12345678",
  "timestamp": 1795996800
}
```

Цена возвращается строкой, чтобы сохранить точность десятичного числа. `timestamp` — время получения цены в Unix-секундах.

История и выборка за дату возвращают массив записей (или `[]`, если данных нет). Без `limit` возвращается вся история после указанного смещения (`offset` по умолчанию 0). Если последняя цена не найдена, API возвращает HTTP 404; при неверных или отсутствующих обязательных параметрах — HTTP 422.

Технический метод `GET /health` проверяет доступность HTTP-сервера.

## Архитектура

```mermaid
flowchart LR
    Beat["Celery Beat"] -->|"две задачи в минуту"| Redis["Redis"]
    Redis --> Worker["Celery Worker"]
    Worker -->|"HTTP GET"| Deribit["Deribit"]
    Worker -->|"сохранение цены"| DB[("PostgreSQL")]
    API["FastAPI"] -->|"чтение цен"| DB
```

Celery Beat каждую минуту ставит в очередь две независимые задачи. Worker получает цены через [публичный метод Deribit](https://docs.deribit.com/api-reference/market-data/public-get_index_price) и сохраняет их в PostgreSQL. FastAPI читает сохранённые данные, не обращаясь к бирже при пользовательских запросах.

### Структура проекта

```text
app/
├── api/           # маршруты, валидация и схемы ответов
├── domain/        # доменные типы
├── integrations/  # HTTP-клиент Deribit
├── services/      # сценарий сбора цен
├── db/            # ORM-модели, подключения и репозиторий
└── worker/        # Celery и расписание задач
alembic/           # миграции PostgreSQL
tests/             # модульные и интеграционные тесты
```

## Тестирование

GitHub Actions автоматически проверяет код (Ruff), запускает модульные и интеграционные тесты и проверяет конфигурацию Docker Compose при push и pull request в `main`.

### Локальные проверки

Потребуются Python 3.12 и [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest tests/unit
docker compose --env-file .env.example config --quiet
```

### Интеграционные тесты

Тесты проверяют работу API с PostgreSQL, миграции, транзакции и конкурентные вставки. Запустите отдельный экземпляр PostgreSQL для тестов:

```bash
docker run --rm -d --name deribit-postgres-test \
  -e POSTGRES_PASSWORD=test-local -p 127.0.0.1:55439:5432 postgres:16-bookworm
docker exec deribit-postgres-test pg_isready -h 127.0.0.1 -U postgres -d postgres
# После готовности PostgreSQL:
TEST_DATABASE_URL=postgresql+asyncpg://postgres:test-local@127.0.0.1:55439/postgres \
  uv run --locked pytest tests/integration
docker stop deribit-postgres-test
```

Проверка сбора реальных цен с Deribit выполняется вручную, как описано в разделе «Запуск приложения», и не входит в CI.

## Design decisions

- **Слоистая архитектура.** HTTP-клиент получает и проверяет данные биржи, `PriceCollector` управляет сбором и транзакцией, а `PriceRepository` отвечает за доступ к PostgreSQL. При чтении API обращается к репозиторию напрямую, без лишних сервисных обёрток. Доменная модель, ORM-модель и схема ответа разделены; зависимости передаются явно, что упрощает тестирование.

- **Асинхронный ввод-вывод.** FastAPI использует асинхронный SQLAlchemy 2.0 и asyncpg. Engine создаётся на время жизни приложения, AsyncSession — для каждого запроса. Синхронная задача Celery запускает асинхронный сбор через `asyncio.run()`, создавая отдельные HTTP- и DB-ресурсы внутри своего event loop. Engine фоновой задачи использует `NullPool`. Транзакция начинается после получения цены от Deribit.

- **Периодический сбор.** Для двух запросов в минуту HTTP polling проще WebSocket. Celery Beat планирует независимые задачи для каждого тикера, Redis служит брокером, PostgreSQL — источником сохранённых данных. Настройки, соединения и сессии управляются в рамках жизненного цикла приложения или задачи.

- **Обработка ошибок.** Клиент проверяет HTTP-статусы, JSON-RPC ошибки и корректность цены. При временных сбоях выполняется до двух повторов с задержками 2 и 4 секунды. HTTP-таймаут составляет 8 секунд, лимит попытки — 15 секунд, срок жизни задачи — 55 секунд. Ошибка одного тикера не блокирует другой; при сбоях возможны пропуски наблюдений.

- **Точность и время.** Цены обрабатываются как `Decimal` и сохраняются в `NUMERIC(20,8)`. Timestamp отражает фактическое время получения цены. Фильтрация по дате использует полуоткрытый интервал календарного дня по UTC.

- **Идемпотентность и производительность запросов.** Вычисляемый столбец `minute_bucket` равен результату целочисленного деления timestamp на 60. Ограничение UNIQUE по `(ticker, minute_bucket)` и `ON CONFLICT DO NOTHING` предотвращают двойные записи за одну минуту даже при конкурентных вставках. Индекс `(ticker, timestamp)` ускоряет выборку истории, последней цены и диапазона дат. Это защита от дублей, а не гарантия доставки задач exactly once.

- **Контейнеризация.** Вместо двух контейнеров, предложенных в дополнительном требовании, используется общий образ приложения для отдельных процессов API, Worker, Beat и миграций, а также самостоятельные контейнеры PostgreSQL и Redis. Это упрощает управление процессами и обеспечивает запуск приложения после миграций.

Решение рассчитано на локальный запуск. Для production нужны обязательная пагинация, аутентификация, лимиты запросов, мониторинг пропусков данных, политика хранения и резервного копирования.
