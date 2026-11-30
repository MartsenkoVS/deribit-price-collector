from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_price_repository
from app.config import Settings
from app.domain.prices import PriceObservation, Ticker
from app.main import create_app


@pytest.fixture
async def api():
    repository = Mock(history=AsyncMock(return_value=[]), latest=AsyncMock(return_value=None))
    app = create_app(Settings(_env_file=None, postgres_password="unit-test"))
    app.dependency_overrides[get_price_repository] = lambda: repository
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, repository


@pytest.mark.parametrize(
    "url",
    ["/api/v1/prices", "/api/v1/prices/latest", "/api/v1/prices/by-date?date=2026-11-30"],
)
@pytest.mark.parametrize("params", [{}, {"ticker": "doge_usd"}])
async def test_all_prices_endpoints_require_supported_ticker(api, url, params):
    client, repository = api
    request_url = client.build_request("GET", url).url.copy_merge_params(params)
    response = await client.get(request_url)

    assert response.status_code == 422
    assert any(error["loc"] == ["query", "ticker"] for error in response.json()["detail"])
    repository.history.assert_not_called()
    repository.latest.assert_not_called()


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"date": "2026-02-30"},
        {"date": "20261130"},
        {"date": "2026-11-30T00:00:00Z"},
        {"date": "1795996800"},
    ],
)
async def test_by_date_requires_a_calendar_date(api, params):
    client, repository = api
    response = await client.get("/api/v1/prices/by-date", params={"ticker": "btc_usd", **params})

    assert response.status_code == 422
    assert any(error["loc"] == ["query", "date"] for error in response.json()["detail"])
    repository.history.assert_not_called()


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 1001}, {"offset": -1}])
async def test_rejects_invalid_pagination(api, params):
    client, repository = api
    response = await client.get("/api/v1/prices", params={"ticker": "btc_usd", **params})
    assert response.status_code == 422
    repository.history.assert_not_called()


async def test_empty_history_and_missing_latest(api):
    client, _ = api
    assert (await client.get("/api/v1/prices?ticker=btc_usd")).json() == []
    assert (await client.get("/api/v1/prices/by-date?ticker=eth_usd&date=2026-11-30")).json() == []
    assert (await client.get("/api/v1/prices/latest?ticker=eth_usd")).status_code == 404


async def test_by_date_passes_midnight_range_in_utc(api):
    client, repository = api
    response = await client.get("/api/v1/prices/by-date?ticker=eth_usd&date=1970-01-02")
    assert response.status_code == 200
    repository.history.assert_awaited_once_with(Ticker.ETH_USD, timestamp_range=(86400, 172800))


async def test_latest_serializes_decimal_as_plain_string(api):
    client, repository = api
    repository.latest.return_value = PriceObservation(Ticker.BTC_USD, Decimal("0.00000001"), 60)

    response = await client.get("/api/v1/prices/latest?ticker=btc_usd")

    assert response.status_code == 200
    assert response.json() == {"ticker": "btc_usd", "price": "0.00000001", "timestamp": 60}


async def test_health_is_separate_from_price_reads(api):
    client, repository = api
    assert (await client.get("/health")).json() == {"status": "ok"}
    repository.latest.assert_not_called()
    repository.history.assert_not_called()
