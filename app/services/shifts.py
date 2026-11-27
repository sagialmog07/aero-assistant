"""Creating shifts and choosing their vehicles. Managers only.

Functions flush but do not commit: the caller decides.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import (
    LEAD_POSITION,
    Employee,
    JobRole,
    Platform,
    RosterSlot,
    ShiftDemand,
    ShiftType,
    ShiftVehicle,
    Vehicle,
    VehicleLicense,
)
from app.services.permissions import require_manager

DEFAULT_VEHICLES = (VehicleLicense.REGULAR, VehicleLicense.C1)


class InvalidShiftError(Exception):
    """The requested shift is missing information or breaks a rule."""


def _shift_vehicle(choice: Vehicle | VehicleLicense) -> ShiftVehicle:
    """Build a row from a saved vehicle, or from only the license that will be needed."""
    if isinstance(choice, Vehicle):
        return ShiftVehicle(vehicle_id=choice.id, license_required=choice.license_required)
    return ShiftVehicle(license_required=choice)


def create_shift(
    session: Session,
    manager: Employee,
    *,
    location: str,
    report_at: datetime,
    takeoff_at: datetime,
    landing_at: datetime,
    end_at: datetime,
    shift_type: ShiftType | None = None,
    platform: Platform | None = None,
    operators: int | None = None,
    technicians: int | None = None,
    vehicles: Sequence[Vehicle | VehicleLicense] | None = None,
) -> ShiftDemand:
    """Create a shift by hand, or from a shift type.

    With a type, `platform`, `operators` and `technicians` override its values for this
    shift only. Without one, all three are required. Both counts include the lead.
    Without `vehicles`, the shift gets one regular and one C1 vehicle.
    """
    require_manager(manager)

    if shift_type is not None:
        platform = shift_type.platform if platform is None else platform
        operators = shift_type.operators_required if operators is None else operators
        technicians = shift_type.technicians_required if technicians is None else technicians
    if platform is None or operators is None or technicians is None:
        raise InvalidShiftError("platform, operators and technicians are required")
    # The database cannot easily require that a lead slot exists, so it is checked here.
    if operators < 1 or technicians < 1:
        raise InvalidShiftError("a shift needs a shift manager and a technical lead")
    # Without a time zone the database would have to guess which moment was meant.
    if any(time.utcoffset() is None for time in (report_at, takeoff_at, landing_at, end_at)):
        raise InvalidShiftError("times must include a time zone")

    crew = ((JobRole.OPERATOR, operators), (JobRole.TECHNICIAN, technicians))
    shift = ShiftDemand(
        shift_type_id=None if shift_type is None else shift_type.id,
        platform=platform,
        location=location.strip(),
        report_at=report_at,
        takeoff_at=takeoff_at,
        landing_at=landing_at,
        end_at=end_at,
        slots=[
            RosterSlot(job_role=role, position=position)
            for role, count in crew
            for position in range(LEAD_POSITION, LEAD_POSITION + count)
        ],
        vehicles=[
            _shift_vehicle(choice)
            for choice in (DEFAULT_VEHICLES if vehicles is None else vehicles)
        ],
    )
    session.add(shift)
    session.flush()
    return shift


def choose_vehicle(
    session: Session, manager: Employee, shift_vehicle: ShiftVehicle, vehicle: Vehicle
) -> None:
    """Pick the saved vehicle for a shift. Its license replaces the requirement."""
    require_manager(manager)
    shift_vehicle.vehicle_id = vehicle.id
    shift_vehicle.license_required = vehicle.license_required
    session.flush()
