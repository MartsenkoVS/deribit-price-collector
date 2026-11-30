from contextlib import asynccontextmanager
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest

from app.domain.prices import PriceObservation, Ticker
from app.integrations.deribit import DeribitError, TransientDeribitError
from app.services.collector import PriceCollector


@pytest.mark.parametrize("inserted", [True, False])
async def test_collects_then_starts_transaction(inserted):
    events = []
    price = Decimal("1234.00000001")
    observation = PriceObservation(Ticker.BTC_USD, price, 120)

    async def fetch(ticker):
        assert ticker == Ticker.BTC_USD
        events.append("price received")
        return price

    def clock():
        events.append("observation time")
        return 120.75

    @asynccontextmanager
    async def transaction():
        events.append("begin")
        yield
        events.append("commit")

    async def add(observation_to_store):
        assert observation_to_store == observation
        events.append("insert")
        return inserted

    collector = PriceCollector(Mock(get_index_price=fetch), Mock(add=add), transaction, clock=clock)

    assert await collector.collect(Ticker.BTC_USD) == (observation, inserted)
    assert events == ["price received", "observation time", "begin", "insert", "commit"]


@pytest.mark.parametrize("error_type", [DeribitError, TransientDeribitError])
async def test_failed_fetch_creates_no_observation_or_transaction(error_type):
    client = Mock(get_index_price=AsyncMock(side_effect=error_type("request failed")))
    repository = Mock(add=AsyncMock())
    transaction = Mock()
    clock = Mock()
    collector = PriceCollector(client, repository, transaction, clock=clock)

    with pytest.raises(error_type, match="request failed"):
        await collector.collect(Ticker.ETH_USD)

    clock.assert_not_called()
    transaction.assert_not_called()
    repository.add.assert_not_called()
