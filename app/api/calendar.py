"""The calendar: general events from managers, and personal absences.

Everyone sees every event. An absence carries a personal reason, so a worker sees only their
own; asking for someone else's gets the same "not found" as a missing one.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.models import (
    Absence,
    ApprovalStatus,
    CalendarEvent,
    Employee,
    PermissionRole,
)
from app.services import calendar
from app.services.approvals import AlreadyDecidedError

router = APIRouter(tags=["calendar"])
managers_router = APIRouter(tags=["managers"])

TITLE_LENGTH = 100
DESCRIPTION_LENGTH = 1000
# The same lengths as a weekly constraint's reason and details.
REASON_LENGTH = 100
DETAILS_LENGTH = 500
# About two months: enough for a month view with the days around it.
MAX_RANGE_DAYS = 62

Limit = Annotated[int, Query(ge=1, le=100)]
AfterId = Annotated[int | None, Query(ge=1)]
Version = Annotated[int, Query()]


# Request bodies


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Period(_Strict):
    # AwareDatetime refuses a time without a time zone: the moment would be ambiguous.
    start_at: AwareDatetime
    end_at: AwareDatetime

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class EventFields(_Period):
    title: str = Field(min_length=1, max_length=TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_LENGTH)


class ChangedEvent(EventFields):
    version: int


class NewAbsence(_Period):
    reason: str = Field(min_length=1, max_length=REASON_LENGTH)
    details: str | None = Field(default=None, max_length=DETAILS_LENGTH)
    # Empty means "for me". A manager names the employee, and the absence is approved at once.
    employee_id: int | None = None


# Responses


class EventOut(BaseModel):
    kind: Literal["event"] = "event"
    id: int
    version: int
    title: str
    description: str | None
    start_at: datetime
    end_at: datetime


class AbsenceOut(BaseModel):
    kind: Literal["absence"] = "absence"
    id: int
    version: int
    employee_id: int
    employee_name: str
    start_at: datetime
    end_at: datetime
    reason: str
    details: str | None
    status: ApprovalStatus


class CalendarOut(BaseModel):
    events: list[EventOut]
    absences: list[AbsenceOut]


class UpcomingPage(BaseModel):
    # Mixed and sorted by start time; `kind` says which is which.
    entries: list[EventOut | AbsenceOut]
    # Pass as `after` to get the next page. Empty on the last page.
    next_after: str | None


class PendingPage(BaseModel):
    absences: list[AbsenceOut]
    next_after_id: int | None


# Shared helpers


def _local(moment: datetime) -> datetime:
    return moment.astimezone(local_time.LOCAL_ZONE)


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def _stale() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "stale_data")


def _event_out(row: CalendarEvent) -> EventOut:
    return EventOut(
        id=row.id,
        version=row.version,
        title=row.title,
        description=row.description,
        start_at=_local(row.start_at),
        end_at=_local(row.end_at),
    )


def _absences_out(database: Session, rows: list[Absence]) -> list[AbsenceOut]:
    ids = {row.employee_id for row in rows}
    people = {
        person.id: f"{person.first_name} {person.last_name}"
        for person in database.scalars(select(Employee).where(Employee.id.in_(ids)))
    }
    return [
        AbsenceOut(
            id=row.id,
            version=row.version,
            employee_id=row.employee_id,
            employee_name=people[row.employee_id],
            start_at=_local(row.start_at),
            end_at=_local(row.end_at),
            reason=row.reason,
            details=row.details,
            status=row.status,
        )
        for row in rows
    ]


def _event(database: Session, event_id: int, version: int | None = None) -> CalendarEvent:
    event = database.get(CalendarEvent, event_id)
    if event is None:
        raise _not_found()
    if version is not None and event.version != version:
        raise _stale()
    return event


def _absence(database: Session, absence_id: int, viewer: Employee, version: int) -> Absence:
    """The absence, if this viewer may see it. Otherwise the same 404 as a missing one."""
    absence = database.get(Absence, absence_id)
    is_manager = viewer.permission_role == PermissionRole.MANAGER
    if absence is None or (not is_manager and absence.employee_id != viewer.id):
        raise _not_found()
    if absence.version != version:
        raise _stale()
    return absence


def _absence_owner(database: Session, actor: Employee, employee_id: int | None) -> int:
    """Whose absence is being added. Someone else's employee id is "not found" for workers."""
    if employee_id is None or employee_id == actor.id:
        return actor.id
    if actor.permission_role != PermissionRole.MANAGER:
        raise _not_found()
    owner = database.get(Employee, employee_id)
    # A deactivated employee is never scheduled, so an absence for them means nothing.
    if owner is None or owner.deactivated_at is not None:
        raise _not_found()
    return owner.id


def _started() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "absence_started")


# The upcoming list's place is sent to the client as one opaque string:
# "<kind>.<id>.<start in microseconds since 1970, UTC>".
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _encode(place: calendar.Place) -> str:
    micros = (place.start_at - _EPOCH) // timedelta(microseconds=1)
    return f"{place.kind}.{place.id}.{micros}"


