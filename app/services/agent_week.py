"""What an agent may change in its person's own week (D22).

The rules are those of the screens: these functions call the same services, only ever for
the person the connection acts for. What they add is the audit log: every change is
recorded as made through that agent. The log gets ids and dates, never reasons or notes.

The connection is locked until the transaction ends, so it cannot be disconnected while
something is changed in its name. Functions flush but do not commit.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app import local_time
from app.models import DayPreference, Employee, EmployeeConstraint, PermissionRole
from app.services import agent_access, audit
from app.services.planning import constraints, submissions


class UnknownEntryError(Exception):
    """No such entry of this person: it is someone else's, replaced, or does not exist."""


class StaleEntryError(Exception):
    """It changed since the agent read it."""


def add_constraint(
    session: Session,
    grant_id: int,
    *,
    start_at: datetime,
    end_at: datetime,
    reason: str,
    details: str | None,
) -> EmployeeConstraint:
    grant, person = agent_access.owner_of(session, grant_id)
    row = constraints.add_constraint(
        session,
        person,
        employee_id=person.id,
        start_at=start_at,
        end_at=end_at,
        reason=reason,
        details=details,
    )
    week = local_time.weeks_touched(start_at, end_at)[0]
    _record(session, person, grant.client.name, week, "constraint_added", entry_id=row.id)
    return row


def change_constraint(
    session: Session,
    grant_id: int,
    constraint_id: int,
    version: int,
    *,
    start_at: datetime,
    end_at: datetime,
    reason: str,
    details: str | None,
) -> EmployeeConstraint:
    grant, person = agent_access.owner_of(session, grant_id)
    entry = _own(session, person, EmployeeConstraint, constraint_id, version)
    row = constraints.update_constraint(
        session,
        person,
        entry,
        start_at=start_at,
        end_at=end_at,
        reason=reason,
        details=details,
    )
    week = local_time.weeks_touched(start_at, end_at)[0]
    _record(session, person, grant.client.name, week, "constraint_changed", entry_id=row.id)
    return row


def add_preference(session: Session, grant_id: int, day: date, note: str | None) -> DayPreference:
    grant, person = agent_access.owner_of(session, grant_id)
    row = constraints.add_preference(session, person, employee_id=person.id, day=day, note=note)
    week = local_time.week_start_of(day)
    _record(session, person, grant.client.name, week, "preference_added", entry_id=row.id)
    return row


def change_preference(
    session: Session,
    grant_id: int,
    preference_id: int,
    version: int,
    day: date,
    note: str | None,
) -> DayPreference:
    grant, person = agent_access.owner_of(session, grant_id)
    entry = _own(session, person, DayPreference, preference_id, version)
    row = constraints.update_preference(session, person, entry, day=day, note=note)
    week = local_time.week_start_of(day)
    _record(session, person, grant.client.name, week, "preference_changed", entry_id=row.id)
    return row


def set_desired_shifts(
    session: Session, grant_id: int, week_start: date, count: int, version: int | None
) -> None:
    """`version` is the week's submission version the agent read; None if it had none."""
    grant, person = agent_access.owner_of(session, grant_id)
    found = submissions.find_submission(session, person.id, week_start)
    if version != (None if found is None else found.version):
        raise StaleEntryError
    submissions.set_desired_shifts(session, person, person.id, week_start, count)
    _record(session, person, grant.client.name, week_start, "desired_shifts_set", count=count)


def _own[Entry: (EmployeeConstraint, DayPreference)](
    session: Session, person: Employee, model: type[Entry], entry_id: int, version: int
) -> Entry:
    entry = session.get(model, entry_id)
    hidden = person.permission_role != PermissionRole.MANAGER
    if entry is None or entry.employee_id != person.id or (hidden and entry.replaced_by_owner):
        raise UnknownEntryError
    if entry.version != version:
        raise StaleEntryError
    return entry


def _record(
    session: Session, person: Employee, agent: str, week: date, change: str, **values: Any
) -> None:
    audit.record(
        session,
        audit.Action.AGENT_WEEK_CHANGED,
        person,
        audit.Subject.WEEK,
        subject_name=week.isoformat(),
        after={"agent": agent, "change": change} | values,
    )
    session.flush()
