"""Rosters saved under a name, to compare and apply later (D23). General managers only.

A draft is a copy of the week's coming shifts: who was on each position, and what had
already been accepted for them (a constraint confirmed, a short break, a shared lead).
It is saved from the roster as it is, or from one generated option.

Applying makes those positions as the draft has them. Positions the draft never saw (a
shift added since) are left alone. Then:

- Never allowed (the person left, lost the certification, is on an overlapping shift, or
  the position is gone): the position stays empty and is listed.
- A constraint, an absence or a short break that was already accepted when the draft was
  saved is carried over. One that appeared since needs confirming again.

`preview` shows all of that without saving, by applying inside a nested transaction that
is rolled back, and returns a fingerprint. `apply` saves only what has that fingerprint,
so nobody saves changes they did not see.

Functions flush but do not commit.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    LEAD_POSITION,
    OVERLAP_CONSTRAINTS,
    Absence,
    Assignment,
    Employee,
    EmployeeConstraint,
    RosterDraft,
    RosterSlot,
    ShiftDemand,
)
from app.scheduler.exact import solve
from app.scheduler.rules import FULL_BREAK
from app.services import audit
from app.services.messaging.roster_notices import rosters_changed
from app.services.people.permissions import require_manager
from app.services.planning import (
    priorities,
    roster_options,
    roster_warnings,
    scheduling,
    shortfalls,
)
from app.services.planning.submissions import week_entries
from app.services.planning.weeks import require_week_start
from app.services.rostering.assignments import (
    ShortBreak,
    find_conflicts,
    is_qualified,
    new_assignment,
    record_roster_change,
)

# Per week. Far more than anyone compares.
MAX_DRAFTS = 20
# How many can be looked at side by side.
MAX_COMPARED = 3


class WeekOverError(Exception):
    """The week has ended; its drafts are gone."""


class TooManyDraftsError(Exception):
    pass


class NameTakenError(Exception):
    """The week already has a draft with this name."""


class UnknownDraftError(Exception):
    pass


class DraftOutdatedError(Exception):
    """Applying would no longer do what was shown."""


class ConfirmationMissingError(Exception):
    """The preview listed problems that were not confirmed."""


@dataclass(frozen=True)
class Blocked:
    """A position that will stay empty, though the draft had someone there."""

    shift: ShiftDemand
    job_role: str
    position: int
    employee: Employee
    # "deactivated", "not_qualified", "overlap", "position_gone", "shift_cancelled",
    # "shift_started" or "shared_lead_gone".
    reason: str


@dataclass(frozen=True)
class Unavailable:
    shift: ShiftDemand
    employee: Employee
    entry: EmployeeConstraint | Absence


@dataclass(frozen=True)
class Break:
    shift: ShiftDemand
    employee: Employee
    other: ShortBreak


@dataclass(frozen=True)
class Placement:
    shift: ShiftDemand
    slot: RosterSlot
    employee: Employee
    changed: bool  # differs from the roster as it is now


@dataclass(frozen=True)
class Preview:
    draft: RosterDraft
    fingerprint: str
    # The week's coming shifts as they would be.
    placements: list[Placement]
    missing: list[tuple[ShiftDemand, RosterSlot]]
    # Who would be taken off a position: (shift, slot, person).
    removed: list[tuple[ShiftDemand, RosterSlot, Employee]]
    blocked: list[Blocked]
    unavailable: list[Unavailable]  # need confirming
    short_breaks: list[Break]  # need confirming, with the worker's agreement
    below_contract: list[shortfalls.Shortfall]
    priorities: list[priorities.PriorityStatus]
    missing_drivers: list[roster_warnings.MissingDrivers]
    preferred_days_met: int


# Saving


def save_roster(
    session: Session, manager: Employee, week_start: date, name: str, note: str | None
) -> RosterDraft:
    """Save the week's coming shifts as they are now."""
    _check_may_save(session, manager, week_start)
    shifts = scheduling.coming_shifts(session, week_start, lock=True)
    return _add(session, manager, week_start, name, note, _snapshot(session, week_start, shifts))


