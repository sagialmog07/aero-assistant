"""Rules for vehicles and kilometer updates.

Every function that changes data receives the employee who is acting and checks their
permission here, on the server. Functions flush but do not commit: the caller decides.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Employee,
    KmUpdateStatus,
    PermissionRole,
    Vehicle,
    VehicleKmUpdate,
    VehicleLicense,
)

# The shape shared by approve_km and reject_km.
Decision = Callable[[Session, Employee, VehicleKmUpdate], None]


class NotAManagerError(Exception):
    """The action is allowed to managers only."""


class LowerReadingError(Exception):
    """A worker sent a reading below the current one without confirming it."""


class AlreadyDecidedError(Exception):
    """The update was already approved or rejected."""


def _require_manager(employee: Employee) -> None:
    if employee.permission_role != PermissionRole.MANAGER:
        raise NotAManagerError


def current_km(
    session: Session, vehicle_id: int, *, excluding_id: int | None = None
) -> VehicleKmUpdate | None:
    """The official reading: the most recently approved update."""
    query = (
        select(VehicleKmUpdate)
        .where(
            VehicleKmUpdate.vehicle_id == vehicle_id,
            VehicleKmUpdate.status == KmUpdateStatus.APPROVED,
        )
        .order_by(VehicleKmUpdate.decided_at.desc(), VehicleKmUpdate.id.desc())
        .limit(1)
    )
    if excluding_id is not None:
        query = query.where(VehicleKmUpdate.id != excluding_id)
    return session.scalars(query).first()


def is_lower_than_current(session: Session, update: VehicleKmUpdate) -> bool:
    """Whether a new update is below the official reading (the managers are warned).

    The update itself is left out of the comparison, because a manager's update is
    already official when this is asked.
    """
    other = current_km(session, update.vehicle_id, excluding_id=update.id)
    return other is not None and update.km < other.km


def create_vehicle(
    session: Session,
    manager: Employee,
    *,
    name: str,
    plate_number: str,
    license_required: VehicleLicense,
    km: int,
) -> Vehicle:
    _require_manager(manager)
    vehicle = Vehicle(
        name=name.strip(),
        plate_number=plate_number.strip(),
        license_required=license_required,
    )
    session.add(vehicle)
    session.flush()  # assigns vehicle.id
    submit_km(session, manager, vehicle.id, km)
    return vehicle


def submit_km(
    session: Session,
    employee: Employee,
    vehicle_id: int,
    km: int,
    *,
    confirm_lower: bool = False,
) -> VehicleKmUpdate:
    """Report a reading. A manager's applies at once; a worker's waits for approval.

    A worker sending a lower reading must pass `confirm_lower=True`, which the screen
    does after asking "are you sure?".
    """
    now = datetime.now(UTC)
    update = VehicleKmUpdate(
        vehicle_id=vehicle_id,
        km=km,
        submitted_by_id=employee.id,
        submitted_at=now,
        status=KmUpdateStatus.PENDING,
    )
    if employee.permission_role == PermissionRole.MANAGER:
        update.status = KmUpdateStatus.APPROVED
        update.decided_by_id = employee.id
        update.decided_at = now
    elif not confirm_lower and is_lower_than_current(session, update):
        raise LowerReadingError

    session.add(update)
    session.flush()
    return update


def _decide(
    session: Session, manager: Employee, update: VehicleKmUpdate, status: KmUpdateStatus
) -> None:
    _require_manager(manager)
    if update.status != KmUpdateStatus.PENDING:
        raise AlreadyDecidedError
    update.status = status
    update.decided_by_id = manager.id
    update.decided_at = datetime.now(UTC)
    session.flush()


def approve_km(session: Session, manager: Employee, update: VehicleKmUpdate) -> None:
    _decide(session, manager, update, KmUpdateStatus.APPROVED)


def reject_km(session: Session, manager: Employee, update: VehicleKmUpdate) -> None:
    _decide(session, manager, update, KmUpdateStatus.REJECTED)
