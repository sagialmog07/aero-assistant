"""An employee's week: constraints and preferred days (the "my constraints" screen).

Employees work on their own entries; general managers on anyone's, at any time. The rules
live in `services/planning/constraints.py` and `services/planning/submissions.py`; this file only
maps HTTP to them.

Privacy: a constraint's reason is personal. Anyone other than its owner and general
managers gets "not found", the same answer as for an entry that does not exist, so they
cannot even learn that it exists.
"""

from datetime import date, datetime
from typing import Annotated, Self

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.api.inputs import Day, Moment
from app.local_time import LOCAL_ZONE
from app.models import (
    Absence,
    DayPreference,
    Employee,
    EmployeeConstraint,
    JobRole,
    PermissionRole,
)
from app.services.people.permissions import NotOwnerError, require_owner_or_manager
from app.services.planning import constraints, limiting_employees, needed_days, submissions
from app.services.planning.weeks import (
    DeadlinePassedError,
    NotAWeekStartError,
    WeekNotOpenError,
    find_deadline,
)

router = APIRouter(tags=["availability"])
# General managers only; tagged so that tests/test_users_api.py checks each one.
managers_router = APIRouter(tags=["managers"])

# A reason is a word or two ("wedding"); details are a sentence or two.
REASON_LENGTH = 100
DETAILS_LENGTH = 500
NOTE_LENGTH = 200


# Request bodies


class _Strict(BaseModel):
    # Unknown fields are refused, so a typo is not silently ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConstraintFields(_Strict):
    start_at: Moment
    end_at: Moment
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
    day: Day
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


class WeekAbsenceOut(BaseModel):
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
    # The employee's own number, a manager's number, and the contract. If the employee
    # does not submit, the manager's number counts, or else the contract.
    desired_shifts: int | None
    manager_desired_shifts: int | None
    contract_shifts: int
    # The week's owner is a general manager, who has no shift number.
    general_manager: bool
    # Send back as `version` when saving the shift count. Empty if nothing is saved yet.
    submission_version: int | None
    constraints: list[ConstraintOut]
    preferences: list[PreferenceOut]
    absences: list[WeekAbsenceOut]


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


def _absence_out(row: Absence) -> WeekAbsenceOut:
    return WeekAbsenceOut(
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
    if isinstance(error, constraints.TooManyConstraintsError):
        return ApiError(status.HTTP_409_CONFLICT, "too_many_constraints")
    raise error


_REFUSALS = (
    DeadlinePassedError,
    WeekNotOpenError,
    constraints.ReplacedEntryError,
    constraints.TooManyConstraintsError,
)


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
        desired_shifts=view.desired_shifts,
        manager_desired_shifts=view.manager_desired_shifts,
        contract_shifts=view.contract_shifts,
        general_manager=view.general_manager,
        submission_version=view.submission_version,
        constraints=[_constraint_out(row) for row in view.constraints],
        preferences=[_preference_out(row) for row in view.preferences],
        absences=[_absence_out(row) for row in view.absences],
    )


@router.get("/me/weeks/{week_start}")
def my_week(week_start: Day, login: ReadyLogin, database: DatabaseSession) -> WeekOut:
    """`week_start` is a Sunday."""
    return _week(database, login.employee, login.employee.id, week_start)


class NeedOut(BaseModel):
    level: needed_days.Level
    positions: int
    free_people: int  # qualified, and no constraint or absence then


class KindNeedOut(NeedOut):
    job_role: JobRole
    tool_id: int
    tool_name: str
    lead: bool  # only the lead positions; otherwise all of the role's positions


class NeededDayOut(NeedOut):
    day: Day
    # `level` is the hardest of the whole day and of its kinds of position.
    kinds: list[KindNeedOut]


class NeededDaysOut(BaseModel):
    week_start: Day
    days: list[NeededDayOut]  # only days that have shifts


@router.get("/me/weeks/{week_start}/needed-days")
def my_needed_days(week_start: Day, login: ReadyLogin, database: DatabaseSession) -> NeededDaysOut:
    """How hard each day is to staff, for a week the caller can still edit. Numbers only:
    nobody's name, constraint or place in the roster.
    """
    try:
        days = needed_days.needed_days(database, login.employee, week_start)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    except (WeekNotOpenError, DeadlinePassedError) as error:
        raise _week_refusal(error) from None
    return NeededDaysOut(
        week_start=week_start,
        days=[
            NeededDayOut(
                day=found.day,
                level=found.level,
                positions=found.all.positions,
                free_people=found.all.free_people,
                kinds=[
                    KindNeedOut(
                        job_role=kind.role,
                        tool_id=kind.tool_id,
                        tool_name=kind.tool_name,
                        lead=kind.lead,
                        level=need.level,
                        positions=need.positions,
                        free_people=need.free_people,
                    )
                    for kind, need in found.kinds
                ],
            )
            for found in days
        ],
    )


@router.get("/employees/{employee_id}/weeks/{week_start}")
def employee_week(
    employee_id: int, week_start: Day, login: ReadyLogin, database: DatabaseSession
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


# The weekly submission: shift count, "send", deadline and the manager's view


class DesiredShifts(_Strict):
    # The service applies the real limit: 7 for the employee, the contract for a manager.
    count: int = Field(ge=0, le=100)
    # `submission_version` from the week the screen showed; null if it had none.
    version: int | None


# Two saves that both create the week's first record: the second one hits these.
_SUBMISSION_UNIQUE = "uq_weekly_submission"
_DEADLINE_UNIQUE = "uq_week_deadline"


def _stale() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "stale_data")


def _created_meanwhile(error: IntegrityError, constraint: str) -> ApiError:
    """Someone else created the record a moment ago: the screen is out of date."""
    if constraint in str(error.orig):
        return _stale()
    raise error


