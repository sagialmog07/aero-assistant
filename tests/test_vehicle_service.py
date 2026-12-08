import pytest
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.models import ApprovalStatus, Employee, PermissionRole, Vehicle, VehicleKmUpdate
from app.models import VehicleLicense as License
from app.services import vehicles
from app.services.people.approvals import AlreadyDecidedError
from app.services.people.permissions import NotAManagerError
from tests.factories import make_employee


@pytest.fixture
def manager(session: Session) -> Employee:
    employee = make_employee(
        work_email="manager@example.com", permission_role=PermissionRole.MANAGER
    )
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def worker(session: Session) -> Employee:
    employee = make_employee(work_email="worker@example.com")
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def vehicle(session: Session, manager: Employee) -> Vehicle:
    vehicle = vehicles.create_vehicle(
        session,
        manager,
        name="D-Max 334",
        plate_number=" 12-345-67 ",
        license_required=License.C1,
        km=1000,
    )
    session.commit()
    return vehicle


def official(session: Session, vehicle: Vehicle) -> tuple[int, int]:
    """The current reading as (km, who reported it)."""
    current = vehicles.current_km(session, vehicle.id)
    assert current is not None
    return current.km, current.submitted_by_id


def test_new_vehicle_starts_with_the_managers_reading(
    session: Session, manager: Employee, vehicle: Vehicle
) -> None:
    assert vehicle.plate_number == "12-345-67"
    assert official(session, vehicle) == (1000, manager.id)


def test_worker_cannot_add_a_vehicle(session: Session, worker: Employee) -> None:
    with pytest.raises(NotAManagerError):
        vehicles.create_vehicle(
            session,
            worker,
            name="x",
            plate_number="1",
            license_required=License.REGULAR,
            km=0,
        )

    assert session.query(Vehicle).count() == 0


def test_worker_update_waits_for_approval(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1200)

    assert update.status == ApprovalStatus.PENDING
    assert official(session, vehicle) == (1000, manager.id)


def test_approval_makes_the_reading_official(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1200)

    vehicles.approve_km(session, manager, update)
    session.commit()

    assert official(session, vehicle) == (1200, worker.id)
    assert update.decided_by_id == manager.id


def test_rejection_keeps_the_previous_reading(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1200)

    vehicles.reject_km(session, manager, update)

    assert official(session, vehicle) == (1000, manager.id)


@pytest.mark.parametrize("decide", [vehicles.approve_km, vehicles.reject_km])
def test_worker_cannot_decide_an_update(
    session: Session, worker: Employee, vehicle: Vehicle, decide: vehicles.Decision
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1200)

    with pytest.raises(NotAManagerError):
        decide(session, worker, update)

    assert update.status == ApprovalStatus.PENDING


def test_a_decided_update_cannot_be_decided_again(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1200)
    vehicles.reject_km(session, manager, update)

    with pytest.raises(AlreadyDecidedError):
        vehicles.approve_km(session, manager, update)


def test_two_managers_cannot_decide_the_same_update_at_once(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update_id = vehicles.submit_km(session, worker, vehicle.id, 1200).id
    session.commit()

    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(VehicleKmUpdate, update_id)
        second_copy = second.get_one(VehicleKmUpdate, update_id)

        vehicles.approve_km(first, manager, first_copy)
        first.commit()

        with pytest.raises(StaleDataError):
            vehicles.reject_km(second, manager, second_copy)


def test_manager_update_applies_at_once(
    session: Session, manager: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, manager, vehicle.id, 900)

    # A lower reading is allowed for a manager, who is not asked to confirm.
    assert update.status == ApprovalStatus.APPROVED
    assert official(session, vehicle) == (900, manager.id)
    assert vehicles.is_lower_than_current(session, update)


def test_worker_must_confirm_a_lower_reading(
    session: Session, worker: Employee, vehicle: Vehicle
) -> None:
    with pytest.raises(vehicles.LowerReadingError):
        vehicles.submit_km(session, worker, vehicle.id, 900)

    assert session.query(VehicleKmUpdate).count() == 1  # only the starting reading


def test_confirmed_lower_reading_is_pending_and_flagged(
    session: Session, manager: Employee, worker: Employee, vehicle: Vehicle
) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 900, confirm_lower=True)

    assert update.status == ApprovalStatus.PENDING
    assert vehicles.is_lower_than_current(session, update)
    assert official(session, vehicle) == (1000, manager.id)


def test_same_reading_is_not_lower(session: Session, worker: Employee, vehicle: Vehicle) -> None:
    update = vehicles.submit_km(session, worker, vehicle.id, 1000)

    assert not vehicles.is_lower_than_current(session, update)
