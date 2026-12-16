"""Made-up data for a demonstration: people, tools, vehicles, sites, aircraft and four weeks.

uv run python -m app.cli demo-data

The two weeks before this one are finished, each with flights, a cancellation, a scramble,
rooms and office work, so the weekly recap has something to show. The current week is planned
and published; next week is open, with constraints and wishes, for trying the three options.
Every name is invented and every address is at example.com.
Runs only on a database with no employees, so it can never mix with real staff.

Everything goes through the services, so the data obeys the same rules as the screens.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Aircraft,
    Assignment,
    DriverLicense,
    Employee,
    JobRole,
    PermissionRole,
    SequenceType,
    ShiftDemand,
    Site,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.models.shift import LEAD_POSITION
from app.services import aircraft, calendar, sorties, vehicles
from app.services.people import accounts
from app.services.people.certifications import Grant
from app.services.planning import constraints, publication, scheduling, shortfalls, submissions
from app.services.rostering import assignments, office, shifts, sites
from app.services.rostering.shifts import CancelLabel

MANAGER = "manager"
# First name, last name, operator (else technician), lead, certified for 3B too.
PEOPLE = [
    ("אביב", "כהן", True, True, True),
    ("נועה", "לוי", True, True, False),
    ("דנה", "מזרחי", True, False, True),
    ("עומר", "פרץ", True, False, False),
    ("טל", "ביטון", True, True, True),
    ("יובל", "אדר", True, False, True),
    ("מאיה", "שחר", False, True, True),
    ("איתי", "גולן", False, True, False),
    ("רוני", "ברק", False, False, True),
    ("שירה", "נחום", False, False, False),
    ("גיא", "אלון", False, False, True),
]
SEED = 2026


class NotEmptyError(Exception):
    """The database already has people in it."""


@dataclass(frozen=True)
class Created:
    usernames: list[str]
    published_week: date
    open_week: date
    finished_weeks: tuple[date, date]


def has_people(session: Session) -> bool:
    return session.scalar(select(func.count()).select_from(Employee)) != 0


def create(session: Session, password: str) -> Created:
    """Fill an empty database. Flushes but does not commit: the caller decides."""
    if has_people(session):
        raise NotEmptyError
    boss = accounts.create_first_manager(
        session,
        first_name="רכזת",
        last_name="הדגמה",
        work_email="manager@example.com",
        username=MANAGER,
        password=password,
    )
    two_c, three_b = (
        session.scalars(select(Tool).where(Tool.name == name)).one() for name in ("2C", "3B")
    )
    people = _people(session, boss, password, two_c, three_b)
    cars = [
        vehicles.create_vehicle(
            session, boss, name=name, plate_number=plate, license_required=license, km=km
        )
        for name, plate, license, km in (
            ("דימקס 334", "12-345-67", VehicleLicense.C1, 84_000),
            ("היילקס 210", "98-765-43", VehicleLicense.REGULAR, 42_000),
            ("טרנזיט 118", "55-118-20", VehicleLicense.C1, 120_500),
        )
    ]
    places = [
        sites.create_site(session, boss, sites.Details(name, to_takeoff, flight, to_end))
        for name, to_takeoff, flight, to_end in (
            ("מגן", 180, 360, 120),
            ("חצור", 90, 300, 60),
            ("נבטים", 120, 240, 90),
        )
    ]

    planes = _aircraft(session, boss, (two_c, three_b))

    this_week = local_time.week_start_of(local_time.today())
    next_week = this_week + timedelta(days=7)
    finished = (this_week - timedelta(days=14), this_week - timedelta(days=7))
    for week in (*finished, this_week):
        _week_of_shifts(session, boss, week, (two_c, three_b), cars, places)
    _week_of_shifts(session, boss, next_week, (two_c, three_b), cars, places, scramble=False)

    for number, week in enumerate((*finished, this_week)):
        # The scheduler fills only shifts that have not started, so a finished week is planned
        # as it was: two days before it began.
        planned_on = local_time.start_of_day(week - timedelta(days=2))
        with _clock_at(min(planned_on, local_time.now())):
            scheduling.run_week(session, boss, week, seed=SEED + number)
            for entry in shortfalls.week_shortfalls(session, boss, week):
                shortfalls.approve(
                    session,
                    boss,
                    week,
                    entry.employee.id,
                    contract=entry.contract,
                    assignment_ids=entry.assignment_ids,
                )
            publication.publish_week(session, boss, week)
        _what_happened(session, boss, week, number, planes)

    _next_week_wishes(session, boss, people, next_week)
    session.flush()
    return Created(
        usernames=[MANAGER] + [f"worker{i}" for i in range(1, len(PEOPLE) + 1)],
        published_week=this_week,
        open_week=next_week,
        finished_weeks=finished,
    )


@contextmanager
def _clock_at(moment: datetime) -> Iterator[None]:
    """Make the app believe it is `moment`, to plan a week that is already over."""
    real = local_time.now
    local_time.now = lambda: moment
    try:
        yield
    finally:
        local_time.now = real


def _people(
    session: Session, boss: Employee, password: str, two_c: Tool, three_b: Tool
) -> dict[str, Employee]:
    found = {}
    for number, (first, last, operator, lead, both) in enumerate(PEOPLE, 1):
        account = accounts.sign_up(
            session,
            first_name=first,
            last_name=last,
            work_email=f"worker{number}@example.com",
            username=f"worker{number}",
            password=password,
        )
        role = JobRole.OPERATOR if operator else JobRole.TECHNICIAN
        tools = (two_c, three_b) if both else (two_c,)
        found[first] = accounts.approve(
            session,
            boss,
            account,
            accounts.EmployeeDetails(
                permission_role=PermissionRole.EMPLOYEE,
                driver_license=[DriverLicense.C1, DriverLicense.REGULAR][number % 2],
                shifts_per_week=3 + number % 2,
                is_operator=operator,
                is_technician=not operator,
                is_shift_manager=operator and lead,
                is_technical_lead=not operator and lead,
                certifications=frozenset(Grant(tool.id, role) for tool in tools),
            ),
        )
    return found


def _at(day: date, hour: float) -> datetime:
    midnight = datetime(day.year, day.month, day.day, tzinfo=local_time.LOCAL_ZONE)
    return midnight + timedelta(hours=hour)


def _week_of_shifts(
    session: Session,
    boss: Employee,
    week: date,
    tools: tuple[Tool, Tool],
    cars: list[Vehicle],
    places: list[Site],
    *,
    scramble: bool = True,
) -> None:
    """A morning shift every weekday and an afternoon one on three of them, and a scramble."""
    two_c, three_b = tools
    for day in range(5):
        for hour, tool, place in (
            (6, two_c, places[day % 3]),
            (13, three_b, places[(day + 1) % 3]),
        ):
            if hour == 13 and day % 2 == 1:
                continue
            report = _at(week + timedelta(days=day), hour)
            times = sites.default_times(place, report)
            car = cars[(day + hour) % len(cars)]
            shifts.create_shift(
                session,
                boss,
                site=place,
                location=place.name,
                report_at=report,
                takeoff_at=times.takeoff_at,
                landing_at=times.landing_at,
                end_at=times.end_at,
                tool=tool,
                operators=2,
                technicians=2,
                vehicles=[car],
                vehicle_notes={car.id: "לחבר קרון הפעלה"} if day == 0 else None,
                project_number=str(270 + day),
                notes="חתימה על ציוד לפני היציאה" if hour == 6 and day == 2 else None,
                sequence_type=SequenceType.GROUND if day == 4 else SequenceType.AIR,
            )
    if scramble:
        # Came up suddenly on Tuesday afternoon, after the plan was made.
        report = _at(week + timedelta(days=2), 16)
        place = places[1]
        times = sites.default_times(place, report)
        shifts.create_shift(
            session,
            boss,
            site=place,
            location=place.name,
            report_at=report,
            takeoff_at=times.takeoff_at,
            landing_at=times.landing_at,
            end_at=times.end_at,
            tool=two_c,
            operators=1,
            technicians=1,
            project_number="299",
            is_scramble=True,
        )


# A cancellation for each of the three kinds, one in each of the weeks: day, hour, kind, why.
CANCELLATIONS = [
    (3, 6, CancelLabel.WITHIN_12, "מזג אוויר"),
    (2, 13, CancelLabel.WITHIN_24, "תקלה בציוד"),
    (4, 13, CancelLabel.CANCELLED, "החלטת הלקוח"),
]


def _aircraft(
    session: Session, boss: Employee, tools: tuple[Tool, Tool]
) -> dict[int, list[Aircraft]]:
    """Two aircraft of each type, so that two flights of one type do not collide."""
    found: dict[int, list[Aircraft]] = {}
    for tool, tails in zip(tools, (("4X-DMA", "4X-DMB"), ("4X-EGA", "4X-EGB")), strict=True):
        found[tool.id] = [
            aircraft.create_aircraft(session, boss, aircraft.Details(tool.id, tail))
            for tail in tails
        ]
    return found


def _what_happened(
    session: Session, boss: Employee, week: date, number: int, planes: dict[int, list[Aircraft]]
) -> None:
    """A cancellation, rooms, flights and office work, as the weekly recap will show them.

    Flights are written only for shifts that have already landed, as in real life.
    """
    start, end = _at(week, 0), _at(week + timedelta(days=7), 0)
    week_shifts = list(
        session.scalars(
            select(ShiftDemand)
            .where(ShiftDemand.report_at >= start, ShiftDemand.report_at < end)
            .order_by(ShiftDemand.report_at, ShiftDemand.id)
        )
    )
    day, hour, kind, note = CANCELLATIONS[number]
    target = _at(week + timedelta(days=day), hour)
    cancelled = next(s for s in week_shifts if s.report_at == target and not s.is_scramble)
    shifts.cancel_shift(session, boss, cancelled, kind, note)

    people_on = {
        shift.id: list(
            session.scalars(select(Assignment).where(Assignment.shift_demand_id == shift.id))
        )
        for shift in week_shifts
    }
    # Rooms: two people on the second morning shift, one on the last.
    mornings = [s for s in week_shifts if s.report_at.astimezone(local_time.LOCAL_ZONE).hour == 6]
    for shift, count in ((mornings[1], 2), (mornings[-1], 1)):
        for entry in people_on[shift.id][:count]:
            assignments.set_lodging(session, boss, entry, True)

    now = local_time.now()
    for position, shift in enumerate(week_shifts):
        # One shift in five has no flight written, so the recap meets a shift without any.
        if shift.cancelled_at is not None or shift.landing_at > now or position % 5 == 4:
            continue
        _flights(session, shift, people_on[shift.id], planes[shift.tool_id], position)

    _office_work(session, boss, week)


def _flights(
    session: Session,
    shift: ShiftDemand,
    crew: list[Assignment],
    planes: list[Aircraft],
    position: int,
) -> None:
    """One flight over the shift's flying time, or two shorter ones on every third shift."""
    pilots = [a.employee_id for a in crew if a.job_role == JobRole.OPERATOR]
    mechanics = [a.employee_id for a in crew if a.job_role == JobRole.TECHNICIAN]
    leads = [
        a.employee_id
        for a in crew
        if a.job_role == JobRole.OPERATOR and a.position == LEAD_POSITION
    ]
    if not pilots:
        return
    airborne = shift.landing_at - shift.takeoff_at
    if position % 3 == 0:
        legs = [
            (timedelta(0), timedelta(minutes=120)),
            (timedelta(minutes=150), timedelta(minutes=120)),
        ]
    else:
        legs = [(timedelta(0), airborne)]
    for leg, (offset, length) in enumerate(legs):
        for plane in planes[position % len(planes) :] + planes[: position % len(planes)]:
            details = sorties.Details(
                shift_id=shift.id,
                aircraft_id=plane.id,
                manager_id=leads[0] if leads else None,
                operator_id=pilots[leg % len(pilots)],
                technician_id=mechanics[0] if mechanics else None,
                takeoff_by_id=pilots[leg % len(pilots)],
                landing_by_id=pilots[(leg + 1) % len(pilots)],
                payload_type="EO" if position % 2 == 0 else "IR",
                payload_serial=f"P-{shift.id:04d}",
                takeoff_at=shift.takeoff_at + offset,
                landing_at=shift.takeoff_at + offset + length,
                gcs_serial=f"G-{100 + position}",
                antenna_type="MR" if position % 2 == 0 else "LR",
                antenna_serial=f"A-{200 + position}",
            )
            try:
                with session.begin_nested():
                    sorties.create_sortie(
                        session, session.get_one(Employee, details.operator_id), details
                    )
            except IntegrityError:
                continue  # this aircraft is flying then: try the other one
            break