def save_option(
    session: Session,
    manager: Employee,
    week_start: date,
    name: str,
    note: str | None,
    *,
    seed: int,
    fingerprint: str,
) -> RosterDraft:
    """Save the roster as it would be with a generated option applied. The roster itself
    is not changed.
    """
    _check_may_save(session, manager, week_start)
    scheduling.take_scheduler_lock(session)
    prepared = scheduling.prepare(session, week_start, seed)
    result = solve(prepared.problem)
    if roster_options.fingerprint_of(prepared.problem, result) != fingerprint:
        raise roster_options.OptionOutdatedError
    trial = session.begin_nested()
    try:
        scheduling.save_assignments(session, prepared.empty, result)
        shifts = scheduling.coming_shifts(session, week_start, lock=False)
        entries = _snapshot(session, week_start, shifts)
    finally:
        trial.rollback()
    return _add(session, manager, week_start, name, note, entries)


def _check_may_save(session: Session, manager: Employee, week_start: date) -> None:
    require_manager(manager)
    require_week_start(week_start)
    if _is_over(week_start):
        raise WeekOverError
    count = session.scalar(
        select(func.count()).select_from(RosterDraft).where(RosterDraft.week_start == week_start)
    )
    if (count or 0) >= MAX_DRAFTS:
        raise TooManyDraftsError


def _is_over(week_start: date) -> bool:
    return week_start < local_time.week_start_of(local_time.today())


def _add(
    session: Session,
    manager: Employee,
    week_start: date,
    name: str,
    note: str | None,
    entries: list[dict[str, Any]],
) -> RosterDraft:
    draft = RosterDraft(
        week_start=week_start,
        name=name,
        note=note,
        created_by_id=manager.id,
        created_at=local_time.now(),
        entries=entries,
    )
    try:
        with session.begin_nested():
            session.add(draft)
    except IntegrityError as error:
        if "uq_roster_draft_week_name" in str(error.orig):
            raise NameTakenError from error
        raise
    return draft


def _snapshot(
    session: Session, week_start: date, shifts: Sequence[ShiftDemand]
) -> list[dict[str, Any]]:
    """One entry per position of these shifts, empty ones too.

    What is in the roster has been accepted, so its constraints and short breaks are
    written down as accepted.
    """
    held = scheduling.assignments_around(session, week_start, shifts)
    by_slot = {a.roster_slot_id: a for a in held}
    by_id = {a.id: a for a in held}
    people = _people(session, {a.employee_id for a in held})
    entries = []
    for shift in shifts:
        for slot in shift.slots:
            entry: dict[str, Any] = {
                "shift_id": shift.id,
                "slot_id": slot.id,
                "job_role": slot.job_role.value,
                "position": slot.position,
                "employee_id": None,
            }
            found = by_slot.get(slot.id)
            if found is not None:
                person = people[found.employee_id]
                entry["employee_id"] = person.id
                entry["accepted_conflicts"] = [
                    _conflict_key(c) for c in find_conflicts(session, person, shift)
                ]
                entry["accepted_breaks"] = [
                    _break_key(b) for b in _breaks(found.employee_id, shift, held)
                ]
                if found.shared_with_id is not None:
                    first = by_id.get(found.shared_with_id) or session.get_one(
                        Assignment, found.shared_with_id
                    )
                    assert found.approved_at is not None
                    entry["shared_with_slot_id"] = first.roster_slot_id
                    entry["approved_by_id"] = found.approved_by_id
                    entry["approved_at"] = found.approved_at.isoformat()
            entries.append(entry)
    return entries


def _conflict_key(entry: EmployeeConstraint | Absence) -> str:
    """Changes when the entry's times change, so a moved constraint is asked about again.
    Its reason is not part of it.
    """
    kind = "constraint" if isinstance(entry, EmployeeConstraint) else "absence"
    return f"{kind}:{entry.id}:{entry.start_at.timestamp():.0f}:{entry.end_at.timestamp():.0f}"


def _break_key(found: ShortBreak) -> str:
    return f"{found.other_shift_id}:{int(found.length.total_seconds())}"


