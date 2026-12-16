"""Office work (עובדי משרד): requirements for a day and the people put on them. General
managers only. Staffed by hand; see `app/services/rostering/office.py` and D39.
"""

from datetime import date, datetime
from typing import Self

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.rostering.shifts.common import assignment_refusal
from app.models import (
    MAX_OFFICE_HEADCOUNT,
    OFFICE_PROJECT_LENGTH,
    Employee,
    JobRole,
    OfficeAssignment,
    OfficeDuty,
)
from app.services.rostering import assignments, office

router = APIRouter(tags=["managers"])

MAX_HOURS = 24


class DutyFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_role: JobRole
    headcount: int = Field(ge=1, le=MAX_OFFICE_HEADCOUNT)
    project_number: str | None = Field(default=None, min_length=1, max_length=OFFICE_PROJECT_LENGTH)
    start_at: datetime
    end_at: datetime

    @model_validator(mode="after")
    def _hours(self) -> Self:
        if not (local_time.has_time_zone(self.start_at) and local_time.has_time_zone(self.end_at)):
            raise ValueError("the hours need a time zone")
        length = self.end_at - self.start_at
        if length.total_seconds() <= 0 or length.total_seconds() > MAX_HOURS * 3600:
            raise ValueError("the hours must end after they start, within 24 hours")
        return self


class ChangedDuty(DutyFields):
    version: int


class Person(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int
    confirm_unavailable: bool = False


class OfficePersonOut(BaseModel):
    employee_id: int
    name: str


class OfficeDutyOut(BaseModel):
    id: int
    version: int
    job_role: JobRole
    headcount: int
    project_number: str | None
    start_at: datetime
    end_at: datetime
    people: list[OfficePersonOut]


def _out(database: Session, duty: OfficeDuty, placed: list[OfficeAssignment]) -> OfficeDutyOut:
    people = []
    for entry in placed:
        person = database.get_one(Employee, entry.employee_id)
        people.append(
            OfficePersonOut(employee_id=person.id, name=f"{person.first_name} {person.last_name}")
        )
    return OfficeDutyOut(
        id=duty.id,
        version=duty.version,
        job_role=duty.job_role,
        headcount=duty.headcount,
        project_number=duty.project_number,
        start_at=duty.start_at,
        end_at=duty.end_at,
        people=people,
    )


def _find(database: Session, duty_id: int) -> OfficeDuty:
    duty = database.get(OfficeDuty, duty_id)
    if duty is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return duty


def _details(body: DutyFields) -> office.Details:
    return office.Details(
        job_role=body.job_role,
        headcount=body.headcount,
        project_number=body.project_number,
        start_at=body.start_at,
        end_at=body.end_at,
    )


PLACING_REFUSALS = (
    office.DutyFullError,
    office.WrongRoleError,
    office.AlreadyOnDutyError,
    assignments.ConfirmationNeededError,
    assignments.DeactivatedError,
    assignments.OverlapError,
)


def _refusal(error: Exception) -> ApiError:
    """Why the duty cannot be changed that way."""
    if isinstance(error, office.DutyHasPeopleError):
        return ApiError(status.HTTP_409_CONFLICT, "office_duty_has_people")
    if isinstance(error, office.TooFewPlacesError):
        return ApiError(status.HTTP_409_CONFLICT, "office_too_few_places")
    if isinstance(error, office.DutyFullError):
        return ApiError(status.HTTP_409_CONFLICT, "office_duty_full")
    if isinstance(error, office.WrongRoleError):
        return ApiError(status.HTTP_409_CONFLICT, "office_wrong_role")
    if isinstance(error, office.AlreadyOnDutyError):
        return ApiError(status.HTTP_409_CONFLICT, "office_already_on_duty")
    return assignment_refusal(error)


@router.get("/weeks/{week_start}/office-duties")
def list_duties(
    week_start: date, login: ManagerLogin, database: DatabaseSession
) -> list[OfficeDutyOut]:
    """The week's requirements by start, with the people on each."""
    return [
        _out(database, duty, placed)
        for duty, placed in office.duties_of_week(database, login.employee, week_start)
    ]


@router.post("/office-duties", status_code=status.HTTP_201_CREATED)
def create_duty(body: DutyFields, login: ManagerLogin, database: DatabaseSession) -> OfficeDutyOut:
    duty = office.create_duty(database, login.employee, _details(body))
    result = _out(database, duty, [])
    database.commit()
    return result


@router.put("/office-duties/{duty_id}")
def change_duty(
    duty_id: int, body: ChangedDuty, login: ManagerLogin, database: DatabaseSession
) -> OfficeDutyOut:
    duty = _find(database, duty_id)
    try:
        office.update_duty(database, login.employee, duty, _details(body), version=body.version)
    except (office.DutyHasPeopleError, office.TooFewPlacesError) as error:
        raise _refusal(error) from None
    except IntegrityError as error:
        if office.is_overlap(error):
            raise ApiError(status.HTTP_409_CONFLICT, "overlap") from None
        raise
    result = _out(database, duty, office.people_of(database, duty))
    database.commit()
    return result


@router.delete("/office-duties/{duty_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_duty(
    duty_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> Response:
    duty = _find(database, duty_id)
    try:
        office.delete_duty(database, login.employee, duty, version=version)
    except office.DutyHasPeopleError as error:
        raise _refusal(error) from None
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/office-duties/{duty_id}/people", status_code=status.HTTP_201_CREATED)
def add_person(
    duty_id: int, body: Person, login: ManagerLogin, database: DatabaseSession
) -> OfficeDutyOut:
    duty = _find(database, duty_id)
    employee = database.get(Employee, body.employee_id)
    if employee is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    try:
        office.assign(
            database,
            login.employee,
            duty,
            employee,
            confirm_unavailable=body.confirm_unavailable,
        )
    except PLACING_REFUSALS as error:
        database.rollback()
        raise _refusal(error) from None
    result = _out(database, duty, office.people_of(database, duty))
    database.commit()
    return result


@router.delete("/office-duties/{duty_id}/people/{employee_id}")
def remove_person(
    duty_id: int, employee_id: int, login: ManagerLogin, database: DatabaseSession
) -> OfficeDutyOut:
    duty = _find(database, duty_id)
    if not office.unassign(database, login.employee, duty, employee_id):
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    result = _out(database, duty, office.people_of(database, duty))
    database.commit()
    return result
