"""Rules for vehicles and kilometer updates.

Every function that changes data receives the employee who is acting and checks their
permission here, on the server. Functions flush but do not commit: the caller decides.
"""

from collections.abc import Callable, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import (
    ApprovalStatus,
    Employee,
    PermissionRole,
    ShiftDemand,
    ShiftVehicle,
    Vehicle,
    VehicleKmUpdate,
    VehicleLicense,
)
from app.services import audit
from app.services.messaging.notifications import manager_ids, notify
from app.services.people.approvals import decide
from app.services.people.permissions import require_manager

# The shape shared by approve_km and reject_km.
Decision = Callable[[Session, Employee, VehicleKmUpdate], None]


class LowerReadingError(Exception):
    """A worker sent a reading below the current one without confirming it."""


class RetiredVehicleError(Exception):
    """A retired vehicle takes no readings and goes on no new shift."""


def current_km(
    session: Session, vehicle_id: int, *, excluding_id: int | None = None
) -> VehicleKmUpdate | None:
    """The official reading: the approved one that was reported last.

    The order of approval does not matter, so approving an old reading late never
    replaces a newer one.
    """
    query = (
        select(VehicleKmUpdate)
        .where(
            VehicleKmUpdate.vehicle_id == vehicle_id,
            VehicleKmUpdate.status == ApprovalStatus.APPROVED,
        )
        .order_by(VehicleKmUpdate.submitted_at.desc(), VehicleKmUpdate.id.desc())
        .limit(1)
    )
    if excluding_id is not None:
        query = query.where(VehicleKmUpdate.id != excluding_id)
    return session.scalars(query).first()


def current_readings(
    session: Session, vehicle_ids: Sequence[int]
) -> dict[int, tuple[VehicleKmUpdate, Employee]]:
    """The official reading of each of these vehicles and who reported it, in one query."""
    query = (
        select(VehicleKmUpdate, Employee)
        .join(Employee, VehicleKmUpdate.submitted_by_id == Employee.id)
        .where(
            VehicleKmUpdate.vehicle_id.in_(vehicle_ids),
            VehicleKmUpdate.status == ApprovalStatus.APPROVED,
        )
        # One row per vehicle: the first in this order.
        .ext(distinct_on(VehicleKmUpdate.vehicle_id))
        .order_by(
            VehicleKmUpdate.vehicle_id,
            VehicleKmUpdate.submitted_at.desc(),
            VehicleKmUpdate.id.desc(),
        )
    )
    return {update.vehicle_id: (update, who) for update, who in session.execute(query)}


def fleet(
    session: Session, *, retired: bool, limit: int, after_id: int | None = None
) -> list[Vehicle]:
    """The vehicles in use, or the retired ones, oldest first."""
    is_retired = Vehicle.retired_at.is_not(None) if retired else Vehicle.retired_at.is_(None)
    query = select(Vehicle).where(is_retired).order_by(Vehicle.id).limit(limit)
    if after_id is not None:
        query = query.where(Vehicle.id > after_id)
    return list(session.scalars(query))


def pending_updates(
    session: Session, manager: Employee, *, limit: int, after_id: int | None = None
) -> list[tuple[VehicleKmUpdate, Vehicle, Employee]]:
    """The readings waiting for a decision, oldest first."""
    require_manager(manager)
    query = (
        select(VehicleKmUpdate, Vehicle, Employee)
        .join(Vehicle, VehicleKmUpdate.vehicle_id == Vehicle.id)
        .join(Employee, VehicleKmUpdate.submitted_by_id == Employee.id)
        .where(VehicleKmUpdate.status == ApprovalStatus.PENDING)
        .order_by(VehicleKmUpdate.id)
        .limit(limit)
    )
    if after_id is not None:
        query = query.where(VehicleKmUpdate.id > after_id)
    return [(update, vehicle, who) for update, vehicle, who in session.execute(query)]


def lock_for_use(session: Session, chosen: Iterable[Vehicle]) -> None:
    """Read these vehicles again under a shared lock, before putting them on a shift.

    A retirement or a license change happening at this moment either finishes first and is
    seen here, or waits and then covers the new shift too. Take these locks before any
    shift lock: `retire` locks in that order, and two orders could deadlock.
    """
    for vehicle in sorted(chosen, key=lambda row: row.id):
        session.refresh(vehicle, with_for_update={"read": True})