def _office_work(session: Session, boss: Employee, week: date) -> None:
    """Office posts on three days, staffed by people the overlap rule allows; one is half empty."""
    everyone = list(
        session.scalars(
            select(Employee)
            .where(Employee.permission_role == PermissionRole.EMPLOYEE)
            .order_by(Employee.id)
        )
    )
    for day, role, headcount, project, staffed in (
        (0, JobRole.TECHNICIAN, 2, "270", 2),
        (2, JobRole.OPERATOR, 1, "272", 1),
        (3, JobRole.TECHNICIAN, 2, "273", 1),
    ):
        start_at, end_at = office.default_hours(_at(week + timedelta(days=day), 0))
        duty = office.create_duty(
            session, boss, office.Details(role, headcount, project, start_at, end_at)
        )
        placed = 0
        for person in everyone:
            if placed == staffed:
                break
            try:
                with session.begin_nested():
                    office.assign(session, boss, duty, person)
            except (
                office.WrongRoleError,
                office.AlreadyOnDutyError,
                office.DutyFullError,
                assignments.ConfirmationNeededError,
                assignments.OverlapError,
            ):
                continue  # not this person: on a shift that day, or the wrong role
            placed += 1


def _next_week_wishes(
    session: Session, boss: Employee, people: dict[str, Employee], week: date
) -> None:
    """Constraints, an absence, preferred days, events and who sent the week."""
    submissions.set_deadline(session, boss, week, _at(week - timedelta(days=3), 12))
    for name, first_day, days, start, end, reason in (
        ("אביב", 1, 2, 0, 24, "לימודים"),
        ("נועה", 3, 1, 0, 24, "אירוע משפחתי"),
        ("טל", 0, 1, 12, 24, "תור לרופא"),
        ("מאיה", 4, 1, 0, 24, "טיול"),
    ):
        begins = week + timedelta(days=first_day)
        constraints.add_constraint(
            session,
            boss,
            employee_id=people[name].id,
            start_at=_at(begins, start),
            end_at=_at(begins + timedelta(days=days - 1), end),
            reason=reason,
        )
    calendar.add_absence(
        session,
        boss,
        employee_id=people["איתי"].id,
        start_at=_at(week + timedelta(days=1), 0),
        end_at=_at(week + timedelta(days=3), 0),
        reason="חופשה",
    )
    for name, day in (("דנה", 0), ("דנה", 1), ("יובל", 3), ("רוני", 2)):
        constraints.add_preference(
            session, boss, employee_id=people[name].id, day=week + timedelta(days=day)
        )
    for title, day, start, end in (
        ("תרגיל בטיחות", 1, 9, 11),
        ("ישיבת צוות שבועית", 3, 13, 14),
    ):
        moment = week + timedelta(days=day)
        calendar.add_event(
            session, boss, title=title, start_at=_at(moment, start), end_at=_at(moment, end)
        )
    for name, person in people.items():
        if name != "יובל":  # one person has not sent the week yet
            submissions.submit_week(session, person, person.id, week)
