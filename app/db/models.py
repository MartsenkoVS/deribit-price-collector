from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

MINUTE_UNIQUE_CONSTRAINT = "uq_price_observations_ticker_minute_bucket"


class Base(DeclarativeBase):
    pass


class PriceRow(Base):
    __tablename__ = "price_observations"
    __table_args__ = (
        CheckConstraint("ticker IN ('btc_usd', 'eth_usd')", name="ck_price_observations_ticker"),
        CheckConstraint(
            "price > 0 AND price <> 'NaN'::numeric", name="ck_price_observations_price"
        ),
        CheckConstraint("timestamp >= 0", name="ck_price_observations_timestamp"),
        UniqueConstraint("ticker", "minute_bucket", name=MINUTE_UNIQUE_CONSTRAINT),
        Index("ix_price_observations_ticker_timestamp", "ticker", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16))
    price: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    timestamp: Mapped[int] = mapped_column(BigInteger)
    minute_bucket: Mapped[int] = mapped_column(
        BigInteger, Computed("timestamp / 60", persisted=True)
    )
