"""The coordinator's weekly priorities (D18). General managers only."""

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.models import MAX_CERTIFIED_COUNT, Employee, PriorityKind, ShiftDemand
from app.services import tools
from app.services.planning import priorities
from app.services.planning.weeks import NotAWeekStartError

router = APIRouter(tags=["managers"])

# Ids are Postgres integers; a bigger number could only be a mistake.
Id = Annotated[int, Field(ge=1, le=2**31 - 1)]


class _New(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PersonOnShiftIn(_New):
    kind: Literal[PriorityKind.PERSON_ON_SHIFT]
    employee_id: Id
    shift_id: Id


class PersonNotOnDayIn(_New):
    kind: Literal[PriorityKind.PERSON_NOT_ON_DAY]
    employee_id: Id
    day: Day


class CertifiedOnShiftIn(_New):
    kind: Literal[PriorityKind.CERTIFIED_ON_SHIFT]
    shift_id: Id
    certification_tool_id: Id
    count: int = Field(ge=1, le=MAX_CERTIFIED_COUNT)


class NotDaysInARowIn(_New):
    kind: Literal[PriorityKind.NOT_DAYS_IN_A_ROW]
    employee_id: Id


NewPriority = Annotated[
    PersonOnShiftIn | PersonNotOnDayIn | CertifiedOnShiftIn | NotDaysInARowIn,
    Field(discriminator="kind"),
]


class PriorityPersonOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str


class PriorityShiftOut(BaseModel):
    shift_id: int
    location: str
    tool_name: str
    report_at: datetime
    end_at: datetime


class PriorityOut(BaseModel):
    id: int
    kind: PriorityKind
    person: PriorityPersonOut | None
    # Empty for a shift that was cancelled or moved out of the week (reason `shift_gone`).
    shift: PriorityShiftOut | None
    day: date | None
    certification_tool_id: int | None
    certification_name: str | None
    count: int | None
    met: bool
    reason: priorities.PriorityReason | None  # why not, when not met
    created_by: PriorityPersonOut
    created_at: datetime


class PrioritiesOut(BaseModel):
    week_start: Day
    priorities: list[PriorityOut]


def _person(employee: Employee) -> PriorityPersonOut:
    return PriorityPersonOut(
        employee_id=employee.id, first_name=employee.first_name, last_name=employee.last_name
    )


def _shift(shift: ShiftDemand) -> PriorityShiftOut:
    return PriorityShiftOut(
        shift_id=shift.id,
        location=shift.location,
        tool_name=shift.tool.name,
        report_at=shift.report_at.astimezone(local_time.LOCAL_ZONE),
        end_at=shift.end_at.astimezone(local_time.LOCAL_ZONE),
    )


def _out(found: priorities.PriorityStatus) -> PriorityOut:
    row = found.row
    return PriorityOut(
        id=row.id,
        kind=row.kind,
        person=None if found.employee is None else _person(found.employee),
        shift=None if found.shift is None else _shift(found.shift),
        day=row.day,
        certification_tool_id=row.certification_tool_id,
        certification_name=None if row.certification_tool is None else row.certification_tool.name,
        count=row.count,
        met=found.met,
        reason=found.reason,
        created_by=_person(found.created_by),
        created_at=row.created_at.astimezone(local_time.LOCAL_ZONE),
    )


def _not_a_week() -> ApiError:
    return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")


@router.get("/weeks/{week_start}/priorities")
def week_priorities(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> PrioritiesOut:
    """The week's priorities, with whether each is met by the roster as it is now."""
    try:
        found = priorities.week_priorities(database, login.employee, week_start)
    except NotAWeekStartError:
        raise _not_a_week() from None
    return PrioritiesOut(week_start=week_start, priorities=[_out(entry) for entry in found])


@router.post("/weeks/{week_start}/priorities", status_code=status.HTTP_201_CREATED)
def add_priority(
    week_start: Day, body: NewPriority, login: ManagerLogin, database: DatabaseSession
) -> PriorityOut:
    fields = body.model_dump(exclude={"kind"})
    try:
        row = priorities.add(database, login.employee, week_start, body.kind, **fields)
    except NotAWeekStartError:
        raise _not_a_week() from None
    except priorities.EmployeeNotSchedulableError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "employee_not_schedulable") from None
    except priorities.ShiftNotInWeekError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "shift_not_in_week") from None
    except priorities.UnknownToolError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except priorities.DayNotInWeekError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "day_not_in_week") from None
    except priorities.TooManyPrioritiesError:
        raise ApiError(status.HTTP_409_CONFLICT, "too_many_priorities") from None
    except priorities.DuplicatePriorityError:
        raise ApiError(status.HTTP_409_CONFLICT, "duplicate_priority") from None
    database.commit()
    [found] = [
        entry
        for entry in priorities.week_priorities(database, login.employee, week_start)
        if entry.row.id == row.id
    ]
    return _out(found)


@router.delete(
    "/weeks/{week_start}/priorities/{priority_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_priority(
    week_start: Day, priority_id: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    try:
        priorities.remove(database, login.employee, week_start, priority_id)
    except NotAWeekStartError:
        raise _not_a_week() from None
    except priorities.PriorityNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "priority_not_found") from None
    database.commit()
