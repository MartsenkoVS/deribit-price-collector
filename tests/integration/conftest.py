import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, make_url, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]


async def execute_database_command(url: URL, ddl: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(ddl))
    finally:
        await engine.dispose()


@pytest.fixture(scope="session")
def database_url():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.fail("Set TEST_DATABASE_URL to a dedicated PostgreSQL server with a CREATEDB role.")
    admin_url = make_url(dsn)
    if admin_url.drivername != "postgresql+asyncpg":
        pytest.fail("TEST_DATABASE_URL must use postgresql+asyncpg.")

    database_name = f"collector_test_{uuid4().hex}"
    url = admin_url.set(database=database_name)
    asyncio.run(execute_database_command(admin_url, f"CREATE DATABASE {database_name}"))
    try:
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        yield url
    finally:
        asyncio.run(execute_database_command(admin_url, f"DROP DATABASE {database_name}"))


@pytest.fixture
async def sessions(database_url):
    engine = create_async_engine(database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE price_observations"))
        yield async_sessionmaker(engine)
    finally:
        await engine.dispose()
