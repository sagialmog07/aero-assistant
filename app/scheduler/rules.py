"""The hard rules about one person and one position, shared by the scheduler and by a
manager's manual assignment (`app/services/rostering/assignments.py`), so the two cannot disagree.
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
    def flies(self) -> frozenset[tuple[str, int]]: ...
    @property
    def is_shift_manager(self) -> bool: ...
    @property
    def is_technical_lead(self) -> bool: ...


def qualifies(person: Qualifications, role: str, tool: int, *, lead: bool) -> bool:
    """Job role, certification for the tool in it and, for the lead position, the lead flag."""
    if role == "operator":
        has_role, is_lead = person.is_operator, person.is_shift_manager
    elif role == "technician":
        has_role, is_lead = person.is_technician, person.is_technical_lead
    else:
        raise ValueError(f"unknown job role {role!r}")
    return has_role and (role, tool) in person.flies and (is_lead or not lead)


def certified(person: Qualifications, tool: int) -> bool:
    """Certified for the tool in either job role, for "certified people on a shift"."""
    return ("operator", tool) in person.flies or ("technician", tool) in person.flies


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
    return qualifies(person, slot.role, slot.tool, lead=slot.is_lead) and not any(
        busy.overlaps(slot.period) for busy in person.busy
    )
