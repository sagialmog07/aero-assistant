"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.employee import DriverLicense, Employee, PermissionRole

__all__ = ["DriverLicense", "Employee", "PermissionRole"]
