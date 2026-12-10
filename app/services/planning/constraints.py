"""Rules for constraints and day preferences.

Every change receives the employee who is acting. Employees may change only their own
entries, in weeks that are still open to them; general managers may change anyone's at
any time. Functions flush but do not commit.

Manager entries are never overwritten by the owner (see `app/models/availability.py`):

- Owner submitted: their view counts, including changes to a manager's entry.
- Owner did not submit: only the manager's entries count, as the manager left them.
"""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_time import has_time_zone, start_of_day, week_start_of, weeks_touched
from app.models import DayPreference, Employee, EmployeeConstraint, PermissionRole
from app.services.people.permissions import require_owner_or_manager
from app.services.planning.weeks import require_open_weeks

# Far more than a real week needs; stops one account from filling the database.
MAX_CONSTRAINTS_PER_WEEK = 50


class TooManyConstraintsError(Exception):
    """The employee already has the most constraints one week may hold."""


class InvalidConstraintError(Exception):
    """The constraint's times cannot be used."""


class ReplacedEntryError(Exception):
    """The owner already replaced or deleted this entry."""


def counted_entries[Entry: (EmployeeConstraint, DayPreference)](
    entries: Iterable[Entry], *, submitted: bool
) -> list[Entry]:
    """The entries that apply to an employee, depending on whether they submitted.

    With `submitted=True` this is also what the employee sees on screen.
    """
    if submitted:
        return [entry for entry in entries if not entry.replaced_by_owner]
    return [entry for entry in entries if entry.set_by_manager]


def _require_time_zones(*moments: datetime) -> None:
    if not all(has_time_zone(moment) for moment in moments):
        raise InvalidConstraintError("times must include a time zone")


def _is_manager(employee: Employee) -> bool:
    return employee.permission_role == PermissionRole.MANAGER


def _weeks_of(entry: EmployeeConstraint | DayPreference) -> list[date]:
    if isinstance(entry, EmployeeConstraint):
        return weeks_touched(entry.start_at, entry.end_at)
    return [week_start_of(entry.day)]


def _require_room(session: Session, employee_id: int, weeks: list[date]) -> None:
    """Refuse a constraint that would put one of these weeks over the cap.

    Not locked: two requests at the same instant may pass the cap by one, which is harmless
    for a limit that only guards against flooding.
    """
    if not weeks:
        return
    first, last = min(weeks), max(weeks)
    rows = session.execute(
        select(EmployeeConstraint.start_at, EmployeeConstraint.end_at).where(
            EmployeeConstraint.employee_id == employee_id,
            EmployeeConstraint.start_at < start_of_day(last + timedelta(days=7)),
            EmployeeConstraint.end_at > start_of_day(first),
        )
    ).all()
    for week in weeks:
        begins, ends = start_of_day(week), start_of_day(week + timedelta(days=7))
        if sum(a < ends and b > begins for a, b in rows) >= MAX_CONSTRAINTS_PER_WEEK:
            raise TooManyConstraintsError


def _linked_entries[Entry: (EmployeeConstraint, DayPreference)](
    session: Session, entry: Entry
) -> list[Entry]:
    """The other half of a replacement: what this entry replaced, or what replaced it."""
    model = type(entry)
    linked = list(session.scalars(select(model).where(model.replaces_id == entry.id)))
    if entry.replaces_id is not None:
        linked.append(session.get_one(model, entry.replaces_id))
    return linked


