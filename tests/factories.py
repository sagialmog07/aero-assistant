"""Builders for valid test objects, shared between test files."""

from typing import Any

from app.models import DriverLicense, Employee, PermissionRole


def make_employee(**overrides: Any) -> Employee:
    """A valid operator. Each test changes only the fields it is about."""
    fields: dict[str, Any] = {
        "first_name": "Dana",
        "last_name": "Levi",
        "work_email": "dana@example.com",
        "permission_role": PermissionRole.EMPLOYEE,
        "driver_license": DriverLicense.REGULAR,
        "shifts_per_week": 4,
        "is_operator": True,
    }
    return Employee(**(fields | overrides))
