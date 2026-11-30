import asyncio
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.db.models import PriceRow
from app.db.repositories import PriceRepository
from app.domain.prices import PriceObservation, Ticker
from app.main import create_app

BTC = Ticker.BTC_USD
ETH = Ticker.ETH_USD


@pytest.fixture
async def client(database_url):
    settings = Settings(
        _env_file=None,
        postgres_user=database_url.username,
        postgres_password=database_url.password or "",
        postgres_host=database_url.host,
        postgres_port=database_url.port or 5432,
        postgres_db=database_url.database,
    )
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as api_client,
    ):
        yield api_client


async def seed(sessions, *observations: PriceObservation) -> None:
    async with sessions.begin() as session:
        repository = PriceRepository(session)
        for observation in observations:
            assert await repository.add(observation)


async def test_database_is_at_migration_head(sessions):
    async with sessions() as session:
        assert await session.scalar(text("SELECT version_num FROM alembic_version")) == "0001"


async def test_history_sorting_filter_and_pagination(client, sessions):
    price = Decimal("1500.10")
    await seed(
        sessions,
        PriceObservation(BTC, price, 120),
        PriceObservation(ETH, price, 299),
        PriceObservation(BTC, price, 62),
        PriceObservation(BTC, price, 240),
    )
    url = "/api/v1/prices?ticker=btc_usd"

    response = await client.get(url)
    assert response.status_code == 200
    assert [row["timestamp"] for row in response.json()] == [240, 120, 62]
    assert {row["ticker"] for row in response.json()} == {"btc_usd"}
    page = await client.get(f"{url}&limit=1&offset=1")
    assert [row["timestamp"] for row in page.json()] == [120]
    unbounded_page = await client.get(f"{url}&offset=2")
    assert [row["timestamp"] for row in unbounded_page.json()] == [62]
    assert (await client.get(f"{url}&offset=10000000000000000000")).json() == []


async def test_latest_and_exact_decimal_round_trip(client, sessions):
    timestamp = 62
    price = Decimal("123456789012.12345678")
    url = "/api/v1/prices/latest"
    assert (await client.get(f"{url}?ticker=eth_usd")).status_code == 404
    await seed(
        sessions,
        PriceObservation(BTC, price, timestamp),
        PriceObservation(ETH, Decimal("0.00000001"), 125),
        PriceObservation(BTC, Decimal("98.50"), 59),
    )

    async with sessions() as session:
        assert await session.scalar(select(PriceRow.price).where(PriceRow.timestamp == 62)) == price
    response = await client.get(f"{url}?ticker=btc_usd")
    assert response.status_code == 200
    assert response.json() == {"ticker": "btc_usd", "price": str(price), "timestamp": timestamp}
    assert (await client.get(f"{url}?ticker=eth_usd")).json()["price"] == "0.00000001"


async def test_by_date_includes_start_and_excludes_next_midnight(client, sessions):
    start = 86_400
    end = start + 86_400
    price = Decimal("2345")
    await seed(
        sessions,
        PriceObservation(ETH, price, end - 1),
        PriceObservation(ETH, price, start - 1),
        PriceObservation(ETH, price, start),
        PriceObservation(ETH, price, end),
        PriceObservation(BTC, price, start + 60),
    )

    url = "/api/v1/prices/by-date?ticker=eth_usd"
    response = await client.get(f"{url}&date=1970-01-02")
    assert response.status_code == 200
    assert [row["timestamp"] for row in response.json()] == [end - 1, start]
    assert (await client.get(f"{url}&date=9999-12-31")).json() == []


async def test_repeat_in_a_minute_preserves_first_observation(sessions):
    first = PriceObservation(BTC, Decimal("1234.1"), 120)
    await seed(sessions, first)
    async with sessions.begin() as session:
        repository = PriceRepository(session)
        assert not await repository.add(PriceObservation(BTC, Decimal("1250"), 179))
        assert await repository.latest(BTC) == first
        assert await repository.add(PriceObservation(ETH, Decimal("1100"), 120))
        assert await repository.add(PriceObservation(BTC, Decimal("1260"), 180))

    async with sessions() as session:
        result = await session.execute(
            select(PriceRow.ticker, PriceRow.timestamp, PriceRow.minute_bucket).order_by(
                PriceRow.ticker, PriceRow.timestamp
            )
        )
        assert result.all() == [("btc_usd", 120, 2), ("btc_usd", 180, 3), ("eth_usd", 120, 2)]


async def test_concurrent_inserts_use_separate_transactions(sessions):
    price = Decimal("1234.5")

    async def collect(timestamp: int) -> bool:
        async with sessions.begin() as session:
            return await PriceRepository(session).add(PriceObservation(ETH, price, timestamp))

    results = await asyncio.wait_for(asyncio.gather(collect(62), collect(65)), timeout=10)
    assert sorted(results) == [False, True]

    async with sessions() as session:
        history = await PriceRepository(session).history(ETH)
        assert len(history) == 1
        assert history[0].timestamp in {62, 65}
        assert await session.scalar(select(PriceRow.minute_bucket)) == 1


@pytest.mark.parametrize(
    ("ticker", "price", "timestamp", "constraint"),
    [
        ("btc_usd", Decimal("0"), 180, "ck_price_observations_price"),
        ("btc_usd", Decimal("NaN"), 180, "ck_price_observations_price"),
        ("btc_usd", Decimal("100"), -1, "ck_price_observations_timestamp"),
        ("doge_usd", Decimal("100"), 180, "ck_price_observations_ticker"),
    ],
)
async def test_failed_insert_rolls_back_transaction(sessions, ticker, price, timestamp, constraint):
    with pytest.raises(IntegrityError, match=constraint):
        async with sessions.begin() as session:
            repository = PriceRepository(session)
            assert await repository.add(PriceObservation(BTC, Decimal("100"), 120))
            await session.execute(
                insert(PriceRow).values(ticker=ticker, price=price, timestamp=timestamp)
            )

    async with sessions() as session:
        assert await PriceRepository(session).history(BTC) == []
