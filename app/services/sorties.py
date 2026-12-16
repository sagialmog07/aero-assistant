"""Sortie records (תיעודי גיחה): one flight of one aircraft in one shift (D36).

Any signed-in worker may write, change, delete and read the records of any shift; the
weekly recap adds them up. Functions flush but do not commit: the caller decides.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.models import Aircraft, Assignment, Employee, ShiftDemand, Sortie
from app.models.common import JobRole
from app.models.shift import LEAD_POSITION
from app.models.sortie import MAX_SORTIE_HOURS
from app.services import aircraft as aircraft_rules


class SortieError(Exception):
    """Base of the refusals below. The API gives each a stable code for the screen."""


class UnknownShiftError(SortieError):
    """No such shift."""


class CancelledShiftError(SortieError):
    """A cancelled shift did not fly."""


class UnknownAircraftError(SortieError):
    """No such aircraft."""


class NobodyWritingError(SortieError):
    """A record needs a pilot (operator) or a technician."""


class WrongPersonError(SortieError):
    """Someone who does not hold the role they were given: shift manager, operator, technician."""


class BadTimesError(SortieError):
    """Landing is not after takeoff, or the flight is longer than a day."""


@dataclass(frozen=True)
class Details:
    shift_id: int
    aircraft_id: int
    manager_id: int | None
    operator_id: int | None
    technician_id: int | None
    takeoff_by_id: int | None
    landing_by_id: int | None
    payload_type: str
    payload_serial: str
    takeoff_at: datetime
    landing_at: datetime
    gcs_serial: str
    antenna_type: str
    antenna_serial: str


@dataclass(frozen=True)
class Defaults:
    """What the form starts with. The writer may change every field."""

    shift_id: int | None
    manager_id: int | None
    operator_id: int | None
    technician_id: int | None


@dataclass(frozen=True)
class Listing:
    rows: list[tuple[Sortie, Aircraft]]
    total: int
    # Whole minutes in the air over all matching records, not only this page.
    total_minutes: int


def list_sorties(
    session: Session,
    *,
    shift_id: int | None = None,
    aircraft_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Listing:
    """Newest takeoff first."""
    conditions = []
    if shift_id is not None:
        conditions.append(Sortie.shift_demand_id == shift_id)
    if aircraft_id is not None:
        conditions.append(Sortie.aircraft_id == aircraft_id)
    seconds = func.coalesce(
        func.sum(func.extract("epoch", Sortie.landing_at - Sortie.takeoff_at)), 0
    )
    total, total_seconds = session.execute(
        select(func.count(Sortie.id), seconds).where(*conditions)
    ).one()
    rows = session.execute(
        select(Sortie, Aircraft)
        .join(Aircraft, Sortie.aircraft_id == Aircraft.id)
        .where(*conditions)
        .order_by(Sortie.takeoff_at.desc(), Sortie.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return Listing(
        rows=[(sortie, aircraft) for sortie, aircraft in rows],
        total=total,
        total_minutes=int(total_seconds // 60),
    )


FLIGHTS_PER_PAGE = 4


@dataclass(frozen=True)
class LogbookPage:
    """One page of an aircraft's logbook: four flights, oldest first, like a paper book."""

    page: int
    pages: int
    rows: list[tuple[Sortie, ShiftDemand]]
    page_minutes: int
    # Time in the air from the first flight to the end of this page.
    accumulated_minutes: int


