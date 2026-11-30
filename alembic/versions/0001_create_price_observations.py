"""Create price observations."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "price_observations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ticker", sa.String(16), nullable=False),
        sa.Column("price", sa.Numeric(20, 8), nullable=False),
        sa.Column("timestamp", sa.BigInteger(), nullable=False),
        sa.Column(
            "minute_bucket",
            sa.BigInteger(),
            sa.Computed("timestamp / 60", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint("ticker IN ('btc_usd', 'eth_usd')", name="ck_price_observations_ticker"),
        sa.CheckConstraint(
            "price > 0 AND price <> 'NaN'::numeric", name="ck_price_observations_price"
        ),
        sa.CheckConstraint("timestamp >= 0", name="ck_price_observations_timestamp"),
        sa.UniqueConstraint(
            "ticker", "minute_bucket", name="uq_price_observations_ticker_minute_bucket"
        ),
    )
    op.create_index(
        "ix_price_observations_ticker_timestamp", "price_observations", ["ticker", "timestamp"]
    )


def downgrade() -> None:
    op.drop_table("price_observations")
