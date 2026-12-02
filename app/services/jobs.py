"""A queue of timed work kept in Postgres (D8, D12).

- A job added in a request's transaction exists only if that request is saved.
- `run_one` takes a due job with `FOR UPDATE SKIP LOCKED`, so two processes (also the two
  that overlap during a release) never run the same job. The job's work and its removal are
  one transaction.
- A job that fails is tried again later, a limited number of times.

Handlers must not commit.
"""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, delete, event, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import local_time
from app.models import Job

MAX_ATTEMPTS = 5
# Waits grow: 1, 2, 3, 4 minutes.
RETRY_STEP = timedelta(minutes=1)

logger = logging.getLogger(__name__)

Handler = Callable[[Session, dict[str, Any]], None]
HANDLERS: dict[str, Handler] = {}

# Set when a saved request added a job, so the sleeping worker looks again.
wake = threading.Event()
_ADDED = "jobs_added"


def handler(kind: str) -> Callable[[Handler], Handler]:
    def register(function: Handler) -> Handler:
        HANDLERS[kind] = function
        return function

    return register


def enqueue(
    session: Session, kind: str, payload: dict[str, Any], run_at: datetime, key: str | None = None
) -> None:
    """Plan a job. With a `key`, a job already planned under it is replaced."""
    row = insert(Job).values(kind=kind, payload=payload, run_at=run_at, key=key)
    if key is not None:
        row = row.on_conflict_do_update(
            index_elements=[Job.key],
            set_={
                "kind": kind,
                "payload": payload,
                "run_at": run_at,
                "attempts": 0,
                "failed_at": None,
            },
        )
    session.execute(row)
    session.info[_ADDED] = True


def cancel(session: Session, key: str) -> None:
    session.execute(delete(Job).where(Job.key == key))


@event.listens_for(Session, "after_commit")
def _wake_after_commit(session: Session) -> None:
    if session.info.pop(_ADDED, False):
        wake.set()


def run_one(engine: Engine) -> bool:
    """Run one due job. False if nothing is due."""
    with Session(engine) as session:
        job = session.scalars(
            select(Job)
            .where(Job.failed_at.is_(None), Job.run_at <= local_time.now())
            .order_by(Job.run_at, Job.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if job is None:
            return False
        job_id, kind = job.id, job.kind
        try:
            HANDLERS[kind](session, job.payload)
            session.delete(job)
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("job %s (%s) failed", job_id, kind)
            _record_failure(session, job_id)
    return True


def _record_failure(session: Session, job_id: int) -> None:
    job = session.get(Job, job_id, with_for_update=True)
    if job is None:
        return
    job.attempts += 1
    job.run_at = local_time.now() + job.attempts * RETRY_STEP
    if job.attempts >= MAX_ATTEMPTS:
        job.failed_at = local_time.now()
    session.commit()


def next_run_at(engine: Engine) -> datetime | None:
    with Session(engine) as session:
        return session.scalar(select(func.min(Job.run_at)).where(Job.failed_at.is_(None)))