def _minutes(rows: list[tuple[Sortie, ShiftDemand]]) -> int:
    return sum(int((s.landing_at - s.takeoff_at).total_seconds() // 60) for s, _ in rows)


def logbook_page(session: Session, aircraft_id: int, page: int | None) -> LogbookPage:
    """The page asked for, or the newest. A page past the end is the newest."""
    flown = Sortie.aircraft_id == aircraft_id
    count = session.scalar(select(func.count(Sortie.id)).where(flown)) or 0
    pages = max(1, -(-count // FLIGHTS_PER_PAGE))
    page = pages if page is None else min(page, pages)
    ordered = (
        select(Sortie, ShiftDemand)
        .join(ShiftDemand, Sortie.shift_demand_id == ShiftDemand.id)
        .where(flown)
        .order_by(Sortie.takeoff_at, Sortie.id)
    )
    rows = [
        (sortie, shift)
        for sortie, shift in session.execute(
            ordered.limit(FLIGHTS_PER_PAGE).offset((page - 1) * FLIGHTS_PER_PAGE)
        )
    ]
    # Whole minutes per flight, as the page shows them, so the sums agree with the page.
    first = (
        select(
            func.floor(func.extract("epoch", Sortie.landing_at - Sortie.takeoff_at) / 60).label(
                "minutes"
            )
        )
        .where(flown)
        .order_by(Sortie.takeoff_at, Sortie.id)
        .limit((page - 1) * FLIGHTS_PER_PAGE)
        .subquery()
    )
    before = int(session.scalar(select(func.coalesce(func.sum(first.c.minutes), 0))) or 0)
    page_minutes = _minutes(rows)
    return LogbookPage(page, pages, rows, page_minutes, before + page_minutes)


def defaults(
    session: Session, person: Employee, now: datetime, shift_id: int | None = None
) -> Defaults:
    """The shift (unless one is given), its shift manager, and the person in their own role.

    The shift is the one the person is on right now; otherwise one in progress; otherwise
    the one they finished most recently.
    """
    if shift_id is None:
        shift_id = _current_shift_id(session, person, now)
    if shift_id is None:
        return Defaults(None, None, *_own_role(session, person, None))
    manager = session.scalar(
        select(Assignment.employee_id).where(
            Assignment.shift_demand_id == shift_id,
            Assignment.job_role == JobRole.OPERATOR,
            Assignment.position == LEAD_POSITION,
        )
    )
    return Defaults(shift_id, manager, *_own_role(session, person, shift_id))


def _current_shift_id(session: Session, person: Employee, now: datetime) -> int | None:
    on_now = select(Assignment.shift_demand_id).where(
        Assignment.employee_id == person.id,
        Assignment.start_at <= now,
        Assignment.end_at > now,
    )
    found = session.scalar(on_now.order_by(Assignment.start_at.desc()).limit(1))
    if found is not None:
        return found
    in_progress = select(ShiftDemand.id).where(
        ShiftDemand.cancelled_at.is_(None),
        ShiftDemand.report_at <= now,
        ShiftDemand.end_at > now,
    )
    found = session.scalar(in_progress.order_by(ShiftDemand.report_at.desc()).limit(1))
    if found is not None:
        return found
    return session.scalar(
        select(Assignment.shift_demand_id)
        .where(Assignment.employee_id == person.id, Assignment.end_at <= now)
        .order_by(Assignment.end_at.desc())
        .limit(1)
    )


def _own_role(
    session: Session, person: Employee, shift_id: int | None
) -> tuple[int | None, int | None]:
    """(operator, technician): the person goes in the field of their job, the other is empty."""
    if person.is_operator and person.is_technician:
        # Both: the role they hold in that shift, else operator.
        role = None
        if shift_id is not None:
            role = session.scalar(
                select(Assignment.job_role).where(
                    Assignment.shift_demand_id == shift_id, Assignment.employee_id == person.id
                )
            )
        return (None, person.id) if role == JobRole.TECHNICIAN else (person.id, None)
    if person.is_operator:
        return person.id, None
    if person.is_technician:
        return None, person.id
    return None, None


def create_sortie(session: Session, writer: Employee, details: Details) -> Sortie:
    _check(session, details, aircraft_changed=True, kept=frozenset())
    sortie = Sortie(created_by_id=writer.id, **_fields(details))
    session.add(sortie)
    session.flush()
    return sortie


def update_sortie(session: Session, sortie: Sortie, details: Details, *, version: int) -> None:
    session.refresh(sortie, with_for_update={"key_share": True})
    if sortie.version != version:
        raise StaleDataError("the record was changed since it was read")
    # A person who has since left may stay on a record; a new choice is checked.
    on_record = (
        sortie.manager_id,
        sortie.operator_id,
        sortie.technician_id,
        sortie.takeoff_by_id,
        sortie.landing_by_id,
    )
    kept = frozenset(person for person in on_record if person is not None)
    _check(session, details, aircraft_changed=details.aircraft_id != sortie.aircraft_id, kept=kept)
    for name, value in _fields(details).items():
        setattr(sortie, name, value)
    session.flush()


def delete_sortie(session: Session, sortie: Sortie) -> None:
    session.delete(sortie)
    session.flush()


def _fields(details: Details) -> dict[str, object]:
    return {
        "shift_demand_id": details.shift_id,
        "aircraft_id": details.aircraft_id,
        "manager_id": details.manager_id,
        "operator_id": details.operator_id,
        "technician_id": details.technician_id,
        "takeoff_by_id": details.takeoff_by_id,
        "landing_by_id": details.landing_by_id,
        "payload_type": details.payload_type.strip(),
        "payload_serial": details.payload_serial.strip(),
        "takeoff_at": details.takeoff_at,
        "landing_at": details.landing_at,
        "gcs_serial": details.gcs_serial.strip(),
        "antenna_type": details.antenna_type,
        "antenna_serial": details.antenna_serial.strip(),
    }


def _check(
    session: Session, details: Details, *, aircraft_changed: bool, kept: frozenset[int]
) -> None:
    shift = session.get(ShiftDemand, details.shift_id)
    if shift is None:
        raise UnknownShiftError
    if shift.cancelled_at is not None:
        raise CancelledShiftError
    aircraft = session.get(Aircraft, details.aircraft_id)
    if aircraft is None:
        raise UnknownAircraftError
    if aircraft_changed:
        # Raises aircraft.RetiredAircraftError for one that left service.
        aircraft_rules.require_in_use(session, aircraft)
    if details.operator_id is None and details.technician_id is None:
        raise NobodyWritingError
    if not (
        timedelta(0) < details.landing_at - details.takeoff_at <= timedelta(hours=MAX_SORTIE_HOURS)
    ):
        raise BadTimesError
    _require_role(session, details.manager_id, "is_shift_manager", kept)
    _require_role(session, details.operator_id, "is_operator", kept)
    _require_role(session, details.technician_id, "is_technician", kept)
    _require_role(session, details.takeoff_by_id, "is_operator", kept)
    _require_role(session, details.landing_by_id, "is_operator", kept)


def _require_role(session: Session, person_id: int | None, flag: str, kept: frozenset[int]) -> None:
    if person_id is None or person_id in kept:
        return
    person = session.get(Employee, person_id)
    if person is None or person.deactivated_at is not None or not getattr(person, flag):
        raise WrongPersonError
