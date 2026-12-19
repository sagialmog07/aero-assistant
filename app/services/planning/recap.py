"""The weekly recap (סיכום שבועי): what happened in a week, for managers. A read only.

What the numbers mean (D40):

- A shift **went out** if it was not cancelled and somebody was on it. A cancelled shift is
  listed on its own, whether or not it is hidden from the plan.
- A shift belongs to the week of its report time (local).
- **Flight hours** come from the sortie records (the flights), by the week of the takeoff,
  and are counted per platform of the aircraft.
- The top lists count hours on shifts that went out, or flights, takeoffs and landings.
  Ties are broken by name, so the lists do not change from one request to the next.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Aircraft,
    Assignment,
    Employee,
    JobRole,
    ShiftDemand,
    Sortie,
    Tool,
)
from app.services.people.permissions import require_manager
from app.services.rostering import office

TOP = 3
NO_PROJECT = ""  # the key of shifts without a project number


class Slice(BaseModel):
    """One part of a donut chart. `key` is a tool name, or a project number ("" for none)."""

    key: str
    color: str | None
    value: int  # minutes for flight hours, a count for shifts


class CancelledShift(BaseModel):
    shift_id: int
    day: date
    tool_name: str
    kind: str | None
    note: str | None


class ScrambleShift(BaseModel):
    shift_id: int
    day: date
    tool_name: str
    project_number: str | None


class LodgingEntry(BaseModel):
    employee_name: str
    day: date
    site: str


class Ranked(BaseModel):
    name: str
    value: int  # minutes for hours, a count for takeoffs and landings


class OfficeEntry(BaseModel):
    day: date
    job_role: JobRole
    headcount: int
    project_number: str | None
    start_at: datetime
    end_at: datetime
    people: list[str]


class Recap(BaseModel):
    week_start: date
    flight_minutes_by_platform: list[Slice]
    shifts_by_project: list[Slice]
    shifts_by_platform: list[Slice]
    shifts_out: int
    cancelled: list[CancelledShift]
    scrambles: list[ScrambleShift]
    lodging: list[LodgingEntry]
    top_shift_managers: list[Ranked]
    top_operators: list[Ranked]
    top_technicians: list[Ranked]
    top_flight_hours: list[Ranked]
    top_takeoffs: list[Ranked]
    top_landings: list[Ranked]
    office: list[OfficeEntry]


def _name(person: Employee) -> str:
    return f"{person.first_name} {person.last_name}"


def _day(moment: datetime) -> date:
    return moment.astimezone(local_time.LOCAL_ZONE).date()


def _slices(minutes: dict[str, int], colors: dict[str, str | None]) -> list[Slice]:
    """Largest first, then by key, so the chart keeps its order."""
    ordered = sorted(minutes.items(), key=lambda item: (-item[1], item[0]))
    return [Slice(key=key, color=colors.get(key), value=value) for key, value in ordered]


def _top(totals: dict[int, int], people: dict[int, Employee]) -> list[Ranked]:
    ranked = sorted(
        ((value, _name(people[person_id]), person_id) for person_id, value in totals.items()),
        key=lambda row: (-row[0], row[1], row[2]),
    )
    return [Ranked(name=name, value=value) for value, name, _ in ranked[:TOP]]


def week_recap(session: Session, manager: Employee, week_start: date) -> Recap:
    require_manager(manager)
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))

    shifts = list(
        session.scalars(
            select(ShiftDemand)
            .where(
                ShiftDemand.report_at >= begins,
                ShiftDemand.report_at < ends,
                ShiftDemand.draft_at.is_(None),
            )
            .order_by(ShiftDemand.report_at, ShiftDemand.id)
        )
    )
    shift_ids = [shift.id for shift in shifts]
    held = list(
        session.scalars(select(Assignment).where(Assignment.shift_demand_id.in_(shift_ids)))
        if shift_ids
        else []
    )
    crew: dict[int, list[Assignment]] = defaultdict(list)
    for assignment in held:
        crew[assignment.shift_demand_id].append(assignment)

    sorties = list(
        session.scalars(
            select(Sortie)
            .where(Sortie.takeoff_at >= begins, Sortie.takeoff_at < ends)
            .order_by(Sortie.takeoff_at, Sortie.id)
        )
    )
    duties = office.duties_of_week(session, manager, week_start)

    wanted = {a.employee_id for a in held}
    for sortie in sorties:
        wanted |= {
            person
            for person in (
                sortie.operator_id,
                sortie.takeoff_by_id,
                sortie.landing_by_id,
            )
            if person is not None
        }
    for _, placed in duties:
        wanted |= {entry.employee_id for entry in placed}
    people = {
        person.id: person
        for person in session.scalars(select(Employee).where(Employee.id.in_(wanted)))
    }

    out = [s for s in shifts if s.cancelled_at is None and crew[s.id]]
    colors: dict[str, str | None] = {s.tool.name: s.tool.color for s in shifts}

    by_platform: Counter[str] = Counter(s.tool.name for s in out)
    by_project: Counter[str] = Counter(s.project_number or NO_PROJECT for s in out)

    aircraft_tools = {row.id: row.tool_id for row in session.scalars(select(Aircraft))}
    tools = {tool.id: tool for tool in session.scalars(select(Tool))}
    flight_minutes: Counter[str] = Counter()
    per_operator: Counter[int] = Counter()
    takeoffs: Counter[int] = Counter()
    landings: Counter[int] = Counter()
    for sortie in sorties:
        minutes = int((sortie.landing_at - sortie.takeoff_at).total_seconds() // 60)
        tool = tools[aircraft_tools[sortie.aircraft_id]]
        flight_minutes[tool.name] += minutes
        colors.setdefault(tool.name, tool.color)
        if sortie.operator_id is not None:
            per_operator[sortie.operator_id] += minutes
        if sortie.takeoff_by_id is not None:
            takeoffs[sortie.takeoff_by_id] += 1
        if sortie.landing_by_id is not None:
            landings[sortie.landing_by_id] += 1

    on_shifts = {role: Counter[int]() for role in ("manager", "operator", "technician")}
    for shift in out:
        for a in crew[shift.id]:
            minutes = int((a.end_at - a.start_at).total_seconds() // 60)
            if a.job_role == JobRole.TECHNICIAN:
                on_shifts["technician"][a.employee_id] += minutes
            elif a.position == 1:
                on_shifts["manager"][a.employee_id] += minutes
            else:
                on_shifts["operator"][a.employee_id] += minutes

    lodging = [
        LodgingEntry(
            employee_name=_name(people[a.employee_id]),
            day=_day(shift.report_at),
            site=shift.location,
        )
        for shift in out
        for a in sorted(crew[shift.id], key=lambda x: x.id)
        if a.lodging
    ]

    return Recap(
        week_start=week_start,
        flight_minutes_by_platform=_slices(dict(flight_minutes), colors),
        shifts_by_project=_slices(dict(by_project), {}),
        shifts_by_platform=_slices(dict(by_platform), colors),
        shifts_out=len(out),
        cancelled=[
            CancelledShift(
                shift_id=s.id,
                day=_day(s.report_at),
                tool_name=s.tool.name,
                kind=s.cancel_kind,
                note=s.cancel_note,
            )
            for s in shifts
            if s.cancelled_at is not None
        ],
        scrambles=[
            ScrambleShift(
                shift_id=s.id,
                day=_day(s.report_at),
                tool_name=s.tool.name,
                project_number=s.project_number,
            )
            for s in out
            if s.is_scramble
        ],
        lodging=lodging,
        top_shift_managers=_top(on_shifts["manager"], people),
        top_operators=_top(on_shifts["operator"], people),
        top_technicians=_top(on_shifts["technician"], people),
        top_flight_hours=_top(per_operator, people),
        top_takeoffs=_top(takeoffs, people),
        top_landings=_top(landings, people),
        office=[
            OfficeEntry(
                day=_day(duty.start_at),
                job_role=duty.job_role,
                headcount=duty.headcount,
                project_number=duty.project_number,
                start_at=duty.start_at,
                end_at=duty.end_at,
                people=[_name(people[entry.employee_id]) for entry in placed],
            )
            for duty, placed in duties
        ],
    )
