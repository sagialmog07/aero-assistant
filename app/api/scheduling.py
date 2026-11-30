"""Running the scheduler. General managers only."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.models import Algorithm, Employee, JobRole, ScheduleRun
from app.services import scheduling

router = APIRouter(tags=["managers"])


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Empty means "pick one". Send an earlier run's seed to break ties the same way.
    seed: int | None = Field(default=None, ge=0, le=scheduling.MAX_SEED)


class PersonOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str


class MissingOut(BaseModel):
    shift_id: int
    slot_id: int
    job_role: JobRole
    position: int
    # "no_candidate", or "time_limit" if the run stopped before reaching the position.
    reason: str
    # Free and qualified, but already at the shifts they asked for. Ask one of them.
    options: list[PersonOut]


class RunOut(BaseModel):
    id: int
    week_start: Day
    seed: int
    algorithm: Algorithm
    ran_by_id: int
    ran_at: datetime
    filled_count: int
    timed_out: bool
    # As it was when the run ended. The week's shifts show the roster as it is now.
    missing: list[MissingOut]


class NewRunOut(RunOut):
    # They were treated as available except for what a manager entered for them.
    not_submitted: list[PersonOut]


def _person(employee: Employee) -> PersonOut:
    return PersonOut(
        employee_id=employee.id, first_name=employee.first_name, last_name=employee.last_name
    )


def _run_out(database: Session, run: ScheduleRun) -> RunOut:
    ids = {option for entry in run.missing for option in entry["options"]}
    people = {
        person.id: _person(person)
        for person in database.scalars(select(Employee).where(Employee.id.in_(ids)))
    }
    return RunOut(
        id=run.id,
        week_start=run.week_start,
        seed=run.seed,
        algorithm=run.algorithm,
        ran_by_id=run.run_by_id,
        ran_at=run.ran_at.astimezone(local_time.LOCAL_ZONE),
        filled_count=run.filled_count,
        timed_out=run.timed_out,
        missing=[
            MissingOut(**(entry | {"options": [people[option] for option in entry["options"]]}))
            for entry in run.missing
        ],
    )


@router.post("/weeks/{week_start}/schedule", status_code=status.HTTP_201_CREATED)
def run_scheduler(
    week_start: Day, body: RunRequest, login: ManagerLogin, database: DatabaseSession
) -> NewRunOut:
    """Fill the week's empty positions. Existing assignments are kept."""
    try:
        outcome = scheduling.run_week(database, login.employee, week_start, body.seed)
    except scheduling.SchedulerBusyError:
        raise ApiError(status.HTTP_409_CONFLICT, "schedule_running") from None
    except scheduling.RosterChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "roster_changed") from None
    except ValueError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    result = NewRunOut(
        **_run_out(database, outcome.run).model_dump(),
        not_submitted=[_person(employee) for employee in outcome.not_submitted],
    )
    database.commit()
    return result


@router.get("/schedule-runs/{run_id}")
def read_run(run_id: int, login: ManagerLogin, database: DatabaseSession) -> RunOut:
    run = scheduling.find_run(database, login.employee, run_id)
    if run is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return _run_out(database, run)
