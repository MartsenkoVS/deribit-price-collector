# Deribit Price Collector

[![CI](https://github.com/MartsenkoVS/deribit-price-collector/actions/workflows/ci.yml/badge.svg)](https://github.com/MartsenkoVS/deribit-price-collector/actions/workflows/ci.yml)

Backend-сервис для сбора индексных цен криптовалют с биржи Deribit. Каждую минуту он получает цены BTC/USD и ETH/USD, сохраняет их в PostgreSQL и предоставляет REST API для просмотра истории.

- История цен по тикеру, последняя цена и выборка за конкретную дату.
- Автоматический сбор через Celery с повторными попытками при временных сбоях.
- Защита от дублирования записей за одну минуту.
- Запуск всей системы через Docker Compose, автоматические миграции и тесты.

## Быстрый запуск

Понадобятся Git, Docker Engine с плагином Compose (или Docker Desktop) и доступ к публичному HTTPS API Deribit. API-ключи биржи не нужны.

```bash
git clone https://github.com/MartsenkoVS/deribit-price-collector.git
cd deribit-price-collector
cp .env.example .env
docker compose up --build -d
docker compose ps --all
```

Compose автоматически запускает PostgreSQL и Redis, применяет миграции и поднимает API, Worker и Beat. Контейнер `migrate` должен завершиться с кодом 0 — это нормальное поведение.

**Swagger UI:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

Проверьте, что API отвечает:

```bash
curl -fsS http://127.0.0.1:8000/health
```

Если Deribit доступен, первые цены обычно появятся в течение 1–2 минут.

## REST API

Все три метода работы с ценами — GET. В каждом обязателен query-параметр `ticker`: `btc_usd` или `eth_usd`.

| Метод | Назначение | Дополнительные параметры |
| --- | --- | --- |
| `GET /api/v1/prices` | История цен, от новых к старым | `limit` (1–1000), `offset` (≥ 0) |
| `GET /api/v1/prices/latest` | Последняя сохранённая цена | — |
| `GET /api/v1/prices/by-date` | История за календарный день в UTC | `date` (обязательный, YYYY-MM-DD) |

Примеры запросов:

```bash
# Вся история BTC/USD
curl -sS 'http://127.0.0.1:8000/api/v1/prices?ticker=btc_usd'

# Последние 10 наблюдений BTC/USD
curl -sS 'http://127.0.0.1:8000/api/v1/prices?ticker=btc_usd&limit=10'

# Последняя сохранённая цена ETH/USD
curl -sS 'http://127.0.0.1:8000/api/v1/prices/latest?ticker=eth_usd'

# История ETH/USD за текущий день по UTC
curl -sS "http://127.0.0.1:8000/api/v1/prices/by-date?ticker=eth_usd&date=$(date -u +%F)"
```

Пример ответа на запрос последней цены (условные данные):

```json
{
  "ticker": "btc_usd",
  "price": "95000.12345678",
  "timestamp": 1795996800
}
```

- `price` — цена в USD, десятичное число в JSON-строке для сохранения точности.
- `timestamp` — время получения цены в Unix-секундах (UTC).
- История и выборка за день возвращают массив объектов; если записей нет — `[]`.
- Без `limit` история возвращается целиком; `offset` по умолчанию равен 0.
- Если для `latest` ещё нет записей, возвращается HTTP 404. При ошибке входных параметров — HTTP 422.
- `GET /health` проверяет доступность HTTP-сервера, а не соединение с БД или работу сборщика.

## Как работает сервис

```mermaid
flowchart LR
    Beat["Celery Beat"] -->|"две задачи в минуту"| Redis["Redis"]
    Redis --> Worker["Celery Worker"]
    Worker -->|"HTTP GET"| Deribit["Deribit API"]
    Worker -->|"сохранение цены"| DB[("PostgreSQL")]
    API["FastAPI"] -->|"чтение цен"| DB
    Client["Клиент API"] --> API
    Migrate["Alembic"] -->|"создание схемы"| DB
```

1. **Celery Beat** в начале каждой минуты по UTC ставит в очередь две независимые задачи: для BTC/USD и ETH/USD.
2. **Redis** передаёт задачи Worker. Он используется только как брокер, а не как хранилище цен.
3. **Celery Worker** получает каждую индексную цену из публичного метода Deribit `public/get_index_price` через aiohttp.
4. **PostgreSQL** хранит полученные наблюдения. Уникальное ограничение предотвращает повторную запись цены одного тикера за ту же минуту.
5. **FastAPI** читает сохранённые данные из PostgreSQL. HTTP-запрос пользователя не вызывает запрос к бирже.

### Технологии

| Компонент | Назначение |
| --- | --- |
| Python 3.12, FastAPI, Pydantic 2 | HTTP API и валидация данных |
| aiohttp | Асинхронный клиент Deribit |
| Celery, Redis 7.4 | Фоновые задачи и очередь |
| SQLAlchemy 2.0, asyncpg, PostgreSQL 16 | Асинхронный доступ к БД и хранение |
| Alembic | Миграции схемы БД |
| uv | Управление зависимостями и виртуальным окружением |
| Ruff, pytest, HTTPX | Проверка качества кода и тестирование |
| Docker Compose, GitHub Actions | Воспроизводимый запуск и CI |

### Структура проекта

```text
app/
├── main.py           # создание FastAPI и жизненный цикл соединений
├── config.py         # настройки из переменных окружения
├── api/              # маршруты, схемы ответов и зависимости
├── domain/           # Ticker, PriceObservation, границы дня UTC
├── integrations/    # HTTP-клиент Deribit
├── services/        # сценарий сбора и сохранения наблюдения
├── db/              # ORM-модели, подключения и репозиторий
└── worker/          # конфигурация Celery и фоновые задачи
alembic/              # миграции PostgreSQL
tests/
├── unit/            # модульные тесты
└── integration/     # тесты с реальной PostgreSQL
.github/workflows/   # CI
compose.yaml          # сервисы и порядок их запуска
Dockerfile            # общий образ приложения
pyproject.toml        # зависимости и настройки инструментов
uv.lock               # зафиксированные версии зависимостей
```

## Design decisions

### Разделение ответственности

Один Python-проект обслуживает HTTP API и фоновые задачи. Клиент Deribit отвечает за получение и проверку внешних данных, `PriceCollector` — за сценарий сбора, а `PriceRepository` — за запросы к PostgreSQL. При чтении маршруты обращаются к репозиторию напрямую: отдельный сервис, который только перенаправлял бы вызовы, здесь не нужен.

Доменная модель, ORM-модель и схема ответа API разделены. Зависимости передаются через конструкторы и FastAPI DI — это позволяет тестировать компоненты независимо.

### Асинхронный ввод-вывод

FastAPI использует асинхронный SQLAlchemy 2.0 и asyncpg. Движок БД и пул создаются в `lifespan` приложения, каждый запрос получает отдельную сессию.

Обычная синхронная задача Celery запускает асинхронный сбор через `asyncio.run()`. Сессия aiohttp и отдельный движок БД с `NullPool` создаются внутри этой задачи и закрываются после выполнения. Это исключает совместное использование соединений между разными циклами событий. Транзакция записи начинается только после получения цены от биржи.

### Надёжность сбора

Для двух запросов в минуту HTTP polling проще, чем постоянное WebSocket-соединение. Клиент проверяет HTTP-статус, структуру ответа, ошибки JSON-RPC (включая ошибки при HTTP 200) и корректность цены.

- Таймаут HTTP — 8 секунд, лимит асинхронной попытки — 15 секунд.
- При временных ошибках сети, HTTP 429/5xx и отдельных ошибках Deribit — до двух повторов через 2 и 4 секунды.
- Задачи истекают через 55 секунд; Beat пропускает запуски с опозданием более 15 секунд.
- Ошибка одного тикера не блокирует сбор второго. Постоянные ошибки и сбои БД завершают текущую задачу; следующая минута обрабатывается по расписанию.

Это сбор текущих наблюдений, а не гарантированное восстановление исторических данных: при недоступности биржи или инфраструктуры возможны пропуски.

### Хранение, точность и идемпотентность

Таблица `price_observations`:

| Поле | Тип | Назначение |
| --- | --- | --- |
| `id` | BIGINT | Первичный ключ |
| `ticker` | VARCHAR(16) | BTC/USD или ETH/USD |
| `price` | NUMERIC(20,8) | Индексная цена |
| `timestamp` | BIGINT | Время получения цены |
| `minute_bucket` | BIGINT, вычисляемый | Номер минуты: timestamp / 60 |

Цены разбираются как `Decimal`, хранятся с точностью до восьми дробных знаков и возвращаются строкой. Timestamp фиксируется по часам приложения при получении цены, а не является временем биржевой сделки. Фильтр по дате использует полуоткрытый интервал от 00:00 выбранного UTC-дня до 00:00 следующего.

Ограничение UNIQUE по `(ticker, minute_bucket)` и `ON CONFLICT DO NOTHING` гарантируют не более одной записи на тикер за фактическую минуту наблюдения даже при конкурентных вставках. Первое сохранённое значение не перезаписывается. Это не гарантия доставки задачи exactly once.

Индекс B-tree `(ticker, timestamp)` ускоряет выборку истории, последнего наблюдения и диапазона дат. Дополнительные индекс и вычисляемый столбец увеличивают стоимость записи, но обеспечивают быстрые выборки и защиту от дублей.

### Контейнеризация и управление ресурсами

Вместо размещения нескольких процессов в одном контейнере используются один Docker-образ приложения и отдельные контейнеры `api`, `worker`, `beat`. PostgreSQL и Redis также изолированы; `migrate` — одноразовый контейнер из того же образа. Это намеренное отличие от варианта с двумя контейнерами в бонусной части задания.

Так у каждого процесса собственный жизненный цикл, а миграции выполняются до запуска API и Worker. Beat работает в одном экземпляре. Изменяемые ресурсы (настройки, соединения и сессии) привязаны к жизненному циклу приложения или задачи; маршрутизатор, логгер и объект Celery объявлены на уровне модулей для регистрации и CLI.

## Настройки и управление сервисом

При обычном локальном запуске достаточно значений из `.env.example`. `.env` не входит в Git и Docker-образ.

| Переменная | Назначение |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Учётные данные локальной БД |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Compose использует `postgres:5432`; вне Compose по умолчанию `127.0.0.1:5432` |
| `DERIBIT_BASE_URL` | По умолчанию `https://www.deribit.com`; можно указать тестовую биржу или тестовый HTTP-сервер |
| `CELERY_BROKER_URL` | В Compose — `redis://redis:6379/0`; вне Compose можно переопределить адрес Redis |

Опубликован только порт API (`127.0.0.1:8000`). PostgreSQL и Redis доступны внутри сети Compose. Данные БД сохраняются в томе `postgres-data`.

```bash
docker compose logs --tail=50 migrate
docker compose logs -f beat worker api
docker compose down
```

`docker compose down` останавливает сервисы, сохраняя наблюдения. **Не используйте `down -v`, если хотите сохранить данные:** этот параметр удаляет том PostgreSQL.

## Тестирование

Для запуска проверок без Docker-образа приложения нужны Python 3.12 и [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest tests/unit
docker compose --env-file .env.example config --quiet
```

Модульные тесты не требуют доступа к реальной бирже или БД: они проверяют клиент Deribit, сборщик, расписание и повторы Celery, а также контракт HTTP API.

Интеграционные тесты проверяют реальные миграции, выборки по тикерам и датам, точность Decimal, транзакции и конкурентные вставки. Используется отдельная временная база с уникальным именем; тесты создают её и удаляют после завершения. Нужен выделенный сервер PostgreSQL с ролью, имеющей право `CREATEDB`.

```bash
docker run --rm -d --name deribit-postgres-test \
  -e POSTGRES_PASSWORD=test-local -p 127.0.0.1:55439:5432 postgres:16-bookworm

docker exec deribit-postgres-test pg_isready -h 127.0.0.1 -U postgres -d postgres
# Когда PostgreSQL готов принимать подключения:
TEST_DATABASE_URL=postgresql+asyncpg://postgres:test-local@127.0.0.1:55439/postgres \
  uv run --locked pytest tests/integration

docker stop deribit-postgres-test
```

GitHub Actions автоматически выполняет эти проверки при push в `main` и pull request в эту ветку. Интеграционные тесты запускаются с отдельным PostgreSQL в CI. Конфигурация Compose валидируется, но сборка образа и работа с реальным Deribit не входят в CI.

### Проверка полного цикла с Deribit (smoke test)

1. Запустите проект через Compose и откройте Swagger UI.
2. Посмотрите логи: `docker compose logs -f beat worker`. В успешном цикле должны появляться задачи обоих тикеров и сообщения `Price observation stored`.
3. Проверьте Redis и число наблюдений в БД:

```bash
docker compose exec -T redis redis-cli ping
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT ticker, count(*), max(timestamp) FROM price_observations GROUP BY ticker ORDER BY ticker"'
```

4. Через 2–3 минуты повторите SQL-запрос и убедитесь, что число записей для обоих тикеров увеличивается. Вызовите три метода API из раздела выше.

Если биржа недоступна, проверьте сообщения о повторах и пропусках в логах. Для проверки с тестовым HTTP-сервером задайте `DERIBIT_BASE_URL` доступным из контейнера Worker адресом. Сервер должен реализовывать тот же GET-маршрут, например возвращать `{"jsonrpc":"2.0","result":{"index_price":95000.12345678}}`.

## Ограничения

Решение предназначено для локального запуска и демонстрации. Для production потребовались бы аутентификация, обязательная пагинация и лимиты запросов, мониторинг задержек и пропущенных цен, политика хранения и резервного копирования данных. Высокая доступность, production-развёртывание и CD не входят в текущий проект.

## Документация

- [Deribit: get_index_price](https://docs.deribit.com/api-reference/market-data/public-get_index_price)
- [Deribit: коды ошибок](https://docs.deribit.com/articles/errors)
- [Celery: периодические задачи](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html)
- [SQLAlchemy: асинхронный API](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- [FastAPI: управление жизненным циклом](https://fastapi.tiangolo.com/advanced/events/)
- [Docker Compose: порядок запуска](https://docs.docker.com/compose/how-tos/startup-order/)