def _breaks(employee_id: int, shift: ShiftDemand, roster: Sequence[Assignment]) -> list[ShortBreak]:
    """Like `assignments.find_short_breaks`, over a roster given as a list."""
    found = []
    for other in roster:
        if (
            other.employee_id != employee_id
            or other.shift_demand_id == shift.id
            or other.shared_with_id is not None
        ):
            continue
        length = max(other.start_at - shift.end_at, shift.report_at - other.end_at)
        if timedelta(0) <= length < FULL_BREAK:
            found.append(ShortBreak(other.shift_demand_id, length))
    return sorted(found, key=lambda b: b.other_shift_id)


def _people(session: Session, ids: set[int]) -> dict[int, Employee]:
    query = select(Employee).where(Employee.id.in_(ids))
    return {person.id: person for person in session.scalars(query)}


# Reading and deleting


def week_drafts(
    session: Session, manager: Employee, week_start: date
) -> list[tuple[RosterDraft, Employee]]:
    """Newest first, each with who saved it. None once the week has ended."""
    require_manager(manager)
    require_week_start(week_start)
    if _is_over(week_start):
        return []
    query = (
        select(RosterDraft, Employee)
        .join(Employee, Employee.id == RosterDraft.created_by_id)
        .where(RosterDraft.week_start == week_start)
        .order_by(RosterDraft.created_at.desc(), RosterDraft.id.desc())
        .limit(MAX_DRAFTS)
    )
    return [(draft, person) for draft, person in session.execute(query)]


def find_draft(session: Session, manager: Employee, week_start: date, draft_id: int) -> RosterDraft:
    require_manager(manager)
    require_week_start(week_start)
    draft = session.get(RosterDraft, draft_id)
    if draft is None or draft.week_start != week_start or _is_over(week_start):
        raise UnknownDraftError
    return draft


def remove(session: Session, manager: Employee, week_start: date, draft_id: int) -> None:
    session.delete(find_draft(session, manager, week_start, draft_id))
    session.flush()


def remove_ended(session: Session) -> int:
    """Drafts of weeks that have ended (the nightly cleanup)."""
    statement = delete(RosterDraft).where(
        RosterDraft.week_start < local_time.week_start_of(local_time.today())
    )
    return len(session.scalars(statement.returning(RosterDraft.id)).all())


# Applying


@dataclass(frozen=True)
class _Plan:
    shifts: list[ShiftDemand]
    people: dict[int, Employee]
    # Assignments to delete, and entries to turn into new ones (primaries first).
    removals: list[Assignment]
    additions: list[tuple[ShiftDemand, RosterSlot, dict[str, Any]]]
    kept: dict[int, Assignment]  # slot id to an assignment that stays as it is
    blocked: list[Blocked]
    unavailable: list[Unavailable]
    short_breaks: list[Break]

    def fingerprint(self) -> str:
        what = {
            "remove": sorted((a.roster_slot_id, a.employee_id) for a in self.removals),
            "add": sorted(
                (
                    slot.id,
                    e["employee_id"],
                    e.get("shared_with_slot_id") or 0,
                    shift.report_at.isoformat(),
                )
                for shift, slot, e in self.additions
            ),
            "keep": sorted((slot, a.employee_id) for slot, a in self.kept.items()),
            "blocked": sorted(
                (b.shift.id, b.job_role, b.position, b.employee.id, b.reason) for b in self.blocked
            ),
            "unavailable": sorted(
                (u.shift.id, u.employee.id, _conflict_key(u.entry)) for u in self.unavailable
            ),
            "breaks": sorted(
                (b.shift.id, b.employee.id, _break_key(b.other)) for b in self.short_breaks
            ),
        }
        return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


