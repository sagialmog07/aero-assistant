"""Office work (עובדי משרד): what the department needs done at a desk on a day, and who does it.
General managers only. Staffed by hand: the automatic run does not fill these posts, it only
treats them as busy time (D39).

- Blocked: a person of the other job role, a deactivated person, a full duty, and a person
  already on a shift or another office duty at those hours (the database refuses the overlap
  as well, with a trigger, so two requests at once cannot both win).
- Warned, and allowed after confirmation: a constraint or approved absence.

Functions flush but do not commit: the caller decides.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import (
    OFFICE_NO_OVERLAP_CONSTRAINT,
    OFFICE_SHIFT_OVERLAP_CONSTRAINT,
    Employee,
    JobRole,
    OfficeAssignment,
    OfficeDuty,
)
from app.models.assignment import NO_OVERLAP_CONSTRAINT
from app.services import audit
from app.services.people.permissions import require_manager
from app.services.rostering import assignments

# Office hours when the manager does not change them. Local time.
DEFAULT_START = (9, 0)
DEFAULT_END = (18, 0)

OVERLAP_NAMES = (
    OFFICE_NO_OVERLAP_CONSTRAINT,
    OFFICE_SHIFT_OVERLAP_CONSTRAINT,
    NO_OVERLAP_CONSTRAINT,
)


class DutyFullError(Exception):
    """Everyone the duty needs is already there."""


class WrongRoleError(Exception):
    """The person's job role is not the one the duty asks for."""


class DutyHasPeopleError(Exception):
    """A duty with people on it cannot be deleted, or have its role changed."""


class TooFewPlacesError(Exception):
    """The new number of people is lower than the number already assigned."""


class AlreadyOnDutyError(Exception):
    """The person is already on this duty."""


@dataclass(frozen=True)
class Details:
    job_role: JobRole
    headcount: int
    project_number: str | None
    start_at: datetime
    end_at: datetime


def default_hours(day: datetime) -> tuple[datetime, datetime]:
    """09:00 to 18:00 local time on the day of `day`."""
    midnight = local_time.start_of_day(day.astimezone(local_time.LOCAL_ZONE).date())
    return (
        midnight.replace(hour=DEFAULT_START[0], minute=DEFAULT_START[1]),
        midnight.replace(hour=DEFAULT_END[0], minute=DEFAULT_END[1]),
    )


def is_overlap(error: IntegrityError) -> bool:
    return any(name in str(error.orig) for name in OVERLAP_NAMES)


def duties_of_week(
    session: Session, manager: Employee, week_start: date
) -> list[tuple[OfficeDuty, list[OfficeAssignment]]]:
    """Duties that start in the week (Sunday to Saturday, local time), by start and id."""
    require_manager(manager)
    first = local_time.start_of_day(week_start)
    last = local_time.start_of_day(week_start + timedelta(days=7))
    duties = list(
        session.scalars(
            select(OfficeDuty)
            .where(OfficeDuty.start_at >= first, OfficeDuty.start_at < last)
            .order_by(OfficeDuty.start_at, OfficeDuty.id)
        )
    )
    people: dict[int, list[OfficeAssignment]] = {duty.id: [] for duty in duties}
    if duties:
        query = (
            select(OfficeAssignment)
            .where(OfficeAssignment.office_duty_id.in_(people))
            .order_by(OfficeAssignment.id)
        )
        for placed in session.scalars(query):
            people[placed.office_duty_id].append(placed)
    return [(duty, people[duty.id]) for duty in duties]


def _values(duty: OfficeDuty) -> dict[str, object]:
    return {
        "job_role": duty.job_role,
        "headcount": duty.headcount,
        "project_number": duty.project_number,
        "start_at": duty.start_at.isoformat(),
        "end_at": duty.end_at.isoformat(),
    }


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    duty: OfficeDuty,
    *,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
) -> None:
    day = duty.start_at.astimezone(local_time.LOCAL_ZONE).date()
    audit.record(
        session,
        action,
        manager,
        audit.Subject.OFFICE,
        subject_id=duty.id,
        subject_name=f"{day.isoformat()} {duty.job_role}",
        before=before,
        after=after,
    )


def create_duty(session: Session, manager: Employee, details: Details) -> OfficeDuty:
    require_manager(manager)
    duty = OfficeDuty(
        job_role=details.job_role,
        headcount=details.headcount,
        project_number=details.project_number,
        start_at=details.start_at,
        end_at=details.end_at,
    )
    session.add(duty)
    session.flush()
    _record(session, audit.Action.OFFICE_DUTY_CREATED, manager, duty, after=_values(duty))
    return duty


