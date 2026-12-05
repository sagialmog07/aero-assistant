"""Builders for valid test objects, shared between test files."""

from typing import Any

from app.models import DriverLicense, Employee, PermissionRole

# The vehicle that `NEW_SHIFT` goes out with; the `shift_car` fixture creates it. A fixed id,
# high enough that the database never hands it out by itself during a test.
SHIFT_CAR_ID = 9001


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
