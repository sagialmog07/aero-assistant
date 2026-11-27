"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.common import Platform
from app.models.employee import DriverLicense, Employee, PermissionRole
from app.models.shift_type import ShiftType
from app.models.vehicle import KmUpdateStatus, Vehicle, VehicleKmUpdate, VehicleLicense

__all__ = [
    "DriverLicense",
    "Employee",
    "KmUpdateStatus",
    "PermissionRole",
    "Platform",
    "ShiftType",
    "Vehicle",
    "VehicleKmUpdate",
    "VehicleLicense",
]
