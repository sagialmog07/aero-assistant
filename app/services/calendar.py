"""The calendar: general events from managers, and personal absences.

Every change receives the employee who is acting. Functions flush but do not commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import Select, func, select, tuple_
from sqlalchemy.orm import Session

from app import local_time
from app.models import Absence, ApprovalStatus, CalendarEvent, Employee, PermissionRole
from app.services import audit
from app.services.messaging.notifications import manager_ids, notify
from app.services.people.approvals import decide
from app.services.people.permissions import require_manager, require_owner_or_manager


class InvalidPeriodError(Exception):
    """The times cannot be used."""


class AbsenceStartedError(Exception):
    """A worker can request and cancel only absences that have not started."""


class TooManyPendingError(Exception):
    """The worker already has the most absence requests that may wait at once."""


# Far more than anyone plans ahead; stops one account from filling the managers' list.
MAX_PENDING_ABSENCES = 20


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
    notify(session, _everyone_but(session, manager), "event_added", _event_values(event))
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
    notify(session, _everyone_but(session, manager), "event_changed", _event_values(event))


def delete_event(session: Session, manager: Employee, event: CalendarEvent) -> None:
    require_manager(manager)
    notify(session, _everyone_but(session, manager), "event_removed", _event_values(event))
    session.delete(event)
    session.flush()


def _everyone_but(session: Session, actor: Employee) -> list[int]:
    query = select(Employee.id).where(Employee.deactivated_at.is_(None), Employee.id != actor.id)
    return list(session.scalars(query))


def _event_values(event: CalendarEvent) -> dict[str, str]:
    return {
        "title": event.title,
        "start_at": event.start_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
    }


def _absence_values(session: Session, absence: Absence) -> dict[str, str]:
    """Who and when. Never the reason: it is private (D9)."""
    person = session.get_one(Employee, absence.employee_id)
    return {
        "name": f"{person.first_name} {person.last_name}",
        "start_at": absence.start_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
        "end_at": absence.end_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
    }


def _require_room_for_request(session: Session, employee_id: int) -> None:
    """Refuse a worker who already has the most requests waiting for an answer.

    Requests whose time has passed do not count: the worker cannot cancel them.
    Not locked, like the cap on constraints.
    """
    waiting = session.scalar(
        select(func.count())
        .select_from(Absence)
        .where(
            Absence.employee_id == employee_id,
            Absence.status == ApprovalStatus.PENDING,
            Absence.end_at > local_time.now(),
        )
    )
    assert waiting is not None  # a count always returns a number
    if waiting >= MAX_PENDING_ABSENCES:
        raise TooManyPendingError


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
    else:
        _require_room_for_request(session, employee_id)
    session.add(absence)
    session.flush()
    values = _absence_values(session, absence)
    if absence.status == ApprovalStatus.APPROVED:
        _record_absence(session, audit.Action.ABSENCE_APPROVED, actor, absence)
        if absence.employee_id != actor.id:
            notify(session, [absence.employee_id], "absence_approved", values)
    else:
        notify(session, manager_ids(session), "absence_requested", values)
    return absence


def approve_absence(session: Session, manager: Employee, absence: Absence) -> None:
    decide(manager, absence, ApprovalStatus.APPROVED)
    session.flush()
    _record_absence(
        session, audit.Action.ABSENCE_APPROVED, manager, absence, before=ApprovalStatus.PENDING
    )
    notify(session, [absence.employee_id], "absence_approved", _absence_values(session, absence))


def reject_absence(session: Session, manager: Employee, absence: Absence) -> None:
    decide(manager, absence, ApprovalStatus.REJECTED)
    session.flush()
    _record_absence(
        session, audit.Action.ABSENCE_REJECTED, manager, absence, before=ApprovalStatus.PENDING
    )
    notify(session, [absence.employee_id], "absence_rejected", _absence_values(session, absence))


def cancel_absence(session: Session, actor: Employee, absence: Absence) -> None:
    """To change dates, cancel and request again."""
    require_owner_or_manager(actor, absence.employee_id)
    # A worker must not erase an absence that already happened.
    is_worker = actor.permission_role != PermissionRole.MANAGER
    if is_worker and absence.start_at <= local_time.now():
        raise AbsenceStartedError
    values = _absence_values(session, absence)
    if not is_worker:
        _record_absence(session, audit.Action.ABSENCE_CANCELLED, actor, absence)
    if absence.employee_id != actor.id:
        notify(session, [absence.employee_id], "absence_cancelled", values)
    else:
        others = [i for i in manager_ids(session) if i != actor.id]
        notify(session, others, "absence_withdrawn", values)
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
    session: Session, employee_ids: Sequence[int], start: datetime, end: datetime
) -> list[Absence]:
    """These employees' absences that block scheduling anywhere between `start` and `end`."""
    query = (
        select(Absence)
        .where(
            Absence.employee_id.in_(employee_ids),
            Absence.status == ApprovalStatus.APPROVED,
            Absence.start_at < end,
            Absence.end_at > start,
        )
        .order_by(Absence.start_at, Absence.id)
    )
    return list(session.scalars(query))


