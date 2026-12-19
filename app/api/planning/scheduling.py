"""Running the scheduler, and the warnings about a week's roster. General managers only."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.models import Algorithm, Employee, JobRole, ScheduleRun, VehicleLicense
from app.services.planning import roster_options, roster_warnings, scheduling, shortfalls
from app.services.planning.weeks import NotAWeekStartError
from app.services.rostering.draft_errors import ShiftNotDraftError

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


def person_out(employee: Employee) -> PersonOut:
    return PersonOut(
        employee_id=employee.id, first_name=employee.first_name, last_name=employee.last_name
    )


def _missing(database: Session, entries: list[dict[str, Any]]) -> list[MissingOut]:
    ids = {option for entry in entries for option in entry["options"]}
    people = {
        person.id: person_out(person)
        for person in database.scalars(select(Employee).where(Employee.id.in_(ids)))
    }
    return [
        MissingOut(**(entry | {"options": [people[option] for option in entry["options"]]}))
        for entry in entries
    ]


def _run_out(database: Session, run: ScheduleRun) -> RunOut:
    return RunOut(
        id=run.id,
        week_start=run.week_start,
        seed=run.seed,
        algorithm=run.algorithm,
        ran_by_id=run.run_by_id,
        ran_at=run.ran_at.astimezone(local_time.LOCAL_ZONE),
        filled_count=run.filled_count,
        timed_out=run.timed_out,
        missing=_missing(database, run.missing),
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
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return _new_run(database, outcome)


@router.post("/shifts/{shift_id}/schedule", status_code=status.HTTP_201_CREATED)
def run_scheduler_on_shift(
    shift_id: int, body: RunRequest, login: ManagerLogin, database: DatabaseSession
) -> NewRunOut:
    """Fill the empty positions of one draft shift from the people who are free for it.

    Nobody is told. A shift that is already in the plan is refused (409 `shift_not_draft`):
    changes to it would reach the workers.
    """
    try:
        outcome = scheduling.run_shift(database, login.employee, shift_id, body.seed)
    except scheduling.ShiftNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found") from None
    except ShiftNotDraftError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_not_draft") from None
    except scheduling.SchedulerBusyError:
        raise ApiError(status.HTTP_409_CONFLICT, "schedule_running") from None
    except scheduling.RosterChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "roster_changed") from None
    return _new_run(database, outcome)


@router.get("/schedule-runs/{run_id}")
def read_run(run_id: int, login: ManagerLogin, database: DatabaseSession) -> RunOut:
    run = scheduling.find_run(database, login.employee, run_id)
    if run is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return _run_out(database, run)


# Warnings


class MissingDriversOut(BaseModel):
    shift_id: int
    # How many more drivers the shift's vehicles need, by license. Shown in red.
    c1: int
    regular: int


class SingleDriverOut(BaseModel):
    shift_id: int
    license: VehicleLicense
    person: PersonOut


class NoLeadOut(BaseModel):
    shift_id: int
    slot_id: int
    job_role: JobRole
    options: list[PersonOut]


class ShortRestOut(BaseModel):
    person: PersonOut
    first_shift_id: int
    second_shift_id: int
    minutes: int
    level: Literal["red", "yellow"]  # red under 6 hours, yellow under 12


class VehicleTwiceOut(BaseModel):
    vehicle_id: int
    vehicle_name: str
    shift_ids: list[int]


class NotSentOut(BaseModel):
    shift_id: int
    person: PersonOut


class WarningsOut(BaseModel):
    week_start: Day
    missing_drivers: list[MissingDriversOut]
    single_drivers: list[SingleDriverOut]
    no_leads: list[NoLeadOut]
    short_breaks: list[ShortRestOut]
    vehicles_twice: list[VehicleTwiceOut]
    not_sent: list[NotSentOut]


@router.get("/weeks/{week_start}/warnings")
def week_warnings(week_start: Day, login: ManagerLogin, database: DatabaseSession) -> WarningsOut:
    """About the roster as it is now. None of these blocks anything."""
    try:
        found = roster_warnings.week_warnings(database, login.employee, week_start)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return WarningsOut(
        week_start=week_start,
        missing_drivers=[
            MissingDriversOut(shift_id=w.shift_id, c1=w.c1, regular=w.regular)
            for w in found.missing_drivers
        ],
        single_drivers=[
            SingleDriverOut(shift_id=w.shift_id, license=w.license, person=person_out(w.employee))
            for w in found.single_drivers
        ],
        no_leads=[
            NoLeadOut(
                shift_id=w.shift_id,
                slot_id=w.slot_id,
                job_role=w.job_role,
                options=[person_out(employee) for employee in w.options],
            )
            for w in found.no_leads
        ],
        short_breaks=[
            ShortRestOut(
                person=person_out(w.employee),
                first_shift_id=w.first_shift_id,
                second_shift_id=w.rest.other_shift_id,
                minutes=int(w.rest.length.total_seconds() // 60),
                level="red" if w.rest.level == "red" else "yellow",
            )
            for w in found.short_breaks
        ],
        vehicles_twice=[
            VehicleTwiceOut(
                vehicle_id=w.vehicle.id,
                vehicle_name=w.vehicle.name,
                shift_ids=list(w.shift_ids),
            )
            for w in found.vehicles_twice
        ],
        not_sent=[
            NotSentOut(shift_id=w.shift_id, person=person_out(w.employee)) for w in found.not_sent
        ],
    )


# Options: several rosters to compare, and applying one


class PlacementOut(BaseModel):
    shift_id: int
    slot_id: int
    job_role: JobRole
    position: int
    person: PersonOut


class BelowContractOut(BaseModel):
    person: PersonOut
    held: int
    contract: int
    reason: shortfalls.Reason


class FactOut(BaseModel):
    """One sentence of an option's explanation; the screen words it."""

    kind: roster_options.FactKind
    count: int
    total: int


