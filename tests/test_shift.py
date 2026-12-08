from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.models import (
    Employee,
    JobRole,
    PermissionRole,
    RosterSlot,
    ShiftDemand,
    ShiftType,
    ShiftVehicle,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services.people.permissions import NotAManagerError
from app.services.rostering import shifts
from tests.factories import TOOL_2C, TOOL_3B, make_employee

# A night shift: it starts on one day and ends on the next.
REPORT = datetime(2027, 1, 3, 22, 0, tzinfo=ZoneInfo("Asia/Jerusalem"))


def details(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "location": "base",
        "report_at": REPORT,
        "takeoff_at": REPORT + timedelta(hours=1),
        "landing_at": REPORT + timedelta(hours=6),
        "end_at": REPORT + timedelta(hours=7),
    }
    return fields | overrides


def one_off(session: Session, **overrides: Any) -> dict[str, Any]:
    crew: dict[str, Any] = {
        "tool": session.get_one(Tool, TOOL_3B),
        "operators": 2,
        "technicians": 1,
    }
    return details(**(crew | overrides))


def crew(shift: ShiftDemand) -> list[tuple[JobRole, int]]:
    return [(slot.job_role, slot.position) for slot in shift.slots]


@pytest.fixture
def manager(session: Session) -> Employee:
    employee = make_employee(permission_role=PermissionRole.MANAGER)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def netz(session: Session) -> ShiftType:
    shift_type = ShiftType(
        name="netz",
        tool=session.get_one(Tool, TOOL_2C),
        operators_required=3,
        technicians_required=2,
    )
    session.add(shift_type)
    session.commit()
    return shift_type


@pytest.fixture
def vehicle(session: Session) -> Vehicle:
    vehicle = Vehicle(name="D-Max 334", plate_number="1", license_required=VehicleLicense.C1)
    session.add(vehicle)
    session.commit()
    return vehicle


@pytest.fixture
def shift(session: Session, manager: Employee) -> ShiftDemand:
    shift = shifts.create_shift(session, manager, **one_off(session))
    session.commit()
    return shift


def test_shift_type_fills_in_the_requirements(
    session: Session, manager: Employee, netz: ShiftType
) -> None:
    shift = shifts.create_shift(session, manager, shift_type=netz, **details())
    session.commit()
    session.expire_all()

    assert (shift.shift_type_id, shift.tool_id) == (netz.id, TOOL_2C)
    assert crew(shift) == [
        (JobRole.OPERATOR, 1),
        (JobRole.OPERATOR, 2),
        (JobRole.OPERATOR, 3),
        (JobRole.TECHNICIAN, 1),
        (JobRole.TECHNICIAN, 2),
    ]


def test_one_shift_can_differ_from_its_type(
    session: Session, manager: Employee, netz: ShiftType
) -> None:
    shift = shifts.create_shift(session, manager, shift_type=netz, technicians=3, **details())

    assert len(shift.slots) == 6
    assert netz.technicians_required == 2


def test_editing_a_type_leaves_existing_shifts_alone(
    session: Session, manager: Employee, netz: ShiftType
) -> None:
    shift = shifts.create_shift(session, manager, shift_type=netz, **details())

    netz.operators_required = 5
    netz.tool_id = TOOL_3B
    session.commit()
    session.expire_all()

    assert shift.tool_id == TOOL_2C
    assert len(shift.slots) == 5


def test_one_off_shift_crossing_midnight(session: Session, shift: ShiftDemand) -> None:
    session.expire_all()

    assert shift.shift_type_id is None
    assert shift.end_at - shift.report_at == timedelta(hours=7)
    assert len(shift.slots) == 3


def test_shift_gets_a_regular_and_a_c1_vehicle_by_default(shift: ShiftDemand) -> None:
    assert [(v.vehicle_id, v.license_required) for v in shift.vehicles] == [
        (None, VehicleLicense.REGULAR),
        (None, VehicleLicense.C1),
    ]


def test_a_saved_vehicle_brings_its_license(
    session: Session, manager: Employee, vehicle: Vehicle
) -> None:
    shift = shifts.create_shift(session, manager, vehicles=[vehicle], **one_off(session))

    assert [(v.vehicle_id, v.license_required) for v in shift.vehicles] == [
        (vehicle.id, VehicleLicense.C1)
    ]


def test_a_vehicle_can_be_chosen_later(
    session: Session, manager: Employee, shift: ShiftDemand, vehicle: Vehicle
) -> None:
    regular = shift.vehicles[0]

    shifts.choose_vehicle(session, manager, regular, vehicle)

    assert (regular.vehicle_id, regular.license_required) == (vehicle.id, VehicleLicense.C1)


def test_same_vehicle_cannot_appear_twice_in_a_shift(
    session: Session, manager: Employee, vehicle: Vehicle
) -> None:
    with pytest.raises(IntegrityError, match="uq_shift_vehicle_shift_demand_id_vehicle_id"):
        shifts.create_shift(session, manager, vehicles=[vehicle, vehicle], **one_off(session))


def test_same_vehicle_on_overlapping_shifts_is_not_blocked(
    session: Session, manager: Employee, vehicle: Vehicle
) -> None:
    # The manager gets a warning about this (a later slice), so it must be storable.
    for _ in range(2):
        shifts.create_shift(session, manager, vehicles=[vehicle], **one_off(session))
    session.commit()


def test_only_a_manager_creates_a_shift(session: Session) -> None:
    worker = make_employee()
    session.add(worker)
    session.commit()

    with pytest.raises(NotAManagerError):
        shifts.create_shift(session, worker, **one_off(session))

    assert session.query(ShiftDemand).count() == 0


def test_only_a_manager_chooses_a_vehicle(
    session: Session, shift: ShiftDemand, vehicle: Vehicle
) -> None:
    worker = make_employee(work_email="worker@example.com")

    with pytest.raises(NotAManagerError):
        shifts.choose_vehicle(session, worker, shift.vehicles[0], vehicle)

    assert shift.vehicles[0].vehicle_id is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"tool": None},
        {"operators": None},
        {"operators": 0},
        {"technicians": 0},
        {"report_at": REPORT.replace(tzinfo=None)},
    ],
)
def test_rejects_an_incomplete_shift(
    session: Session, manager: Employee, overrides: dict[str, Any]
) -> None:
    with pytest.raises(shifts.InvalidShiftError):
        shifts.create_shift(session, manager, **one_off(session, **overrides))


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("shift_demand SET location = ' '", "location_not_blank"),
        ("shift_demand SET takeoff_at = report_at - interval '1 minute'", "times_in_order"),
        ("shift_demand SET landing_at = takeoff_at - interval '1 minute'", "times_in_order"),
        ("shift_demand SET end_at = landing_at - interval '1 minute'", "times_in_order"),
        (
            "shift_demand SET takeoff_at = report_at, landing_at = report_at, end_at = report_at",
            "times_in_order",
        ),
        ("shift_demand SET tool_id = 999", "fk_shift_demand_tool_id_tool"),
        ("shift_vehicle SET license_required = 'none'", "ck_shift_vehicle_license_required"),
        ("roster_slot SET job_role = 'x'", "ck_roster_slot_job_role"),
        ("roster_slot SET position = 0", "position_at_least_one"),
        ("roster_slot SET position = 1", "uq_roster_slot_shift_demand_id_job_role_position"),
    ],
)
def test_database_rejects_bad_data(
    session: Session, shift: ShiftDemand, change: str, constraint: str
) -> None:
    # Raw SQL skips the Python checks, so this tests the database constraint itself.
    with pytest.raises(IntegrityError, match=constraint):
        session.execute(text(f"UPDATE {change}"))


def test_deleting_a_shift_deletes_its_vehicles_and_slots(
    session: Session, shift: ShiftDemand
) -> None:
    # Raw SQL proves the database cascades, without help from SQLAlchemy.
    session.execute(text("DELETE FROM shift_demand"))

    assert session.query(ShiftVehicle).count() == 0
    assert session.query(RosterSlot).count() == 0


def test_deleting_a_shift_type_keeps_its_shifts(
    session: Session, manager: Employee, netz: ShiftType
) -> None:
    shift = shifts.create_shift(session, manager, shift_type=netz, **details())
    session.commit()

    session.delete(netz)
    session.commit()
    session.expire_all()

    assert shift.shift_type_id is None
    assert len(shift.slots) == 5


def test_stale_shift_update_is_rejected(session: Session, shift: ShiftDemand) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(ShiftDemand, shift.id)
        second_copy = second.get_one(ShiftDemand, shift.id)

        first_copy.location = "first"
        first.commit()

        second_copy.location = "second"
        with pytest.raises(StaleDataError):
            second.commit()