def _change[Entry: (EmployeeConstraint, DayPreference)](
    session: Session,
    actor: Employee,
    entry: Entry,
    values: dict[str, Any],
    new_weeks: list[date],
) -> Entry:
    """Apply an edit and return the row that now holds it."""
    require_owner_or_manager(actor, entry.employee_id)
    # Both where the entry was and where it is moving to must be open.
    require_open_weeks(session, actor, [*_weeks_of(entry), *new_weeks])
    if isinstance(entry, EmployeeConstraint):
        # Only weeks it moves into: it already counts in the others.
        entered = sorted(set(new_weeks) - set(_weeks_of(entry)))
        _require_room(session, entry.employee_id, entered)

    if _is_manager(actor):
        # The manager's edit settles the matter, so the other version is removed.
        linked = _linked_entries(session, entry)
        entry.replaces_id = None
        entry.replaced_by_owner = False
        session.flush()
        for other in linked:
            session.delete(other)
        session.flush()
        entry.set_by_manager = True
    elif entry.replaced_by_owner:
        raise ReplacedEntryError
    elif entry.set_by_manager:
        # Keep the manager's row and write the owner's version next to it.
        entry.replaced_by_owner = True
        session.flush()  # frees the day for the new preference row
        entry = type(entry)(employee_id=entry.employee_id, replaces_id=entry.id)
        session.add(entry)

    for name, value in values.items():
        setattr(entry, name, value)
    entry.last_edited_by_id = actor.id
    session.flush()
    return entry


def add_constraint(
    session: Session,
    actor: Employee,
    *,
    employee_id: int,
    start_at: datetime,
    end_at: datetime,
    reason: str,
    details: str | None = None,
) -> EmployeeConstraint:
    require_owner_or_manager(actor, employee_id)
    _require_time_zones(start_at, end_at)
    weeks = weeks_touched(start_at, end_at)
    require_open_weeks(session, actor, weeks)
    _require_room(session, employee_id, weeks)
    constraint = EmployeeConstraint(
        employee_id=employee_id,
        start_at=start_at,
        end_at=end_at,
        reason=reason.strip(),
        details=details,
        last_edited_by_id=actor.id,
        set_by_manager=_is_manager(actor),
    )
    session.add(constraint)
    session.flush()
    return constraint


def update_constraint(
    session: Session,
    actor: Employee,
    constraint: EmployeeConstraint,
    *,
    start_at: datetime,
    end_at: datetime,
    reason: str,
    details: str | None,
) -> EmployeeConstraint:
    """Replace everything the form shows. The owner of a constraint never changes.

    Returns the row holding the new values, which is a new row when the owner changes a
    manager's constraint.
    """
    _require_time_zones(start_at, end_at)
    values = {"start_at": start_at, "end_at": end_at, "reason": reason.strip(), "details": details}
    return _change(session, actor, constraint, values, weeks_touched(start_at, end_at))


def add_preference(
    session: Session,
    actor: Employee,
    *,
    employee_id: int,
    day: date,
    note: str | None = None,
) -> DayPreference:
    require_owner_or_manager(actor, employee_id)
    require_open_weeks(session, actor, [week_start_of(day)])
    preference = DayPreference(
        employee_id=employee_id,
        day=day,
        note=note,
        last_edited_by_id=actor.id,
        set_by_manager=_is_manager(actor),
    )
    session.add(preference)
    session.flush()
    return preference


def update_preference(
    session: Session,
    actor: Employee,
    preference: DayPreference,
    *,
    day: date,
    note: str | None,
) -> DayPreference:
    """Like `update_constraint`, the returned row may be a new one."""
    values = {"day": day, "note": note}
    return _change(session, actor, preference, values, [week_start_of(day)])


def delete_entry[Entry: (EmployeeConstraint, DayPreference)](
    session: Session, actor: Employee, entry: Entry
) -> None:
    require_owner_or_manager(actor, entry.employee_id)
    require_open_weeks(session, actor, _weeks_of(entry))

    if _is_manager(actor):
        # Remove both versions, so that neither comes back later.
        for other in _linked_entries(session, entry):
            session.delete(other)
        session.delete(entry)
    elif entry.replaced_by_owner:
        raise ReplacedEntryError
    elif entry.set_by_manager:
        entry.replaced_by_owner = True  # hidden from the owner; counts if not submitted
    else:
        session.delete(entry)
    session.flush()
