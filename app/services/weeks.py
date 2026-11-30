"""Which weeks an employee may still edit."""

from collections.abc import Iterable
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, PermissionRole, WeekDeadline

# Employees edit next week and the one after it.
WEEKS_AHEAD = 2


class NotAWeekStartError(ValueError):
    """A week is named by its Sunday."""


def require_week_start(day: date) -> None:
    if local_time.week_start_of(day) != day:
        raise NotAWeekStartError("a week starts on Sunday")


class WeekNotOpenError(Exception):
    """Employees may edit only the coming weeks."""


class DeadlinePassedError(Exception):
    """The manager's deadline for this week is over."""


def find_deadline(session: Session, week_start: date) -> WeekDeadline | None:
    query = select(WeekDeadline).where(WeekDeadline.week_start == week_start)
    return session.scalars(query).first()


def require_open_weeks(session: Session, actor: Employee, week_starts: Iterable[date]) -> None:
    """Reject an employee's change if any week it touches is closed to them.

    General managers may always edit. A week with no deadline yet is open.
    """
    if actor.permission_role == PermissionRole.MANAGER:
        return
    current = local_time.week_start_of(local_time.today())
    editable = {current + timedelta(weeks=n) for n in range(1, WEEKS_AHEAD + 1)}
    for week_start in week_starts:
        if week_start not in editable:
            raise WeekNotOpenError
        deadline = find_deadline(session, week_start)
        if deadline is not None and local_time.now() >= deadline.edit_deadline:
            raise DeadlinePassedError