class OptionOut(BaseModel):
    # Send both back to apply this option.
    seed: int
    fingerprint: str
    timed_out: bool
    placements: list[PlacementOut]
    missing: list[MissingOut]
    # About the whole week as it would be with this option applied.
    below_contract: list[BelowContractOut]
    priorities_total: int
    priorities_met: int
    unmet_priority_ids: list[int]
    missing_drivers: list[MissingDriversOut]
    # About the positions this option fills.
    preferred_days_met: int
    explanation: list[FactOut]


class OptionsOut(BaseModel):
    week_start: Day
    # Up to three, all different. Empty when the week has no position to fill.
    options: list[OptionOut]
    not_submitted: list[PersonOut]


class ApplyOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int = Field(ge=0, le=scheduling.MAX_SEED)
    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")


def _option(database: Session, option: roster_options.Option) -> OptionOut:
    unmet = [status.row.id for status in option.priorities if not status.met]
    return OptionOut(
        seed=option.seed,
        fingerprint=option.fingerprint,
        timed_out=option.timed_out,
        placements=[
            PlacementOut(
                shift_id=p.shift.id,
                slot_id=p.slot.id,
                job_role=p.slot.job_role,
                position=p.slot.position,
                person=person_out(p.employee),
            )
            for p in option.placements
        ],
        missing=_missing(database, option.missing),
        below_contract=[
            BelowContractOut(
                person=person_out(s.employee), held=s.held, contract=s.contract, reason=s.reason
            )
            for s in option.below_contract
        ],
        priorities_total=len(option.priorities),
        priorities_met=len(option.priorities) - len(unmet),
        unmet_priority_ids=unmet,
        missing_drivers=[
            MissingDriversOut(shift_id=w.shift_id, c1=w.c1, regular=w.regular)
            for w in option.missing_drivers
        ],
        preferred_days_met=option.preferred_days_met,
        explanation=[FactOut(kind=f.kind, count=f.count, total=f.total) for f in option.facts],
    )


