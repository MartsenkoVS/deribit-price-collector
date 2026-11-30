from unittest.mock import AsyncMock

import pytest
from celery.exceptions import Retry

from app.domain.prices import Ticker
from app.integrations.deribit import DeribitError, TransientDeribitError
from app.worker.celery_app import COLLECT_TASK, celery_app
from app.worker.tasks import collect_price


def test_each_ticker_has_an_independent_expiring_utc_schedule():
    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.task_ignore_result is True
    assert celery_app.conf.beat_cron_starting_deadline == 15
    entries = celery_app.conf.beat_schedule
    assert set(entries) == {"collect-btc_usd", "collect-eth_usd"}
    for ticker in Ticker:
        entry = entries[f"collect-{ticker}"]
        assert entry["task"] == COLLECT_TASK
        assert entry["args"] == (ticker.value,)
        assert entry["schedule"].minute == set(range(60))
        assert entry["options"]["expires"] == 55


@pytest.mark.parametrize(("retries", "delay"), [(0, 2), (1, 4)])
def test_transient_failure_requests_retry(monkeypatch, retries, delay):
    collect = AsyncMock(side_effect=TransientDeribitError("unavailable"))
    monkeypatch.setattr("app.worker.tasks.collect_observation", collect)

    with pytest.raises(Retry) as caught:
        collect_price.apply(args=("btc_usd",), throw=True, retries=retries)

    assert caught.value.when == delay
    collect.assert_awaited_once_with(Ticker.BTC_USD)


@pytest.mark.parametrize(("error_type", "retries"), [(DeribitError, 0), (TransientDeribitError, 2)])
def test_permanent_or_exhausted_failure_does_not_retry(monkeypatch, error_type, retries):
    collect = AsyncMock(side_effect=error_type("failed"))
    monkeypatch.setattr("app.worker.tasks.collect_observation", collect)

    with pytest.raises(error_type):
        collect_price.apply(args=("eth_usd",), throw=True, retries=retries)

    collect.assert_awaited_once_with(Ticker.ETH_USD)
