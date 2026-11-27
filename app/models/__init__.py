"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.common import Platform
from app.models.employee import DriverLicense, Employee, PermissionRole
from app.models.shift_type import ShiftType

__all__ = ["DriverLicense", "Employee", "PermissionRole", "Platform", "ShiftType"]
