from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum


class Ticker(StrEnum):
    BTC_USD = "btc_usd"
    ETH_USD = "eth_usd"


@dataclass(frozen=True, slots=True)
class PriceObservation:
    ticker: Ticker
    price: Decimal
    timestamp: int


def utc_day_bounds(day: date) -> tuple[int, int]:
    start = (day - date(1970, 1, 1)).days * 86_400
    return start, start + 86_400
