"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.assignment import NO_OVERLAP_CONSTRAINT, Assignment
from app.models.availability import DayPreference, EmployeeConstraint
from app.models.calendar import Absence, CalendarEvent
from app.models.common import ApprovalStatus, JobRole, Platform
from app.models.employee import DriverLicense, Employee, PermissionRole
from app.models.shift import LEAD_POSITION, RosterSlot, ShiftDemand, ShiftVehicle
from app.models.shift_type import ShiftType
from app.models.submission import WeekDeadline, WeeklySubmission
from app.models.vehicle import Vehicle, VehicleKmUpdate, VehicleLicense

__all__ = [
    "LEAD_POSITION",
    "NO_OVERLAP_CONSTRAINT",
    "Absence",
    "ApprovalStatus",
    "Assignment",
    "CalendarEvent",
    "DayPreference",
    "DriverLicense",
    "Employee",
    "EmployeeConstraint",
    "JobRole",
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
