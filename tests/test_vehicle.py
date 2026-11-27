from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.models import KmUpdateStatus, Vehicle, VehicleKmUpdate, VehicleLicense
from tests.factories import make_employee


def make_vehicle(**overrides: Any) -> Vehicle:
    fields: dict[str, Any] = {
        "name": "D-Max 334",
        "plate_number": "12-345-67",
        "license_required": VehicleLicense.C1,
    }
    return Vehicle(**(fields | overrides))


@pytest.fixture
def saved_update(session: Session) -> VehicleKmUpdate:
    """A valid pending update, with the vehicle and employee it refers to."""
    vehicle, employee = make_vehicle(), make_employee()
    session.add_all([vehicle, employee])
    session.flush()
    update = VehicleKmUpdate(
        vehicle_id=vehicle.id,
        km=1000,
        submitted_by_id=employee.id,
        submitted_at=datetime.now(UTC),
        status=KmUpdateStatus.PENDING,
    )
    session.add(update)
    session.commit()
    return update


def assert_change_rejected(session: Session, change: str, constraint: str) -> None:
    # Raw SQL skips the Python checks, so this tests the database constraint itself.
    with pytest.raises(IntegrityError, match=constraint):
        session.execute(text(change))


@pytest.mark.parametrize("field", ["name", "plate_number"])
def test_vehicle_text_fields_cannot_be_blank(session: Session, field: str) -> None:
    session.add(make_vehicle(**{field: "  "}))

    with pytest.raises(IntegrityError, match=f"{field}_not_blank"):
        session.commit()


def test_plate_number_is_unique_regardless_of_case(session: Session) -> None:
    session.add(make_vehicle(plate_number="ab-123"))
    session.commit()
    session.add(make_vehicle(name="other", plate_number="AB-123"))

    with pytest.raises(IntegrityError, match="uq_vehicle_plate_number_lower"):
        session.commit()


def test_vehicle_license_cannot_be_none(session: Session) -> None:
    session.add(make_vehicle())
    session.commit()

    assert_change_rejected(
        session, "UPDATE vehicle SET license_required = 'none'", "ck_vehicle_license_required"
    )


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("km = -1", "km_not_negative"),
        ("status = 'x'", "ck_vehicle_km_update_"),
        # Approved without saying who and when.
        ("status = 'approved'", "decision_matches_status"),
        # Pending but already carrying a decision.
        ("decided_by_id = submitted_by_id", "decision_matches_status"),
        ("vehicle_id = 999", "fk_vehicle_km_update_vehicle_id_vehicle"),
        ("submitted_by_id = 999", "fk_vehicle_km_update_submitted_by_id_employee"),
    ],
)
def test_database_rejects_a_bad_km_update(
    session: Session, saved_update: VehicleKmUpdate, change: str, constraint: str
) -> None:
    assert_change_rejected(session, f"UPDATE vehicle_km_update SET {change}", constraint)


def test_stale_vehicle_update_is_rejected(session: Session) -> None:
    session.add(make_vehicle())
    session.commit()

    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.query(Vehicle).one()
        second_copy = second.query(Vehicle).one()

        first_copy.name = "first"
        first.commit()

        second_copy.name = "second"
        with pytest.raises(StaleDataError):
            second.commit()