def _plan(session: Session, draft: RosterDraft) -> _Plan:
    """What applying the draft would do now. Locks like a scheduler run."""
    scheduling.take_scheduler_lock(session)
    shifts = scheduling.coming_shifts(session, draft.week_start, lock=True)
    scheduling.schedulable_people(session, lock=True)
    around = scheduling.assignments_around(session, draft.week_start, shifts)
    by_slot = {a.roster_slot_id: a for a in around}
    slots = {slot.id: (shift, slot) for shift in shifts for slot in shift.slots}
    wanted_ids = {e["employee_id"] for e in draft.entries if e["employee_id"] is not None}
    people = _people(session, wanted_ids | {a.employee_id for a in around})

    covered = {e["slot_id"] for e in draft.entries if e["slot_id"] in slots}
    blocked: list[Blocked] = []
    desired: list[tuple[ShiftDemand, RosterSlot, dict[str, Any]]] = []
    for entry in draft.entries:
        if entry["employee_id"] is None:
            continue
        person = people[entry["employee_id"]]
        if entry["slot_id"] not in slots:
            shift = session.get(ShiftDemand, entry["shift_id"])
            if shift is not None:
                gone = (
                    "shift_cancelled"
                    if shift.cancelled_at is not None
                    else "shift_started"
                    if shift.report_at <= local_time.now()
                    else "position_gone"
                )
                blocked.append(Blocked(shift, entry["job_role"], entry["position"], person, gone))
            continue
        shift, slot = slots[entry["slot_id"]]
        desired.append((shift, slot, entry))

    def unchanged(entry: dict[str, Any]) -> bool:
        now = by_slot.get(entry["slot_id"])
        if now is None or now.employee_id != entry["employee_id"]:
            return False
        shared_with = entry.get("shared_with_slot_id")
        if shared_with is None:
            return now.shared_with_id is None
        first = by_slot.get(shared_with)
        return first is not None and now.shared_with_id == first.id

    # Ordinary places before shared ones, and what already stands before what is new.
    desired.sort(
        key=lambda d: (
            d[2].get("shared_with_slot_id") is not None,
            not unchanged(d[2]),
            d[0].report_at,
            d[0].id,
            d[1].position,
            d[1].id,
        )
    )

    # The roster that will stand: first everything the draft does not cover.
    standing = [a for a in around if a.roster_slot_id not in covered]
    kept: dict[int, Assignment] = {}
    additions: list[tuple[ShiftDemand, RosterSlot, dict[str, Any]]] = []
    accepted: dict[int, tuple[ShiftDemand, RosterSlot, dict[str, Any]]] = {}
    for shift, slot, entry in desired:
        person = people[entry["employee_id"]]
        shared_with = entry.get("shared_with_slot_id")
        reason: str | None = None
        if person.deactivated_at is not None:
            reason = "deactivated"
        elif not is_qualified(person, slot, shift.tool_id):
            reason = "not_qualified"
        elif shared_with is not None:
            if not _may_share(slots, accepted, by_slot, covered, shift, slot, shared_with, person):
                reason = "shared_lead_gone"
        elif any(
            a.employee_id == person.id
            and a.shared_with_id is None
            and a.start_at < shift.end_at
            and a.end_at > shift.report_at
            for a in standing
        ):
            reason = "overlap"
        if reason is not None:
            blocked.append(Blocked(shift, slot.job_role.value, slot.position, person, reason))
            continue
        accepted[slot.id] = (shift, slot, entry)
        if unchanged(entry):
            kept[slot.id] = by_slot[slot.id]
            standing.append(by_slot[slot.id])
        else:
            additions.append((shift, slot, entry))
            # Not saved: only for finding overlaps and short breaks.
            stand_in = new_assignment(slot, shift, person.id)
            if shared_with is not None:
                stand_in.shared_with_id = 0
            standing.append(stand_in)

    removals = [a for a in around if a.roster_slot_id in covered and a.roster_slot_id not in kept]
    # A shared place goes with the one it points at, even on a shift the draft never saw.
    removed_ids = {a.id for a in removals}
    removals += [a for a in around if a.shared_with_id in removed_ids and a.id not in removed_ids]

    unavailable: list[Unavailable] = []
    short: dict[tuple[int, frozenset[int]], Break] = {}
    for shift, _, entry in additions:
        person = people[entry["employee_id"]]
        known = set(entry.get("accepted_conflicts", []))
        unavailable += [
            Unavailable(shift, person, conflict)
            for conflict in find_conflicts(session, person, shift)
            if _conflict_key(conflict) not in known
        ]
        if entry.get("shared_with_slot_id") is not None:
            continue
        agreed = set(entry.get("accepted_breaks", []))
        for found in _breaks(person.id, shift, [a for a in standing if a.shared_with_id is None]):
            if _break_key(found) not in agreed:
                pair = frozenset((shift.id, found.other_shift_id))
                short.setdefault((person.id, pair), Break(shift, person, found))
    return _Plan(
        shifts, people, removals, additions, kept, blocked, unavailable, list(short.values())
    )


