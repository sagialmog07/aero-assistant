"""An employee's week: constraints and preferred days (the "my constraints" screen).

Employees work on their own entries; general managers on anyone's, at any time. The rules
live in `services/constraints.py` and `services/submissions.py`; this file only maps
HTTP to them.

Privacy: a constraint's reason is personal. Anyone other than its owner and general
managers gets "not found", the same answer as for an entry that does not exist, so they
cannot even learn that it exists.
"""

from datetime import date, datetime
from typing import Annotated, Self

from fastapi import APIRouter, Query, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ReadyLogin
from app.api.errors import ApiError
from app.local_time import LOCAL_ZONE
from app.models import Absence, DayPreference, Employee, EmployeeConstraint, PermissionRole
from app.services import constraints, submissions
from app.services.permissions import NotOwnerError
from app.services.weeks import DeadlinePassedError, WeekNotOpenError

router = APIRouter(tags=["availability"])

# A reason is a word or two ("wedding"); details are a sentence or two.
REASON_LENGTH = 100
DETAILS_LENGTH = 500
NOTE_LENGTH = 200


# Request bodies


class _Strict(BaseModel):
    # Unknown fields are refused, so a typo is not silently ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConstraintFields(_Strict):
    # AwareDatetime refuses a time without a time zone: the moment would be ambiguous.
    start_at: AwareDatetime
    end_at: AwareDatetime
    reason: str = Field(min_length=1, max_length=REASON_LENGTH)
    details: str | None = Field(default=None, max_length=DETAILS_LENGTH)

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class NewConstraint(ConstraintFields):
    # Empty means "for me". A manager names the employee.
    employee_id: int | None = None


class ChangedConstraint(ConstraintFields):
    # The version the screen showed. If someone saved in between, the change is refused.
    version: int


class PreferenceFields(_Strict):
    day: date
    note: str | None = Field(default=None, max_length=NOTE_LENGTH)


class NewPreference(PreferenceFields):
    employee_id: int | None = None


class ChangedPreference(PreferenceFields):
    version: int


# Responses


class ConstraintOut(BaseModel):
    id: int
    employee_id: int
    start_at: datetime
    end_at: datetime
    reason: str
    details: str | None
    set_by_manager: bool
    # True only in a manager's view: the owner changed or deleted this manager entry.
    # It still counts if the owner does not submit.
    replaced_by_owner: bool
    version: int


class PreferenceOut(BaseModel):
    id: int
    employee_id: int
    day: date
    note: str | None
    set_by_manager: bool
    replaced_by_owner: bool
    version: int


class AbsenceOut(BaseModel):
    """An approved absence from the calendar. Changed only there."""

    id: int
    start_at: datetime
    end_at: datetime
    reason: str


class WeekOut(BaseModel):
    employee_id: int
    week_start: date
    deadline: datetime | None
    editable: bool
    submitted: bool
    constraints: list[ConstraintOut]
    preferences: list[PreferenceOut]
    absences: list[AbsenceOut]


def _local(moment: datetime) -> datetime:
    # Shown in Israel time, so the screen displays the hour as people know it.
    return moment.astimezone(LOCAL_ZONE)


def _constraint_out(row: EmployeeConstraint) -> ConstraintOut:
    return ConstraintOut(
        id=row.id,
        employee_id=row.employee_id,
        start_at=_local(row.start_at),
        end_at=_local(row.end_at),
        reason=row.reason,
        details=row.details,
        set_by_manager=row.set_by_manager,
        replaced_by_owner=row.replaced_by_owner,
        version=row.version,
    )


def _preference_out(row: DayPreference) -> PreferenceOut:
    return PreferenceOut(
        id=row.id,
        employee_id=row.employee_id,
        day=row.day,
        note=row.note,
        set_by_manager=row.set_by_manager,
        replaced_by_owner=row.replaced_by_owner,
        version=row.version,
    )


def _absence_out(row: Absence) -> AbsenceOut:
    return AbsenceOut(
        id=row.id, start_at=_local(row.start_at), end_at=_local(row.end_at), reason=row.reason
    )


# Shared checks


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def _visible[Entry: (EmployeeConstraint, DayPreference)](
    database: Session, model: type[Entry], entry_id: int, viewer: Employee
) -> Entry:
    """The entry, if this viewer may see it. Otherwise the same 404 as a missing one."""
    entry = database.get(model, entry_id)
    if entry is None:
        raise _not_found()
    is_manager = viewer.permission_role == PermissionRole.MANAGER
    if not is_manager and (entry.employee_id != viewer.id or entry.replaced_by_owner):
        # The owner no longer sees a manager entry they replaced.
        raise _not_found()
    return entry


def _require_version(entry: EmployeeConstraint | DayPreference, version: int) -> None:
    """Refuse a change based on an old copy. The database checks again when saving."""
    if entry.version != version:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")