def _visible_absences(viewer: Employee) -> Select[Absence]:
    """The one place that decides whose absences a user sees.

    Managers see everyone's. Anyone else sees only their own, because an absence carries a
    personal reason.
    """
    query = select(Absence)
    if viewer.permission_role != PermissionRole.MANAGER:
        query = query.where(Absence.employee_id == viewer.id)
    return query


def view_calendar(
    session: Session, viewer: Employee, start: datetime, end: datetime
) -> CalendarView:
    """Everyone sees all events. Only managers see other people's absences."""
    events = select(CalendarEvent).where(CalendarEvent.start_at < end, CalendarEvent.end_at > start)
    absences = _visible_absences(viewer).where(Absence.start_at < end, Absence.end_at > start)
    return CalendarView(
        events=list(session.scalars(events.order_by(CalendarEvent.start_at, CalendarEvent.id))),
        absences=list(session.scalars(absences.order_by(Absence.start_at, Absence.id))),
    )


EntryKind = Literal["event", "absence"]
# At the same start time, events come before absences.
_KIND_ORDER: dict[EntryKind, int] = {"event": 0, "absence": 1}


@dataclass(frozen=True)
class Place:
    """Where a page of the upcoming list ended: the last entry's start time, kind and id.

    The list mixes two tables, so an id alone cannot say where to continue. Sorting by
    (start, kind, id) gives every entry one fixed place, and the next page starts after it.
    """

    start_at: datetime
    kind: EntryKind
    id: int


def place_of(entry: CalendarEvent | Absence) -> Place:
    kind: EntryKind = "event" if isinstance(entry, CalendarEvent) else "absence"
    return Place(entry.start_at, kind, entry.id)


def upcoming(
    session: Session, viewer: Employee, *, limit: int, after: Place | None = None
) -> list[CalendarEvent | Absence]:
    """Events and visible absences that have not ended yet, by start time.

    Each table is read up to `limit` rows past `after`, and the two lists are merged; the
    first `limit` of the merge are the page.
    """
    now = local_time.now()
    events = select(CalendarEvent).where(CalendarEvent.end_at > now)
    absences = _visible_absences(viewer).where(Absence.end_at > now)
    if after is not None:
        if after.kind == "event":
            events = events.where(
                tuple_(CalendarEvent.start_at, CalendarEvent.id) > (after.start_at, after.id)
            )
            absences = absences.where(Absence.start_at >= after.start_at)
        else:
            events = events.where(CalendarEvent.start_at > after.start_at)
            absences = absences.where(
                tuple_(Absence.start_at, Absence.id) > (after.start_at, after.id)
            )
    found: list[CalendarEvent | Absence] = [
        *session.scalars(events.order_by(CalendarEvent.start_at, CalendarEvent.id).limit(limit)),
        *session.scalars(absences.order_by(Absence.start_at, Absence.id).limit(limit)),
    ]

    def order(entry: CalendarEvent | Absence) -> tuple[datetime, int, int]:
        place = place_of(entry)
        return place.start_at, _KIND_ORDER[place.kind], place.id

    return sorted(found, key=order)[:limit]


def pending_absences(
    session: Session, manager: Employee, *, limit: int, after_id: int | None = None
) -> list[Absence]:
    """Requests waiting for a decision, oldest first."""
    require_manager(manager)
    query = select(Absence).where(Absence.status == ApprovalStatus.PENDING)
    if after_id is not None:
        query = query.where(Absence.id > after_id)
    return list(session.scalars(query.order_by(Absence.id).limit(limit)))