def _lock(session: Session, duty: OfficeDuty, version: int) -> None:
    """Takes turns with everyone else who is changing or staffing this duty."""
    session.refresh(duty, with_for_update=True)
    if duty.version != version:
        raise StaleDataError("the office duty was changed since it was read")


def people_of(session: Session, duty: OfficeDuty) -> list[OfficeAssignment]:
    return list(
        session.scalars(select(OfficeAssignment).where(OfficeAssignment.office_duty_id == duty.id))
    )


def update_duty(
    session: Session, manager: Employee, duty: OfficeDuty, details: Details, *, version: int
) -> None:
    """Change a duty. The people on it follow a change of hours (refused if it would put
    one of them on two things at once). The role cannot change while people are on it, and
    the number cannot drop below them.
    """
    require_manager(manager)
    _lock(session, duty, version)
    placed = people_of(session, duty)
    if details.job_role != duty.job_role and placed:
        raise DutyHasPeopleError
    if details.headcount < len(placed):
        raise TooFewPlacesError
    before = _values(duty)
    duty.job_role = details.job_role
    duty.headcount = details.headcount
    duty.project_number = details.project_number
    duty.start_at = details.start_at
    duty.end_at = details.end_at
    session.flush()  # the hours reach the people through the foreign key's cascade
    if _values(duty) != before:
        _record(
            session,
            audit.Action.OFFICE_DUTY_CHANGED,
            manager,
            duty,
            before=before,
            after=_values(duty),
        )


def delete_duty(session: Session, manager: Employee, duty: OfficeDuty, *, version: int) -> None:
    require_manager(manager)
    _lock(session, duty, version)
    if people_of(session, duty):
        raise DutyHasPeopleError
    _record(session, audit.Action.OFFICE_DUTY_DELETED, manager, duty, before=_values(duty))
    session.delete(duty)
    session.flush()


def assign(
    session: Session,
    manager: Employee,
    duty: OfficeDuty,
    employee: Employee,
    *,
    confirm_unavailable: bool = False,
) -> OfficeAssignment:
    """Put a person on a duty."""
    require_manager(manager)
    # The duty's row lock makes two people being added at once take turns, so the number of
    # people never goes over what the duty needs.
    session.refresh(duty, with_for_update=True)
    session.refresh(employee, with_for_update={"key_share": True})
    if employee.deactivated_at is not None:
        raise assignments.DeactivatedError
    qualified = (
        employee.is_operator if duty.job_role == JobRole.OPERATOR else employee.is_technician
    )
    if not qualified:
        raise WrongRoleError
    placed = people_of(session, duty)
    if any(entry.employee_id == employee.id for entry in placed):
        raise AlreadyOnDutyError
    if len(placed) >= duty.headcount:
        raise DutyFullError
    conflicts = assignments.find_conflicts_between(session, employee, duty.start_at, duty.end_at)
    if conflicts and not confirm_unavailable:
        raise assignments.UnavailableError(conflicts, [])
    entry = OfficeAssignment(
        office_duty_id=duty.id,
        employee_id=employee.id,
        start_at=duty.start_at,
        end_at=duty.end_at,
    )
    session.add(entry)
    try:
        session.flush()
    except IntegrityError as error:
        if is_overlap(error):
            raise assignments.OverlapError from None
        raise
    audit.record(
        session,
        audit.Action.OFFICE_ASSIGNED,
        manager,
        audit.Subject.OFFICE,
        subject_id=duty.id,
        subject_name=f"{duty.start_at.astimezone(local_time.LOCAL_ZONE).date().isoformat()} "
        f"{employee.first_name} {employee.last_name}",
        after={"employee_id": employee.id, "confirmed_unavailable": bool(conflicts)},
    )
    return entry


def unassign(session: Session, manager: Employee, duty: OfficeDuty, employee_id: int) -> bool:
    """Take a person off. False when they were not on the duty."""
    require_manager(manager)
    session.refresh(duty, with_for_update=True)
    entry = session.scalar(
        select(OfficeAssignment).where(
            OfficeAssignment.office_duty_id == duty.id, OfficeAssignment.employee_id == employee_id
        )
    )
    if entry is None:
        return False
    person = session.get_one(Employee, employee_id)
    session.delete(entry)
    session.flush()
    audit.record(
        session,
        audit.Action.OFFICE_REMOVED,
        manager,
        audit.Subject.OFFICE,
        subject_id=duty.id,
        subject_name=f"{duty.start_at.astimezone(local_time.LOCAL_ZONE).date().isoformat()} "
        f"{person.first_name} {person.last_name}",
        before={"employee_id": employee_id},
    )
    return True
