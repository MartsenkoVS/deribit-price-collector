import asyncio
import logging

from aiohttp import ClientSession, ClientTimeout
from celery import Task
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db.repositories import PriceRepository
from app.db.session import create_database_engine
from app.domain.prices import PriceObservation, Ticker
from app.integrations.deribit import DeribitClient, DeribitError, TransientDeribitError
from app.services.collector import PriceCollector
from app.worker.celery_app import COLLECT_TASK, celery_app

logger = logging.getLogger(__name__)


async def collect_observation(ticker: Ticker) -> tuple[PriceObservation, bool]:
    settings = Settings()
    engine = create_database_engine(settings.database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine)
    try:
        async with (
            asyncio.timeout(15),
            ClientSession(timeout=ClientTimeout(total=8)) as http_session,
            sessions() as db_session,
        ):
            client = DeribitClient(http_session, str(settings.deribit_base_url))
            collector = PriceCollector(client, PriceRepository(db_session), db_session.begin)
            return await collector.collect(ticker)
    finally:
        await engine.dispose()


@celery_app.task(bind=True, name=COLLECT_TASK, max_retries=2)
def collect_price(self: Task, ticker: str) -> None:
    try:
        observation, inserted = asyncio.run(collect_observation(Ticker(ticker)))
    except TransientDeribitError as error:
        if self.request.retries >= self.max_retries:
            logger.warning("Skipped price observation ticker=%s after retries: %s", ticker, error)
            raise
        delay = 2 ** (self.request.retries + 1)
        logger.warning("Retrying price observation ticker=%s in %ss: %s", ticker, delay, error)
        raise self.retry(exc=error, countdown=delay) from error
    except DeribitError as error:
        logger.warning("Skipped price observation ticker=%s: %s", ticker, error)
        raise

    outcome = "stored" if inserted else "duplicate"
    logger.info(
        "Price observation %s ticker=%s timestamp=%d", outcome, ticker, observation.timestamp
    )
