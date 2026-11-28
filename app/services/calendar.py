"""The calendar: general events from managers, and personal absences.

Every change receives the employee who is acting. Functions flush but do not commit.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Absence, ApprovalStatus, CalendarEvent, Employee, PermissionRole
from app.services import audit
from app.services.approvals import decide
from app.services.permissions import require_manager, require_owner_or_manager


class InvalidPeriodError(Exception):
    """The times cannot be used."""


class AbsenceStartedError(Exception):
    """A worker can request and cancel only absences that have not started."""


@dataclass(frozen=True)
class CalendarView:
    """What one user sees for a period."""

    events: list[CalendarEvent]
    absences: list[Absence]


def _require_time_zones(*moments: datetime) -> None:
    if not all(local_time.has_time_zone(moment) for moment in moments):
        raise InvalidPeriodError("times must include a time zone")


def add_event(
    session: Session,
    manager: Employee,
    *,
    title: str,
    start_at: datetime,
    end_at: datetime,
    description: str | None = None,
) -> CalendarEvent:
    require_manager(manager)
    _require_time_zones(start_at, end_at)
    event = CalendarEvent(
        title=title.strip(),
        description=description,
        start_at=start_at,
        end_at=end_at,
        created_by_id=manager.id,
    )
    session.add(event)
    session.flush()
    return event


def update_event(
    session: Session,
    manager: Employee,
    event: CalendarEvent,
    *,
    title: str,
    start_at: datetime,
    end_at: datetime,
    description: str | None,
) -> None:
    require_manager(manager)
    _require_time_zones(start_at, end_at)
    event.title = title.strip()
    event.description = description
    event.start_at = start_at
    event.end_at = end_at
    session.flush()


def delete_event(session: Session, manager: Employee, event: CalendarEvent) -> None:
    require_manager(manager)
    session.delete(event)
    session.flush()


def add_absence(
    session: Session,
    actor: Employee,
    *,
    employee_id: int,
    start_at: datetime,
    end_at: datetime,
    reason: str,
    details: str | None = None,
) -> Absence:
    """A worker's request waits for approval. A manager's entry is approved at once.

    The weekly editing deadline does not apply: an absence needs approval instead.
    """
    require_owner_or_manager(actor, employee_id)
    _require_time_zones(start_at, end_at)
    absence = Absence(
        employee_id=employee_id,
        start_at=start_at,
        end_at=end_at,
        reason=reason.strip(),
        details=details,
        status=ApprovalStatus.PENDING,
    )
    if actor.permission_role == PermissionRole.MANAGER:
        decide(actor, absence, ApprovalStatus.APPROVED)
    elif start_at <= local_time.now():
        raise AbsenceStartedError
    session.add(absence)
    session.flush()
    if absence.status == ApprovalStatus.APPROVED:
        _record_absence(session, audit.Action.ABSENCE_APPROVED, actor, absence)
    return absence


def approve_absence(session: Session, manager: Employee, absence: Absence) -> None:
    decide(manager, absence, ApprovalStatus.APPROVED)
    session.flush()
    _record_absence(
        session, audit.Action.ABSENCE_APPROVED, manager, absence, before=ApprovalStatus.PENDING
    )


def reject_absence(session: Session, manager: Employee, absence: Absence) -> None:
    decide(manager, absence, ApprovalStatus.REJECTED)
    session.flush()
    _record_absence(
        session, audit.Action.ABSENCE_REJECTED, manager, absence, before=ApprovalStatus.PENDING
    )


def cancel_absence(session: Session, actor: Employee, absence: Absence) -> None:
    """To change dates, cancel and request again."""
    require_owner_or_manager(actor, absence.employee_id)
    # A worker must not erase an absence that already happened.
    is_worker = actor.permission_role != PermissionRole.MANAGER
    if is_worker and absence.start_at <= local_time.now():
        raise AbsenceStartedError
    if not is_worker:
        _record_absence(session, audit.Action.ABSENCE_CANCELLED, actor, absence)
    session.delete(absence)
    session.flush()


def _record_absence(
    session: Session,
    action: audit.Action,
    manager: Employee,
    absence: Absence,
    *,
    before: ApprovalStatus | None = None,
) -> None:
    """Dates and status only. The reason is personal and is never logged."""
    dates = {
        "employee_id": absence.employee_id,
        "start_at": absence.start_at.isoformat(),
        "end_at": absence.end_at.isoformat(),
    }
    cancelled = action == audit.Action.ABSENCE_CANCELLED
    old = None if before is None else {"status": before}
    audit.record(
        session,
        action,
        manager,
        audit.Subject.ABSENCE,
        subject_id=absence.id,
        before={"status": absence.status, **dates} if cancelled else old,
        after=None if cancelled else {"status": absence.status, **dates},
    )


def approved_absences(
    session: Session, employee_id: int, start: datetime, end: datetime
) -> list[Absence]:
    """The absences that block scheduling anywhere between `start` and `end`."""
    query = (
        select(Absence)
        .where(
            Absence.employee_id == employee_id,
            Absence.status == ApprovalStatus.APPROVED,
            Absence.start_at < end,
            Absence.end_at > start,
        )
        .order_by(Absence.start_at, Absence.id)
    )
    return list(session.scalars(query))


def view_calendar(
    session: Session, viewer: Employee, start: datetime, end: datetime
) -> CalendarView:
    """Everyone sees all events. Only managers see other people's absences."""
    events = select(CalendarEvent).where(CalendarEvent.start_at < end, CalendarEvent.end_at > start)
    absences = select(Absence).where(Absence.start_at < end, Absence.end_at > start)
    if viewer.permission_role != PermissionRole.MANAGER:
        absences = absences.where(Absence.employee_id == viewer.id)
    return CalendarView(
        events=list(session.scalars(events.order_by(CalendarEvent.start_at, CalendarEvent.id))),
        absences=list(session.scalars(absences.order_by(Absence.start_at, Absence.id))),
    )
