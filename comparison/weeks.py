"""Made-up weeks to compare the solvers on. The same seed always gives the same week."""

import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.scheduler.problem import (
    CERTIFIED_ON_SHIFT,
    NOT_DAYS_IN_A_ROW,
    PERSON_NOT_ON_DAY,
    PERSON_ON_SHIFT,
    Period,
    Person,
    Priority,
    Problem,
    Slot,
)

SUNDAY = datetime(2027, 1, 3, tzinfo=UTC)
TOOLS = (1, 2)
ROLES = ("operator", "technician")


@dataclass(frozen=True)
class Size:
    name: str
    people: int
    shifts: int  # each with two operators and two technicians
    constraints: float  # the chance that a person is away on a given day
    priorities: int


SIZES = (
    Size("Ordinary week", people=14, shifts=8, constraints=0.15, priorities=4),
    Size("Short of people", people=12, shifts=12, constraints=0.25, priorities=4),
    Size("Large department", people=45, shifts=35, constraints=0.2, priorities=10),
)


def week(size: Size, seed: int, time_limit_seconds: float = 10.0) -> Problem:
    rng = random.Random(f"{size.name}/{seed}")
    days = [SUNDAY + timedelta(days=n) for n in range(7)]

    def person(person_id: int) -> Person:
        role = ROLES[person_id % 2]
        tools = [1, *([2] if rng.random() < 0.5 else [])]
        lead = person_id % 6 < 2 or rng.random() < 0.15  # some of each role
        contract = rng.choice((2, 3, 3, 4))
        return Person(
            id=person_id,
            is_operator=role == "operator",
            is_technician=role == "technician",
            flies=frozenset((role, tool) for tool in tools),
            is_shift_manager=role == "operator" and lead,
            is_technical_lead=role == "technician" and lead,
            license=rng.choice(("c1", "regular", "regular", "none")),
            busy=tuple(
                Period(day, day + timedelta(days=1))
                for day in days
                if rng.random() < size.constraints
            ),
            preferred_days=frozenset(day.date() for day in rng.sample(days, rng.randint(0, 2))),
            cap=contract + rng.choice((0, 0, 1)),
            contract=contract,
        )

    people = tuple(person(person_id) for person_id in range(size.people))
    slots: list[Slot] = []
    for shift_id in range(size.shifts):
        start = rng.choice(days) + timedelta(hours=rng.choice((5, 6, 7, 13, 18)))
        period = Period(start, start + timedelta(hours=rng.choice((8, 10, 12))))
        tool = rng.choice(TOOLS)
        vehicles = (rng.choice(("c1", "regular")),)
        for role in ROLES:
            for position in (1, 2):
                new = Slot(
                    len(slots), shift_id, role, position, tool, period, start.date(), vehicles
                )
                slots.append(new)

    return Problem(
        slots=tuple(slots),
        people=people,
        seed=seed,
        time_limit_seconds=time_limit_seconds,
        priorities=priorities(rng, size, days),
    )


def priorities(rng: random.Random, size: Size, days: list[datetime]) -> tuple[Priority, ...]:
    """Made-up weekly wishes of the coordinator."""

    def priority() -> Priority:
        kind = rng.choice(
            (PERSON_ON_SHIFT, PERSON_NOT_ON_DAY, CERTIFIED_ON_SHIFT, NOT_DAYS_IN_A_ROW)
        )
        if kind == CERTIFIED_ON_SHIFT:
            return Priority(kind, shift_id=rng.randrange(size.shifts), certification=2, count=2)
        person_id = rng.randrange(size.people)
        if kind == PERSON_ON_SHIFT:
            return Priority(kind, person_id=person_id, shift_id=rng.randrange(size.shifts))
        if kind == PERSON_NOT_ON_DAY:
            return Priority(kind, person_id=person_id, day=rng.choice(days).date())
        return Priority(kind, person_id=person_id)

    return tuple(priority() for _ in range(size.priorities))
