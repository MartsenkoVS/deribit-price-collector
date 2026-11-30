from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from time import time
from typing import Protocol

from app.domain.prices import PriceObservation, Ticker


class IndexPriceSource(Protocol):
    async def get_index_price(self, ticker: Ticker) -> Decimal: ...


class ObservationWriter(Protocol):
    async def add(self, observation: PriceObservation) -> bool: ...


class PriceCollector:
    def __init__(
        self,
        client: IndexPriceSource,
        repository: ObservationWriter,
        transaction: Callable[[], AbstractAsyncContextManager[object]],
        clock: Callable[[], float] = time,
    ) -> None:
        self._client = client
        self._repository = repository
        self._transaction = transaction
        self._clock = clock

    async def collect(self, ticker: Ticker) -> tuple[PriceObservation, bool]:
        price = await self._client.get_index_price(ticker)
        observation = PriceObservation(ticker, price, int(self._clock()))
        async with self._transaction():
            inserted = await self._repository.add(observation)
        return observation, inserted