@router.post("/weeks/{week_start}/options")
def generate_options(week_start: Day, login: ManagerLogin, database: DatabaseSession) -> OptionsOut:
    """Up to three ways to fill the week's empty positions. Nothing is saved."""
    try:
        found = roster_options.generate(database, login.employee, week_start)
    except scheduling.SchedulerBusyError:
        raise ApiError(status.HTTP_409_CONFLICT, "schedule_running") from None
    except scheduling.RosterChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "roster_changed") from None
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    result = OptionsOut(
        week_start=week_start,
        options=[_option(database, option) for option in found.options],
        not_submitted=[person_out(employee) for employee in found.not_submitted],
    )
    return result  # never committed: generating saves nothing


@router.post("/weeks/{week_start}/options/apply", status_code=status.HTTP_201_CREATED)
def apply_option(
    week_start: Day, body: ApplyOption, login: ManagerLogin, database: DatabaseSession
) -> NewRunOut:
    """Save one of the generated options, recorded as a run."""
    try:
        outcome = roster_options.apply(
            database, login.employee, week_start, body.seed, body.fingerprint
        )
    except roster_options.OptionOutdatedError:
        raise ApiError(status.HTTP_409_CONFLICT, "option_outdated") from None
    except scheduling.SchedulerBusyError:
        raise ApiError(status.HTTP_409_CONFLICT, "schedule_running") from None
    except scheduling.RosterChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "roster_changed") from None
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return _new_run(database, outcome)


def _new_run(database: Session, outcome: scheduling.RunOutcome) -> NewRunOut:
    result = NewRunOut(
        **_run_out(database, outcome.run).model_dump(),
        not_submitted=[person_out(employee) for employee in outcome.not_submitted],
    )
    database.commit()
    return result


# People below their contract, and the manager's ticks


class ShortfallTickOut(BaseModel):
    approved_by: PersonOut
    approved_at: datetime


class ShortfallOut(BaseModel):
    person: PersonOut
    held: int
    contract: int
    asked: int  # the week's number: their own, else the manager's, else the contract
    reason: shortfalls.Reason
    # Send these back, with `contract`, to tick exactly what was shown.
    assignment_ids: list[int]
    approval: ShortfallTickOut | None  # empty: not ticked, so the week cannot be published


class ShortfallsOut(BaseModel):
    week_start: Day
    people: list[ShortfallOut]


class ShortfallTickRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract: int = Field(ge=1, le=100)
    assignment_ids: list[Annotated[int, Field(ge=1)]] = Field(max_length=50)


def _shortfall(found: shortfalls.Shortfall) -> ShortfallOut:
    approval = None
    if found.approval is not None:
        approval = ShortfallTickOut(
            approved_by=person_out(found.approval.by),
            approved_at=found.approval.row.approved_at.astimezone(local_time.LOCAL_ZONE),
        )
    return ShortfallOut(
        person=person_out(found.employee),
        held=found.held,
        contract=found.contract,
        asked=found.asked,
        reason=found.reason,
        assignment_ids=list(found.assignment_ids),
        approval=approval,
    )


@router.get("/weeks/{week_start}/shortfalls")
def week_shortfalls(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> ShortfallsOut:
    """Who is below their contract in the roster as it is now, why, and who was ticked."""
    try:
        found = shortfalls.week_shortfalls(database, login.employee, week_start)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return ShortfallsOut(week_start=week_start, people=[_shortfall(entry) for entry in found])


@router.put(
    "/weeks/{week_start}/shortfalls/{employee_id}/approval",
    status_code=status.HTTP_204_NO_CONTENT,
)
def approve_shortfall(
    week_start: Day,
    employee_id: int,
    body: ShortfallTickRequest,
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Tick one person: "seen and approved"."""
    try:
        shortfalls.approve(
            database,
            login.employee,
            week_start,
            employee_id,
            contract=body.contract,
            assignment_ids=body.assignment_ids,
        )
    except shortfalls.ShortfallChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    database.commit()


@router.delete(
    "/weeks/{week_start}/shortfalls/{employee_id}/approval",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_shortfall_approval(
    week_start: Day, employee_id: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    try:
        shortfalls.remove_approval(database, login.employee, week_start, employee_id)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    database.commit()
