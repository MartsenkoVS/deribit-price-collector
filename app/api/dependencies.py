from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.repositories import PriceRepository


async def get_price_repository(request: Request) -> AsyncIterator[PriceRepository]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    async with sessions() as session:
        yield PriceRepository(session)


PriceReader = Annotated[PriceRepository, Depends(get_price_repository)]
