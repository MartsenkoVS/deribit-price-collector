from sqlalchemy import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import Pool


def create_database_engine(url: URL, *, poolclass: type[Pool] | None = None) -> AsyncEngine:
    return create_async_engine(
        url,
        poolclass=poolclass,
        pool_pre_ping=True,
        connect_args={"timeout": 5, "command_timeout": 10},
    )
