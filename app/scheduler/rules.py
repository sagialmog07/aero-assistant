"""The hard rules about one person and one position, shared by the scheduler and by a
manager's manual assignment (`app/services/assignments.py`), so the two cannot disagree.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Protocol

from app.scheduler.problem import Period, Person, Slot

# Less rest than this between two shifts needs the worker's agreement, so the scheduler
# never creates it. A manager may, with the worker's agreement.
FULL_BREAK = timedelta(hours=12)


class Qualifications(Protocol):
    """An employee row or a scheduler `Person`: anything with these flags."""

    @property
    def is_operator(self) -> bool: ...
    @property
    def is_technician(self) -> bool: ...
    @property
    def operator_2c(self) -> bool: ...
    @property
    def operator_3b(self) -> bool: ...
    @property
    def technician_2c(self) -> bool: ...
    @property
    def technician_3b(self) -> bool: ...
    @property
    def is_shift_manager(self) -> bool: ...
    @property
    def is_technical_lead(self) -> bool: ...


def qualifies(person: Qualifications, role: str, platform: str, *, lead: bool) -> bool:
    """Job role, platform certification and, for the lead position, the lead flag."""
    if role == "operator":
        has_role, is_lead = person.is_operator, person.is_shift_manager
        certified = {"2c": person.operator_2c, "3b": person.operator_3b}
    elif role == "technician":
        has_role, is_lead = person.is_technician, person.is_technical_lead
        certified = {"2c": person.technician_2c, "3b": person.technician_3b}
    else:
        raise ValueError(f"unknown job role {role!r}")
    return has_role and certified[platform] and (is_lead or not lead)


def certified(person: Qualifications, platform: str) -> bool:
    """Certified on the platform in either job role, for "certified people on a shift"."""
    if platform == "2c":
        return person.operator_2c or person.technician_2c
    return person.operator_3b or person.technician_3b


def can_drive(license: str, vehicle: str) -> bool:
    """A C1 license also drives a regular vehicle."""
    return license == "c1" or (license == "regular" and vehicle == "regular")


def driver_shortage(vehicles: Sequence[str], licenses: Sequence[str]) -> tuple[int, int]:
    """How many C1 drivers and regular drivers are missing, one person per vehicle.

    C1 vehicles are given to C1 holders first, because nobody else can drive them. C1
    holders left over then count for the regular vehicles.
    """
    c1_needed, regular_needed = vehicles.count("c1"), vehicles.count("regular")
    c1_have, regular_have = licenses.count("c1"), licenses.count("regular")
    spare_c1 = max(0, c1_have - c1_needed)
    return (
        max(0, c1_needed - c1_have),
        max(0, regular_needed - regular_have - spare_c1),
    )


def rested(shift: Period, other: Period) -> bool:
    """No overlap, and at least `FULL_BREAK` between the two, in either order."""
    return other.end + FULL_BREAK <= shift.start or shift.end + FULL_BREAK <= other.start


def fits(person: Person, slot: Slot) -> bool:
    """What never changes during a run: allowed on the shift, qualified for the slot, and
    not busy then.
    """
    if person.only_shifts is not None and slot.shift_id not in person.only_shifts:
        return False
    return qualifies(person, slot.role, slot.platform, lead=slot.is_lead) and not any(
        busy.overlaps(slot.period) for busy in person.busy
    )