def _may_share(
    slots: dict[int, tuple[ShiftDemand, RosterSlot]],
    accepted: dict[int, tuple[ShiftDemand, RosterSlot, dict[str, Any]]],
    by_slot: dict[int, Assignment],
    covered: set[int],
    shift: ShiftDemand,
    slot: RosterSlot,
    first_slot_id: int,
    person: Employee,
) -> bool:
    """Whether the lead of the other shift of the mission will still be this person, on a
    mission that still joins the two (`services/rostering/missions.py`).
    """
    if first_slot_id not in slots:
        return False
    first_shift, first_slot = slots[first_slot_id]
    if first_slot_id in covered:
        found = accepted.get(first_slot_id)
        holder = None if found is None else found[2]["employee_id"]
    else:
        now = by_slot.get(first_slot_id)
        holder = None if now is None else now.employee_id
    return (
        holder == person.id
        and shift.joint_mission_id is not None
        and first_shift.joint_mission_id == shift.joint_mission_id
        and (first_shift.report_at, first_shift.end_at) == (shift.report_at, shift.end_at)
        and slot.position == first_slot.position == LEAD_POSITION
        and slot.job_role == first_slot.job_role
    )


def _write(session: Session, manager: Employee, plan: _Plan, *, log: bool) -> None:
    """Remove, then add. With `log`, every change is written to the audit log."""
    # Shared places first: deleting the one they point at would take them silently.
    for assignment in sorted(plan.removals, key=lambda a: a.shared_with_id is None):
        if log:
            record_roster_change(session, audit.Action.ROSTER_REMOVED, manager, assignment)
        session.delete(assignment)
        session.flush()
    added: dict[int, Assignment] = dict(plan.kept)
    try:
        with session.begin_nested():
            for shift, slot, entry in plan.additions:
                row = new_assignment(slot, shift, entry["employee_id"])
                first_slot = entry.get("shared_with_slot_id")
                if first_slot is not None:
                    first = (
                        added.get(first_slot)
                        or session.scalars(
                            select(Assignment).where(Assignment.roster_slot_id == first_slot)
                        ).one()
                    )
                    row.shared_with_id = first.id
                    # The approval given when it was first shared.
                    row.approved_by_id = entry["approved_by_id"]
                    row.approved_at = datetime.fromisoformat(entry["approved_at"])
                session.add(row)
                session.flush()
                added[slot.id] = row
                if log:
                    action = (
                        audit.Action.ROSTER_ASSIGNED
                        if first_slot is None
                        else audit.Action.ROSTER_LEAD_SHARED
                    )
                    confirmed = any(
                        u.shift.id == shift.id and u.employee.id == row.employee_id
                        for u in plan.unavailable
                    )
                    record_roster_change(
                        session, action, manager, row, after={"confirmed_unavailable": confirmed}
                    )
    except IntegrityError as error:
        refusals = (*OVERLAP_CONSTRAINTS, "uq_assignment_roster_slot_id")
        if any(name in str(error.orig) for name in refusals):
            raise scheduling.RosterChangedError from error
        raise


def preview(
    session: Session, manager: Employee, week_start: date, draft_ids: Sequence[int]
) -> list[Preview]:
    """What applying each draft would give. Nothing is saved."""
    drafts = [find_draft(session, manager, week_start, draft_id) for draft_id in draft_ids]
    return [_preview(session, manager, draft) for draft in drafts]


