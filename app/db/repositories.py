from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MINUTE_UNIQUE_CONSTRAINT, PriceRow
from app.domain.prices import PriceObservation, Ticker


class PriceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, observation: PriceObservation) -> bool:
        statement = (
            insert(PriceRow)
            .values(
                ticker=observation.ticker.value,
                price=observation.price,
                timestamp=observation.timestamp,
            )
            .on_conflict_do_nothing(constraint=MINUTE_UNIQUE_CONSTRAINT)
            .returning(PriceRow.id)
        )
        return (await self._session.scalar(statement)) is not None

    async def history(
        self,
        ticker: Ticker,
        *,
        limit: int | None = None,
        offset: int = 0,
        timestamp_range: tuple[int, int] | None = None,
    ) -> list[PriceObservation]:
        statement = select(PriceRow).where(PriceRow.ticker == ticker.value)
        if timestamp_range is not None:
            start, end = timestamp_range
            statement = statement.where(PriceRow.timestamp >= start, PriceRow.timestamp < end)
        if offset > 2**63 - 1:
            return []
        statement = statement.order_by(PriceRow.timestamp.desc()).limit(limit).offset(offset)
        rows = await self._session.scalars(statement)
        return [PriceObservation(ticker, row.price, row.timestamp) for row in rows]

    async def latest(self, ticker: Ticker) -> PriceObservation | None:
        observations = await self.history(ticker, limit=1)
        return next(iter(observations), None)