def update_vehicle(
    session: Session,
    manager: Employee,
    vehicle: Vehicle,
    *,
    name: str,
    plate_number: str,
    license_required: VehicleLicense,
    version: int,
) -> None:
    """Change a vehicle's details. Coming shifts follow a new license; past ones keep it."""
    require_manager(manager)
    _lock(session, vehicle, version)
    license_changed = vehicle.license_required != license_required
    vehicle.name = name.strip()
    vehicle.plate_number = plate_number.strip()
    vehicle.license_required = license_required
    session.flush()
    if license_changed:
        for shift, row in _coming_uses(session, vehicle):
            row.license_required = license_required
            flag_modified(shift, "location")  # raises the shift's version
        session.flush()


def retire(
    session: Session, manager: Employee, vehicle: Vehicle, *, version: int
) -> list[ShiftDemand]:
    """For a vehicle that left. Returns the coming shifts it was taken off.

    Those shifts still need a vehicle with the same license, chosen later.
    """
    require_manager(manager)
    _lock(session, vehicle, version)
    if vehicle.retired_at is not None:
        return []
    vehicle.retired_at = local_time.now()
    vehicle.retired_by_id = manager.id
    session.flush()
    uses = _coming_uses(session, vehicle)
    for shift, row in uses:
        row.vehicle_id = None
        flag_modified(shift, "location")
    session.flush()
    shifts = [shift for shift, _ in uses]
    _record_vehicle(
        session,
        audit.Action.VEHICLE_RETIRED,
        manager,
        vehicle,
        before={"retired": False},
        after={"retired": True, "removed_from_shift_ids": [shift.id for shift in shifts]},
    )
    return shifts


def restore(session: Session, manager: Employee, vehicle: Vehicle, *, version: int) -> None:
    """For a vehicle that came back. It is not put back on any shift."""
    require_manager(manager)
    _lock(session, vehicle, version)
    if vehicle.retired_at is None:
        return
    vehicle.retired_at = None
    vehicle.retired_by_id = None
    session.flush()
    _record_vehicle(
        session,
        audit.Action.VEHICLE_RESTORED,
        manager,
        vehicle,
        before={"retired": True},
        after={"retired": False},
    )


def _lock(session: Session, vehicle: Vehicle, version: int) -> None:
    session.refresh(vehicle, with_for_update={"key_share": True})
    if vehicle.version != version:
        raise StaleDataError("the vehicle was changed since it was read")


def _coming_uses(session: Session, vehicle: Vehicle) -> list[tuple[ShiftDemand, ShiftVehicle]]:
    """The vehicle's places on shifts that have not started and are not cancelled.

    The shifts are locked, in id order like every other change to two shifts.
    """
    query = (
        select(ShiftDemand, ShiftVehicle)
        .join(ShiftVehicle, ShiftVehicle.shift_demand_id == ShiftDemand.id)
        .where(
            ShiftVehicle.vehicle_id == vehicle.id,
            ShiftDemand.report_at > local_time.now(),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return [(shift, row) for shift, row in session.execute(query)]


def _record_vehicle(
    session: Session,
    action: audit.Action,
    manager: Employee,
    vehicle: Vehicle,
    *,
    before: dict[str, object],
    after: dict[str, object],
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.VEHICLE,
        subject_id=vehicle.id,
        subject_name=vehicle.name,
        before=before,
        after=after,
    )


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
    vehicle = session.get_one(Vehicle, vehicle_id)
    lock_for_use(session, [vehicle])
    if vehicle.retired_at is not None:
        raise RetiredVehicleError
    now = local_time.now()
    update = VehicleKmUpdate(
        vehicle_id=vehicle_id,
        km=km,
        submitted_by_id=employee.id,
        submitted_at=now,
        status=ApprovalStatus.PENDING,
    )
    lower = is_lower_than_current(session, update)
    if employee.permission_role == PermissionRole.MANAGER:
        update.status = ApprovalStatus.APPROVED
        update.decided_by_id = employee.id
        update.decided_at = now
    elif lower and not confirm_lower:
        raise LowerReadingError

    session.add(update)
    session.flush()
    if update.status == ApprovalStatus.APPROVED:
        _record_decision(session, employee, update)
    if lower:
        others = [i for i in manager_ids(session) if i != employee.id]
        who = f"{employee.first_name} {employee.last_name}"
        notify(session, others, "km_lower", {"vehicle": vehicle.name, "km": km, "name": who})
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
