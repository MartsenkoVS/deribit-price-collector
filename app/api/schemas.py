import re
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_serializer

from app.domain.prices import Ticker


def validate_iso_date(value: object) -> object:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use a calendar date in YYYY-MM-DD format")
    return value


ISODate = Annotated[date, BeforeValidator(validate_iso_date)]


class HistoryQuery(BaseModel):
    ticker: Ticker
    limit: int | None = Field(default=None, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)


class DateQuery(BaseModel):
    ticker: Ticker
    date: ISODate


class PriceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: Ticker
    price: Decimal
    timestamp: int

    @field_serializer("price")
    def serialize_price(self, price: Decimal) -> str:
        return format(price, "f")
