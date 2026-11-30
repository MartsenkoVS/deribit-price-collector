from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.dependencies import PriceReader
from app.api.schemas import DateQuery, HistoryQuery, PriceResponse
from app.domain.prices import PriceObservation, Ticker, utc_day_bounds

router = APIRouter(prefix="/api/v1/prices", tags=["prices"])


@router.get("", response_model=list[PriceResponse])
async def history(
    query: Annotated[HistoryQuery, Query()], repository: PriceReader
) -> list[PriceObservation]:
    return await repository.history(query.ticker, limit=query.limit, offset=query.offset)


@router.get("/latest", response_model=PriceResponse, responses={404: {"description": "No price"}})
async def latest(ticker: Annotated[Ticker, Query()], repository: PriceReader) -> PriceObservation:
    observation = await repository.latest(ticker)
    if observation is None:
        raise HTTPException(status_code=404, detail="No price observations for this ticker")
    return observation


@router.get("/by-date", response_model=list[PriceResponse])
async def by_date(
    query: Annotated[DateQuery, Query()], repository: PriceReader
) -> list[PriceObservation]:
    return await repository.history(query.ticker, timestamp_range=utc_day_bounds(query.date))
