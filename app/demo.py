"""Made-up data for a demonstration: people, tools, vehicles, sites and two weeks of shifts.

uv run python -m app.cli demo-data

The current week is planned and published; next week is open, with constraints and wishes,
for trying the three options. Every name is invented and every address is at example.com.
Runs only on a database with no employees, so it can never mix with real staff.

Everything goes through the services, so the data obeys the same rules as the screens.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    DriverLicense,
    Employee,
    JobRole,
    PermissionRole,
    SequenceType,
    Site,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import (
    calendar,
    constraints,
    publication,
    scheduling,
    shortfalls,
    submissions,
    vehicles,
)
from app.services.people import accounts
from app.services.people.certifications import Grant
from app.services.rostering import shifts, sites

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

    this_week = local_time.week_start_of(local_time.today())
    next_week = this_week + timedelta(days=7)
    _week_of_shifts(session, boss, this_week, (two_c, three_b), cars, places)
    _week_of_shifts(session, boss, next_week, (two_c, three_b), cars, places)

    scheduling.run_week(session, boss, this_week, seed=SEED)
    for entry in shortfalls.week_shortfalls(session, boss, this_week):
        shortfalls.approve(
            session,
            boss,
            this_week,
            entry.employee.id,
            contract=entry.contract,
            assignment_ids=entry.assignment_ids,
        )
    publication.publish_week(session, boss, this_week)

    _next_week_wishes(session, boss, people, next_week)
    session.flush()
    return Created(
        usernames=[MANAGER] + [f"worker{i}" for i in range(1, len(PEOPLE) + 1)],
        published_week=this_week,
        open_week=next_week,
    )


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
) -> None:
    """A morning shift every weekday and an afternoon one on three of them."""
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
