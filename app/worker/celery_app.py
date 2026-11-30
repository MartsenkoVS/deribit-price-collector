from celery import Celery
from celery.schedules import crontab

from app.domain.prices import Ticker

COLLECT_TASK = "prices.collect"

celery_app = Celery(
    "deribit_price_collector",
    broker="redis://127.0.0.1:6379/0",
    include=["app.worker.tasks"],
)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    beat_cron_starting_deadline=15,
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        f"collect-{ticker.value}": {
            "task": COLLECT_TASK,
            "schedule": crontab(minute="*"),
            "args": (ticker.value,),
            "options": {"expires": 55},
        }
        for ticker in Ticker
    },
)
