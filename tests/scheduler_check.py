"""An independent check of a scheduler result against every hard rule.

Written apart from `app/scheduler`, on purpose: a test that used the scheduler's own
rule functions could not catch a mistake in them.
"""

from datetime import timedelta

from app.scheduler.problem import Period, Person, Problem, Result, Slot

REST = timedelta(hours=12)


def _qualified(person: Person, slot: Slot) -> bool:
    if slot.role == "operator":
        role_ok = person.is_operator
        lead_ok = person.is_shift_manager
    else:
        role_ok = person.is_technician
        lead_ok = person.is_technical_lead
    cert_ok = (slot.role, slot.tool) in person.flies
    return role_ok and cert_ok and (slot.position != 1 or lead_ok)


def _too_close(a: Period, b: Period) -> bool:
    """Overlapping, or less than 12 hours apart."""
    return a.start < b.end + REST and b.start < a.end + REST


def violations(problem: Problem, result: Result) -> list[str]:
    slots = {slot.id: slot for slot in problem.slots}
    people = {person.id: person for person in problem.people}
    found = []

    missing_ids = [entry.slot_id for entry in result.missing]
    if sorted([*result.assignments, *missing_ids]) != sorted(slots):
        found.append("every slot must be either filled or missing, once")

    new: dict[int, list[Period]] = {person_id: [] for person_id in people}
    for slot_id, person_id in result.assignments.items():
        slot, person = slots[slot_id], people[person_id]
        if not _qualified(person, slot):
            found.append(f"{person_id} is not qualified for slot {slot_id}")
        if person.only_shifts is not None and slot.shift_id not in person.only_shifts:
            found.append(f"{person_id} may not be placed on the shift of slot {slot_id}")
        during = slot.period
        if any(busy.start < during.end and during.start < busy.end for busy in person.busy):
            found.append(f"{person_id} is busy during slot {slot_id}")
        new[person_id].append(slot.period)

    for person_id, periods in new.items():
        person = people[person_id]
        if periods and person.already + len(periods) > person.cap:
            found.append(f"{person_id} got more shifts than they asked for")
        for index, period in enumerate(periods):
            # Against what they held already, and against the other new ones.
            for other in [*person.booked, *periods[index + 1 :]]:
                if _too_close(period, other):
                    found.append(f"{person_id} has overlapping or close shifts")

    for entry in result.missing:
        for person_id in entry.options:
            if not _qualified(people[person_id], slots[entry.slot_id]):
                found.append(f"option {person_id} does not fit slot {entry.slot_id}")
    return found
