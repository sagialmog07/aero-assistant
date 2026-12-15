"""Builders for valid test objects, shared between test files."""

from typing import Any

from app.models import Certification, DriverLicense, Employee, JobRole, PermissionRole

# The vehicle that `NEW_SHIFT` goes out with; the `shift_car` fixture creates it. A fixed id,
# high enough that the database never hands it out by itself during a test.
SHIFT_CAR_ID = 9001

# 2C and 3B, in the order the migration that creates the tools inserts them.
TOOL_2C, TOOL_3B = 1, 2
# What a manager sends when cancelling a shift (D34).
CANCEL_BODY: dict[str, Any] = {"kind": "cancelled", "note": "סיבה"}

# Short names for the certifications of the two built-in tools.
FLAGS = {
    "operator_2c": (TOOL_2C, JobRole.OPERATOR),
    "operator_3b": (TOOL_3B, JobRole.OPERATOR),
    "technician_2c": (TOOL_2C, JobRole.TECHNICIAN),
    "technician_3b": (TOOL_3B, JobRole.TECHNICIAN),
}


def certifications(*names: str) -> list[dict[str, Any]]:
    """As a request sends them, such as `certifications("operator_2c")`."""
    return [{"tool_id": FLAGS[name][0], "job_role": FLAGS[name][1].value} for name in names]


def make_employee(**overrides: Any) -> Employee:
    """A valid operator. Each test changes only the fields it is about.

    `operator_2c=True` and the like certify the person for a built-in tool.
    """
    chosen = [FLAGS[name] for name in FLAGS if overrides.pop(name, False)]
    fields: dict[str, Any] = {
        "first_name": "Dana",
        "last_name": "Levi",
        "work_email": "dana@example.com",
        "permission_role": PermissionRole.EMPLOYEE,
        "driver_license": DriverLicense.REGULAR,
        "shifts_per_week": 4,
        "is_operator": True,
        "certifications": [Certification(tool_id=tool, job_role=role) for tool, role in chosen],
    }
    return Employee(**(fields | overrides))


def changed_profile(body: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """A profile as a request sends it, with `changes`; `operator_2c=False` and the like
    remove or add that certification.
    """
    held = [
        {"tool_id": c["tool_id"], "job_role": c["job_role"]} for c in body.get("certifications", [])
    ]
    for name, (tool_id, role) in FLAGS.items():
        if name in changes:
            entry = {"tool_id": tool_id, "job_role": role.value}
            held = [c for c in held if c != entry] + ([entry] if changes[name] else [])
    rest = {name: value for name, value in changes.items() if name not in FLAGS}
    return body | {"certifications": held} | rest


def holds(body: dict[str, Any], name: str) -> bool:
    """Whether a profile in an answer has this certification, such as "operator_2c"."""
    tool_id, role = FLAGS[name]
    return any(c["tool_id"] == tool_id and c["job_role"] == role for c in body["certifications"])


def flies(*names: str) -> frozenset[tuple[str, int]]:
    """For the scheduler's `Person`, such as `flies("operator_2c")`."""
    return frozenset((FLAGS[name][1].value, FLAGS[name][0]) for name in names)
