"""Rules for constraints and day preferences.

Every change receives the employee who is acting. Employees may change only their own
entries; general managers may change anyone's. Functions flush but do not commit.
"""

from datetime import date, datetime

from sqlalchemy.orm import Session

from app.local_time import has_time_zone
from app.models import DayPreference, Employee, EmployeeConstraint
from app.services.permissions import require_owner_or_manager


class InvalidConstraintError(Exception):
    """The constraint's times cannot be used."""


def _require_time_zones(*moments: datetime) -> None:
    if not all(has_time_zone(moment) for moment in moments):
        raise InvalidConstraintError("times must include a time zone")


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
    constraint = EmployeeConstraint(
        employee_id=employee_id,
        start_at=start_at,
        end_at=end_at,
        reason=reason.strip(),
        details=details,
        last_edited_by_id=actor.id,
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
) -> None:
    """Replace everything the form shows. The owner of a constraint never changes."""
    require_owner_or_manager(actor, constraint.employee_id)
    _require_time_zones(start_at, end_at)
    constraint.start_at = start_at
    constraint.end_at = end_at
    constraint.reason = reason.strip()
    constraint.details = details
    constraint.last_edited_by_id = actor.id
    session.flush()


def add_preference(
    session: Session,
    actor: Employee,
    *,
    employee_id: int,
    day: date,
    note: str | None = None,
) -> DayPreference:
    require_owner_or_manager(actor, employee_id)
    preference = DayPreference(
        employee_id=employee_id, day=day, note=note, last_edited_by_id=actor.id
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
) -> None:
    require_owner_or_manager(actor, preference.employee_id)
    preference.day = day
    preference.note = note
    preference.last_edited_by_id = actor.id
    session.flush()


def delete_entry(
    session: Session, actor: Employee, entry: EmployeeConstraint | DayPreference
) -> None:
    require_owner_or_manager(actor, entry.employee_id)
    session.delete(entry)
    session.flush()