def _decode(text: str) -> calendar.Place:
    try:
        kind, entry_id, micros = text.split(".")
        if kind not in ("event", "absence"):
            raise ValueError(kind)
        start = _EPOCH + timedelta(microseconds=int(micros))
        return calendar.Place(start, "event" if kind == "event" else "absence", int(entry_id))
    except (ValueError, OverflowError):
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_cursor") from None


# Everyone


@router.get("/calendar")
def view_calendar(
    login: ReadyLogin, database: DatabaseSession, from_day: date, to_day: date
) -> CalendarOut:
    """Events and visible absences that touch these days (both included, Israel time)."""
    if to_day < from_day or (to_day - from_day).days >= MAX_RANGE_DAYS:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_period")
    start = local_time.start_of_day(from_day)
    end = local_time.start_of_day(to_day + timedelta(days=1))
    view = calendar.view_calendar(database, login.employee, start, end)
    return CalendarOut(
        events=[_event_out(row) for row in view.events],
        absences=_absences_out(database, view.absences),
    )


@router.get("/calendar/upcoming")
def upcoming(
    login: ReadyLogin,
    database: DatabaseSession,
    limit: Limit = 50,
    after: Annotated[str | None, Query(max_length=60)] = None,
) -> UpcomingPage:
    """What has not ended yet, soonest first: the list on the calendar screen."""
    place = None if after is None else _decode(after)
    # One more than asked for shows whether another page exists.
    found = calendar.upcoming(database, login.employee, limit=limit + 1, after=place)
    page = found[:limit]
    absences = iter(_absences_out(database, [row for row in page if isinstance(row, Absence)]))
    entries: list[EventOut | AbsenceOut] = [
        _event_out(row) if isinstance(row, CalendarEvent) else next(absences) for row in page
    ]
    return UpcomingPage(
        entries=entries,
        next_after=_encode(calendar.place_of(page[-1])) if len(found) > limit else None,
    )


@router.post("/absences", status_code=status.HTTP_201_CREATED)
def request_absence(body: NewAbsence, login: ReadyLogin, database: DatabaseSession) -> AbsenceOut:
    """A worker's request waits for a manager. A manager's entry is approved at once."""
    owner_id = _absence_owner(database, login.employee, body.employee_id)
    try:
        absence = calendar.add_absence(
            database,
            login.employee,
            employee_id=owner_id,
            start_at=body.start_at,
            end_at=body.end_at,
            reason=body.reason,
            details=body.details,
        )
    except calendar.AbsenceStartedError:
        raise _started() from None
    result = _absences_out(database, [absence])[0]
    database.commit()
    return result


@router.delete("/absences/{absence_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_absence(
    absence_id: int, version: Version, login: ReadyLogin, database: DatabaseSession
) -> None:
    """A worker cancels their own absence before it starts; a manager cancels any."""
    absence = _absence(database, absence_id, login.employee, version)
    try:
        calendar.cancel_absence(database, login.employee, absence)
    except calendar.AbsenceStartedError:
        raise _started() from None
    database.commit()


# Managers


@managers_router.post("/calendar/events", status_code=status.HTTP_201_CREATED)
def add_event(body: EventFields, login: ManagerLogin, database: DatabaseSession) -> EventOut:
    event = calendar.add_event(database, login.employee, **body.model_dump())
    result = _event_out(event)
    database.commit()
    return result


@managers_router.put("/calendar/events/{event_id}")
def edit_event(
    event_id: int, body: ChangedEvent, login: ManagerLogin, database: DatabaseSession
) -> EventOut:
    event = _event(database, event_id, body.version)
    calendar.update_event(database, login.employee, event, **body.model_dump(exclude={"version"}))
    result = _event_out(event)
    database.commit()
    return result


@managers_router.delete("/calendar/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: int, version: Version, login: ManagerLogin, database: DatabaseSession
) -> None:
    calendar.delete_event(database, login.employee, _event(database, event_id, version))
    database.commit()


@managers_router.get("/absences/pending")
def list_pending_absences(
    login: ManagerLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> PendingPage:
    """Requests waiting for a decision, oldest first."""
    found = calendar.pending_absences(database, login.employee, limit=limit + 1, after_id=after_id)
    page = found[:limit]
    return PendingPage(
        absences=_absences_out(database, page),
        next_after_id=page[-1].id if len(found) > limit else None,
    )


def _decide(
    absence_id: int, version: int, login: ManagerLogin, database: Session, approve: bool
) -> None:
    absence = _absence(database, absence_id, login.employee, version)
    decision = calendar.approve_absence if approve else calendar.reject_absence
    try:
        decision(database, login.employee, absence)
    except AlreadyDecidedError:
        raise ApiError(status.HTTP_409_CONFLICT, "already_decided") from None
    database.commit()


@managers_router.post("/absences/{absence_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve_absence(
    absence_id: int, version: Version, login: ManagerLogin, database: DatabaseSession
) -> None:
    _decide(absence_id, version, login, database, approve=True)


@managers_router.post("/absences/{absence_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_absence(
    absence_id: int, version: Version, login: ManagerLogin, database: DatabaseSession
) -> None:
    _decide(absence_id, version, login, database, approve=False)
