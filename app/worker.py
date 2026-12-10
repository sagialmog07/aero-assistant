"""Runs the job queue inside the web process (D12).

The worker does not poll. It runs what is due, sleeps until the next job's time, and is
woken when a saved request adds a job, so an idle database can sleep. A rare safety check
catches jobs added by another process, such as the one this one replaces during a release.
"""

import logging
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from sqlalchemy.orm import Session
from starlette.applications import Starlette

from app import local_time
from app.db import get_engine
from app.services import cleanup, jobs  # noqa: F401  (registers the handlers)
from app.services.messaging import push, reminders  # noqa: F401  (registers the handlers)

SAFETY_CHECK_SECONDS = 6 * 60 * 60
AFTER_AN_ERROR_SECONDS = 60

logger = logging.getLogger(__name__)


def seconds_to_sleep() -> float:
    """Run everything due, and say how long nothing more is due."""
    engine = get_engine()
    while jobs.run_one(engine):
        pass
    upcoming = jobs.next_run_at(engine)
    if upcoming is None:
        return SAFETY_CHECK_SECONDS
    wait = (upcoming - local_time.now()).total_seconds()
    # At least a second: a due job may be held by another process.
    return min(max(wait, 1), SAFETY_CHECK_SECONDS)


def plan_recurring() -> None:
    """Queue what happens every night, if it is not queued yet."""
    with Session(get_engine()) as session:
        cleanup.plan(session)
        session.commit()


def _work(stop: threading.Event) -> None:
    while not stop.is_set():
        # Cleared before looking, so a job added while looking is not missed.
        jobs.wake.clear()
        try:
            plan_recurring()
            wait: float = seconds_to_sleep()
        except Exception:
            logger.exception("the job worker could not run")
            wait = AFTER_AN_ERROR_SECONDS
        if not stop.is_set():
            jobs.wake.wait(wait)


@contextmanager
def running() -> Iterator[None]:
    stop = threading.Event()
    # A daemon thread: a job cut off by a shutdown is rolled back and runs again.
    thread = threading.Thread(target=_work, args=(stop,), name="jobs", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        jobs.wake.set()
        thread.join(timeout=10)


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    with running():
        yield