def _target(login_employee: Employee, employee_id: int | None, database: Session) -> int:
    """Whose entry is being added. Someone else's employee id is "not found" for workers."""
    if employee_id is None or employee_id == login_employee.id:
        return login_employee.id
    if login_employee.permission_role != PermissionRole.MANAGER:
        raise _not_found()
    if database.get(Employee, employee_id) is None:
        raise _not_found()
    return employee_id


def _week_refusal(error: Exception) -> ApiError:
    if isinstance(error, DeadlinePassedError):
        return ApiError(status.HTTP_403_FORBIDDEN, "deadline_passed")
    if isinstance(error, WeekNotOpenError):
        return ApiError(status.HTTP_403_FORBIDDEN, "week_not_open")
    if isinstance(error, constraints.ReplacedEntryError):
        return _not_found()
    raise error


_REFUSALS = (DeadlinePassedError, WeekNotOpenError, constraints.ReplacedEntryError)


# The week


def _week(database: Session, viewer: Employee, employee_id: int, week_start: date) -> WeekOut:
    try:
        view = submissions.week_view(database, viewer, employee_id, week_start)
    except NotOwnerError:
        raise _not_found() from None
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return WeekOut(
        employee_id=employee_id,
        week_start=week_start,
        deadline=None if view.deadline is None else _local(view.deadline),
        editable=view.editable,
        submitted=view.submitted,
        constraints=[_constraint_out(row) for row in view.constraints],
        preferences=[_preference_out(row) for row in view.preferences],
        absences=[_absence_out(row) for row in view.absences],
    )


@router.get("/me/weeks/{week_start}")
def my_week(week_start: date, login: ReadyLogin, database: DatabaseSession) -> WeekOut:
    """`week_start` is a Sunday."""
    return _week(database, login.employee, login.employee.id, week_start)


@router.get("/employees/{employee_id}/weeks/{week_start}")
def employee_week(
    employee_id: int, week_start: date, login: ReadyLogin, database: DatabaseSession
) -> WeekOut:
    """For general managers (and for the employee themselves)."""
    if database.get(Employee, employee_id) is None:
        raise _not_found()
    return _week(database, login.employee, employee_id, week_start)


# Constraints


@router.post("/constraints", status_code=status.HTTP_201_CREATED)
def add_constraint(
    body: NewConstraint, login: ReadyLogin, database: DatabaseSession
) -> ConstraintOut:
    employee_id = _target(login.employee, body.employee_id, database)
    try:
        row = constraints.add_constraint(
            database,
            login.employee,
            employee_id=employee_id,
            start_at=body.start_at,
            end_at=body.end_at,
            reason=body.reason,
            details=body.details,
        )
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    result = _constraint_out(row)
    database.commit()
    return result


@router.put("/constraints/{constraint_id}")
def change_constraint(
    constraint_id: int, body: ChangedConstraint, login: ReadyLogin, database: DatabaseSession
) -> ConstraintOut:
    """The answer may carry a new id: an owner's change to a manager's entry is a new row."""
    entry = _visible(database, EmployeeConstraint, constraint_id, login.employee)
    _require_version(entry, body.version)
    try:
        row = constraints.update_constraint(
            database,
            login.employee,
            entry,
            start_at=body.start_at,
            end_at=body.end_at,
            reason=body.reason,
            details=body.details,
        )
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    result = _constraint_out(row)
    database.commit()
    return result


@router.delete("/constraints/{constraint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_constraint(
    constraint_id: int,
    version: Annotated[int, Query()],
    login: ReadyLogin,
    database: DatabaseSession,
) -> None:
    entry = _visible(database, EmployeeConstraint, constraint_id, login.employee)
    _require_version(entry, version)
    try:
        constraints.delete_entry(database, login.employee, entry)
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    database.commit()


# Preferred days


def _day_taken() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "day_already_preferred")


@router.post("/preferences", status_code=status.HTTP_201_CREATED)
def add_preference(
    body: NewPreference, login: ReadyLogin, database: DatabaseSession
) -> PreferenceOut:
    employee_id = _target(login.employee, body.employee_id, database)
    try:
        row = constraints.add_preference(
            database, login.employee, employee_id=employee_id, day=body.day, note=body.note
        )
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    except IntegrityError:
        raise _day_taken() from None
    result = _preference_out(row)
    database.commit()
    return result


@router.put("/preferences/{preference_id}")
def change_preference(
    preference_id: int, body: ChangedPreference, login: ReadyLogin, database: DatabaseSession
) -> PreferenceOut:
    entry = _visible(database, DayPreference, preference_id, login.employee)
    _require_version(entry, body.version)
    try:
        row = constraints.update_preference(
            database, login.employee, entry, day=body.day, note=body.note
        )
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    except IntegrityError:
        raise _day_taken() from None
    result = _preference_out(row)
    database.commit()
    return result


@router.delete("/preferences/{preference_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preference(
    preference_id: int,
    version: Annotated[int, Query()],
    login: ReadyLogin,
    database: DatabaseSession,
) -> None:
    entry = _visible(database, DayPreference, preference_id, login.employee)
    _require_version(entry, version)
    try:
        constraints.delete_entry(database, login.employee, entry)
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    database.commit()