def _set_desired(
    database: Session, actor: Employee, employee_id: int, week_start: date, body: DesiredShifts
) -> WeekOut:
    try:
        # Checked before the version, so that a stranger learns nothing from the answer.
        require_owner_or_manager(actor, employee_id)
        found = submissions.find_submission(database, employee_id, week_start)
        if body.version != (None if found is None else found.version):
            raise _stale()
        submissions.set_desired_shifts(database, actor, employee_id, week_start, body.count)
        database.commit()
    except IntegrityError as error:
        raise _created_meanwhile(error, _SUBMISSION_UNIQUE) from None
    except NotOwnerError:
        raise _not_found() from None
    except submissions.TooManyShiftsError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "too_many_shifts") from None
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    return _week(database, actor, employee_id, week_start)


@router.put("/me/weeks/{week_start}/desired-shifts")
def set_my_desired_shifts(
    week_start: Day, body: DesiredShifts, login: ReadyLogin, database: DatabaseSession
) -> WeekOut:
    """From 0 to 7, even above the contract; the manager decides."""
    return _set_desired(database, login.employee, login.employee.id, week_start, body)


@router.put("/employees/{employee_id}/weeks/{week_start}/desired-shifts")
def set_employee_desired_shifts(
    employee_id: int,
    week_start: Day,
    body: DesiredShifts,
    login: ReadyLogin,
    database: DatabaseSession,
) -> WeekOut:
    """For a general manager: from 0 up to the worker's contract, at any time."""
    if database.get(Employee, employee_id) is None:
        raise _not_found()
    return _set_desired(database, login.employee, employee_id, week_start, body)


@router.post("/me/weeks/{week_start}/submit")
def submit_my_week(week_start: Day, login: ReadyLogin, database: DatabaseSession) -> WeekOut:
    """The "send" button. Only the employee presses it; editing stays open until the
    deadline, and changes after "send" need no second "send".
    """
    try:
        submissions.submit_week(database, login.employee, login.employee.id, week_start)
        database.commit()
    except IntegrityError as error:
        raise _created_meanwhile(error, _SUBMISSION_UNIQUE) from None
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    except _REFUSALS as error:
        raise _week_refusal(error) from None
    return _week(database, login.employee, login.employee.id, week_start)


class DeadlineIn(_Strict):
    edit_deadline: Moment
    # The version the screen showed; null if no deadline was set yet.
    version: int | None


class DeadlineOut(BaseModel):
    week_start: date
    edit_deadline: datetime
    version: int


@managers_router.put("/weeks/{week_start}/deadline")
def set_deadline(
    week_start: Day, body: DeadlineIn, login: ManagerLogin, database: DatabaseSession
) -> DeadlineOut:
    """Set or move the week's deadline. Moving it later opens the week again."""
    found = find_deadline(database, week_start)
    if body.version != (None if found is None else found.version):
        raise _stale()
    try:
        deadline = submissions.set_deadline(
            database, login.employee, week_start, body.edit_deadline
        )
        result = DeadlineOut(
            week_start=week_start,
            edit_deadline=_local(deadline.edit_deadline),
            version=deadline.version,
        )
        database.commit()
    except IntegrityError as error:
        raise _created_meanwhile(error, _DEADLINE_UNIQUE) from None
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return result


class OpenDaysOut(BaseModel):
    weekdays: int  # Sunday to Thursday
    weekend: int  # Friday and Saturday


class EmployeeStatusOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    submitted: bool
    desired_shifts: int
    open_days: OpenDaysOut


class WeekStatusOut(BaseModel):
    week_start: date
    deadline: datetime | None
    # Send back as `version` when moving the deadline.
    deadline_version: int | None
    submitted_count: int
    expected_count: int
    employees: list[EmployeeStatusOut]


@managers_router.get("/weeks/{week_start}/status")
def week_status(week_start: Day, login: ManagerLogin, database: DatabaseSession) -> WeekStatusOut:
    """ "Submitted 11/12", and for each person: sent or not, shift count and open days.

    General managers and deactivated people are not counted. No reasons are shown here.
    """
    try:
        overview = submissions.week_overview(database, login.employee, week_start)
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    rows = [
        EmployeeStatusOut(
            employee_id=row.employee.id,
            first_name=row.employee.first_name,
            last_name=row.employee.last_name,
            submitted=row.submitted,
            desired_shifts=row.desired_shifts,
            open_days=OpenDaysOut(weekdays=row.open_days.weekdays, weekend=row.open_days.weekend),
        )
        for row in overview.employees
    ]
    return WeekStatusOut(
        week_start=week_start,
        deadline=None if overview.deadline is None else _local(overview.deadline),
        deadline_version=overview.deadline_version,
        submitted_count=sum(row.submitted for row in rows),
        expected_count=len(rows),
        employees=rows,
    )


class LimitingEmployeeOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    blocked_positions: int
    open_days: OpenDaysOut


@managers_router.get("/weeks/{week_start}/limiting-employees")
def week_limiting_employees(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> list[LimitingEmployeeOut]:
    """The 7 people whose constraints and approved absences block the most positions they
    are qualified for, in the week's shifts. No reasons are shown here.
    """
    try:
        rows = limiting_employees.most_limiting(database, login.employee, week_start)
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return [
        LimitingEmployeeOut(
            employee_id=row.employee.id,
            first_name=row.employee.first_name,
            last_name=row.employee.last_name,
            blocked_positions=row.blocked_positions,
            open_days=OpenDaysOut(weekdays=row.open_days.weekdays, weekend=row.open_days.weekend),
        )
        for row in rows
    ]


# Included with the rest of this file's requests.
router.include_router(managers_router)
