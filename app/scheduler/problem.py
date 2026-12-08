"""What the scheduler is given and what it returns. Plain values only."""

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class Period:
    """A stretch of time. It includes its start and not its end, like the database's
    ranges: a shift ending at 08:00 does not overlap one starting at 08:00.
    """

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("a period must end after it starts")

    def overlaps(self, other: "Period") -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Slot:
    """One empty position to fill, such as "technician 2" on one shift."""

    id: int
    shift_id: int
    role: str  # "operator" or "technician"
    position: int  # 1 is the lead: shift manager or technical lead
    tool: int  # the id of what the shift flies
    period: Period  # from the report time to the end of the shift
    day: date  # the day it reports on, in Israel time, for preferred days
    # The license each of the shift's vehicles needs ("c1" or "regular"), and the
    # licenses of the people already on the shift. The same on all of a shift's slots.
    vehicles: tuple[str, ...] = ()
    crew_licenses: tuple[str, ...] = ()

    @property
    def is_lead(self) -> bool:
        return self.position == 1


@dataclass(frozen=True)
class Person:
    """Someone who may be scheduled, and what limits them this week."""

    id: int
    is_operator: bool = False
    is_technician: bool = False
    flies: frozenset[tuple[str, int]] = frozenset()  # (job role, tool) certified for
    is_shift_manager: bool = False
    is_technical_lead: bool = False
    license: str = "none"  # "c1", "regular" or "none"
    # Constraints and approved absences that count this week: never scheduled then.
    busy: tuple[Period, ...] = ()
    # Shifts they already hold, also outside the week: no overlap, and full rest around them.
    booked: tuple[Period, ...] = ()
    preferred_days: frozenset[date] = frozenset()
    # Shifts they asked for this week, and how many of the week's shifts they hold already.
    cap: int = 0
    already: int = 0
    # The shifts a week their contract expects. Below it, they are chosen first (D17).
    contract: int = 0
    # The days (in Israel time) of the shifts in `booked`, for "not two days in a row".
    booked_days: frozenset[date] = frozenset()
    # The only shifts they may be placed on, or None for any. A general manager is placed
    # only on shifts a weekly priority names them on (D19).
    only_shifts: frozenset[int] | None = None


# The kinds of weekly priority a coordinator can set (slice 13, D18).
PERSON_ON_SHIFT = "person_on_shift"  # "Aviv on Tuesday's shift"
PERSON_NOT_ON_DAY = "person_not_on_day"  # "try not to put Dana on Friday"
CERTIFIED_ON_SHIFT = "certified_on_shift"  # "at least 2 certified on 3B on Friday's shift"
NOT_DAYS_IN_A_ROW = "not_days_in_a_row"  # "Noa not two days in a row"
PRIORITY_KINDS = (PERSON_ON_SHIFT, PERSON_NOT_ON_DAY, CERTIFIED_ON_SHIFT, NOT_DAYS_IN_A_ROW)


@dataclass(frozen=True)
class Priority:
    """A coordinator's wish for the week. Soft: it decides who fills a position, never
    whether it is filled, and never beats covering a vehicle (D17 step 2). Each kind uses
    only some of the fields.
    """

    kind: str
    person_id: int | None = None
    shift_id: int | None = None
    day: date | None = None
    certification: int | None = None  # a tool id, in either job role
    count: int = 0
    # For `CERTIFIED_ON_SHIFT`: how many on the shift hold the certification before the run.
    already: int = 0

    def __post_init__(self) -> None:
        if self.kind not in PRIORITY_KINDS:
            raise ValueError(f"unknown priority kind {self.kind!r}")


@dataclass(frozen=True)
class Problem:
    slots: tuple[Slot, ...]
    people: tuple[Person, ...]
    # Decides every tie. Stored with the run, so the same input gives the same roster.
    seed: int
    time_limit_seconds: float = 10.0
    priorities: tuple[Priority, ...] = ()

    def __post_init__(self) -> None:
        if len({slot.id for slot in self.slots}) != len(self.slots):
            raise ValueError("slot ids must be unique")
        if len({person.id for person in self.people}) != len(self.people):
            raise ValueError("person ids must be unique")
        if self.time_limit_seconds <= 0:
            raise ValueError("the time limit must be positive")


@dataclass(frozen=True)
class Missing:
    """A slot left empty, shown as "חסר"."""

    slot_id: int
    # "no_candidate", or "time_limit" if the run stopped before reaching it.
    reason: str
    # People who fit and are free, but already hold the shifts they asked for. The manager
    # may ask one of them for an extra shift.
    options: tuple[int, ...] = ()


@dataclass(frozen=True)
class Result:
    # Slot id to person id.
    assignments: dict[int, int] = field(default_factory=dict)
    missing: tuple[Missing, ...] = ()
    # Assignments on a day the person preferred.
    preferred_days_honored: int = 0
    # The roster may not fill as much as the rules allow: say so to the manager.
    timed_out: bool = False
    # The clock, not the amount of work, ended something, so running the same input again
    # may give another roster.
    cut_by_clock: bool = False
