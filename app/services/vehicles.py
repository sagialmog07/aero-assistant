"""Rules for vehicles and kilometer updates.

Every function that changes data receives the employee who is acting and checks their
permission here, on the server. Functions flush but do not commit: the caller decides.
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    ApprovalStatus,
    Employee,
    PermissionRole,
    Vehicle,
    VehicleKmUpdate,
    VehicleLicense,
)
from app.services import audit
from app.services.approvals import decide
from app.services.permissions import require_manager

# The shape shared by approve_km and reject_km.
Decision = Callable[[Session, Employee, VehicleKmUpdate], None]


class LowerReadingError(Exception):
    """A worker sent a reading below the current one without confirming it."""


def current_km(
    session: Session, vehicle_id: int, *, excluding_id: int | None = None
) -> VehicleKmUpdate | None:
    """The official reading: the most recently approved update."""
    query = (
        select(VehicleKmUpdate)
        .where(
            VehicleKmUpdate.vehicle_id == vehicle_id,
            VehicleKmUpdate.status == ApprovalStatus.APPROVED,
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
    require_manager(manager)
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
    now = local_time.now()
    update = VehicleKmUpdate(
        vehicle_id=vehicle_id,
        km=km,
        submitted_by_id=employee.id,
        submitted_at=now,
        status=ApprovalStatus.PENDING,
    )
    if employee.permission_role == PermissionRole.MANAGER:
        update.status = ApprovalStatus.APPROVED
        update.decided_by_id = employee.id
        update.decided_at = now
    elif not confirm_lower and is_lower_than_current(session, update):
        raise LowerReadingError

    session.add(update)
    session.flush()
    if update.status == ApprovalStatus.APPROVED:
        _record_decision(session, employee, update)
    return update


def approve_km(session: Session, manager: Employee, update: VehicleKmUpdate) -> None:
    decide(manager, update, ApprovalStatus.APPROVED)
    session.flush()
    _record_decision(session, manager, update, before=ApprovalStatus.PENDING)


def reject_km(session: Session, manager: Employee, update: VehicleKmUpdate) -> None:
    decide(manager, update, ApprovalStatus.REJECTED)
    session.flush()
    _record_decision(session, manager, update, before=ApprovalStatus.PENDING)


def _record_decision(
    session: Session,
    manager: Employee,
    update: VehicleKmUpdate,
    *,
    before: ApprovalStatus | None = None,
) -> None:
    approved = update.status == ApprovalStatus.APPROVED
    audit.record(
        session,
        audit.Action.KM_APPROVED if approved else audit.Action.KM_REJECTED,
        manager,
        audit.Subject.KM_UPDATE,
        subject_id=update.id,
        before=None if before is None else {"status": before},
        after={"status": update.status, "vehicle_id": update.vehicle_id, "km": update.km},
    )
