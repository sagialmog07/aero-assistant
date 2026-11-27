"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.availability import DayPreference, EmployeeConstraint
from app.models.common import JobRole, Platform
from app.models.employee import DriverLicense, Employee, PermissionRole
from app.models.shift import LEAD_POSITION, RosterSlot, ShiftDemand, ShiftVehicle
from app.models.shift_type import ShiftType
from app.models.submission import WeekDeadline, WeeklySubmission
from app.models.vehicle import KmUpdateStatus, Vehicle, VehicleKmUpdate, VehicleLicense

__all__ = [
    "LEAD_POSITION",
    "DayPreference",
    "DriverLicense",
    "Employee",
    "EmployeeConstraint",
    "JobRole",
    "KmUpdateStatus",
    "PermissionRole",
    "Platform",
    "RosterSlot",
    "ShiftDemand",
    "ShiftType",
    "ShiftVehicle",
    "Vehicle",
    "VehicleKmUpdate",
    "VehicleLicense",
    "WeekDeadline",
    "WeeklySubmission",
]