def _preview(session: Session, manager: Employee, draft: RosterDraft) -> Preview:
    plan = _plan(session, draft)
    fingerprint = plan.fingerprint()
    removed = []
    slots = {slot.id: (shift, slot) for shift in plan.shifts for slot in shift.slots}
    added = {slot.id for _, slot, _ in plan.additions}
    for assignment in plan.removals:
        if assignment.roster_slot_id in slots:
            removed.append((*slots[assignment.roster_slot_id], plan.people[assignment.employee_id]))
    trial = session.begin_nested()
    try:
        _write(session, manager, plan, log=False)
        below = shortfalls.week_shortfalls(session, manager, draft.week_start)
        wishes = priorities.week_priorities(session, manager, draft.week_start)
        drivers = roster_warnings.week_warnings(session, manager, draft.week_start).missing_drivers
        after = {
            a.roster_slot_id: a.employee_id
            for a in scheduling.assignments_around(session, draft.week_start, plan.shifts)
        }
        placements, missing, preferred = [], [], 0
        wanted: dict[int, set[date]] = {}
        for slot_id, (shift, slot) in slots.items():
            if slot_id not in after:
                missing.append((shift, slot))
                continue
            person = plan.people.get(after[slot_id]) or session.get_one(Employee, after[slot_id])
            placements.append(Placement(shift, slot, person, slot_id in added))
            if person.id not in wanted:
                entries = week_entries(session, person, draft.week_start)
                wanted[person.id] = {p.day for p in entries.preferences}
            preferred += scheduling.local_day(shift.report_at) in wanted[person.id]
    finally:
        trial.rollback()

    def order(shift: ShiftDemand, slot: RosterSlot) -> tuple[datetime, int, str, int]:
        return (shift.report_at, shift.id, slot.job_role.value, slot.position)

    placements.sort(key=lambda p: order(p.shift, p.slot))
    missing.sort(key=lambda pair: order(*pair))
    removed.sort(key=lambda r: order(r[0], r[1]))
    return Preview(
        draft=draft,
        fingerprint=fingerprint,
        placements=placements,
        missing=missing,
        removed=removed,
        blocked=plan.blocked,
        unavailable=plan.unavailable,
        short_breaks=plan.short_breaks,
        below_contract=below,
        priorities=wishes,
        missing_drivers=drivers,
        preferred_days_met=preferred,
    )


def apply(
    session: Session,
    manager: Employee,
    week_start: date,
    draft_id: int,
    fingerprint: str,
    *,
    confirm_unavailable: bool = False,
    confirm_short_break: bool = False,
    worker_agreed: bool = False,
) -> tuple[int, int]:
    """Make the week as the draft has it. Returns how many were removed and added."""
    draft = find_draft(session, manager, week_start, draft_id)
    plan = _plan(session, draft)
    if plan.fingerprint() != fingerprint:
        raise DraftOutdatedError
    if (plan.unavailable and not confirm_unavailable) or (
        plan.short_breaks and not (confirm_short_break and worker_agreed)
    ):
        raise ConfirmationMissingError
    # Who is on which shift changes, collected before the rows go.
    taken_off: dict[int, set[int]] = {}
    for assignment in plan.removals:
        taken_off.setdefault(assignment.shift_demand_id, set()).add(assignment.employee_id)
    changed = set(taken_off) | {shift.id for shift, _, _ in plan.additions}
    _write(session, manager, plan, log=True)
    for shift_id in sorted(changed):
        shift = session.get_one(ShiftDemand, shift_id)
        rosters_changed(session, [shift], taken_off.get(shift_id, ()))
    for found in plan.short_breaks:
        audit.record(
            session,
            audit.Action.SHORT_BREAK_APPROVED,
            manager,
            audit.Subject.SHIFT,
            subject_id=found.shift.id,
            after={
                "employee_id": found.employee.id,
                "worker_agreed": True,
                "breaks": [
                    {
                        "other_shift_id": found.other.other_shift_id,
                        "minutes": int(found.other.length.total_seconds() // 60),
                        "level": found.other.level,
                    }
                ],
            },
        )
    audit.record(
        session,
        audit.Action.DRAFT_APPLIED,
        manager,
        audit.Subject.WEEK,
        subject_name=week_start.isoformat(),
        after={
            "draft": draft.name,
            "removed": len(plan.removals),
            "added": len(plan.additions),
            "left_empty": len(plan.blocked),
        },
    )
    return len(plan.removals), len(plan.additions)
