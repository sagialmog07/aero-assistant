"""A manager's notes for a week (דגשים לשבוע): any manager writes, everyone reads.

The notes are not a sensitive action (rule 12) and are free text, which never goes in the
audit log, so writing them leaves no audit row. Who wrote last, and when, is on the row.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import Employee, WeekNote
from app.services.people.permissions import require_manager
from app.services.planning.weeks import require_week_start


@dataclass(frozen=True)
class Notes:
    week_start: date
    text: str
    # 0 while the week has no notes: send it back when writing the first ones.
    version: int
    updated_at: datetime | None


def read(session: Session, week_start: date) -> Notes:
    require_week_start(week_start)
    found = session.scalar(select(WeekNote).where(WeekNote.week_start == week_start))
    if found is None:
        return Notes(week_start, "", 0, None)
    return Notes(week_start, found.text, found.version, found.updated_at)


def write(
    session: Session, manager: Employee, week_start: date, text: str, *, version: int
) -> Notes:
    """Replace the week's notes. `version` is the one the screen showed (0 for none yet).

    A version that is no longer current raises `StaleDataError` (409). Two first writes at
    once meet on the unique week, and the second gets an `IntegrityError`.
    """
    require_manager(manager)
    require_week_start(week_start)
    found = session.scalar(
        select(WeekNote).where(WeekNote.week_start == week_start).with_for_update()
    )
    current = 0 if found is None else found.version
    if version != current:
        raise StaleDataError("the week's notes were changed since they were read")
    if found is None:
        found = WeekNote(week_start=week_start)
        session.add(found)
    found.text = text
    found.updated_by_id = manager.id
    found.updated_at = local_time.now()
    session.flush()
    return Notes(week_start, found.text, found.version, found.updated_at)
