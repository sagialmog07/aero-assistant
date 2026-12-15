"""Putting people into roster slots by hand. General managers only.

- Blocked: wrong job role, missing certification for the tool, or not flagged for a lead
  position. Also a person already on an overlapping shift (the database rejects it).
- Warned, and allowed after confirmation: a constraint or approved absence.
- Warned, and allowed only if the manager confirms and records that the worker agreed:
  a break shorter than 12 hours before or after another shift (red under 6, yellow from
  6 to under 12).

A shared lead on a two-tool mission is in `app/services/rostering/missions.py`.

Functions flush but do not commit.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.local_time import weeks_touched
from app.models import (
    LEAD_POSITION,
    OVERLAP_CONSTRAINTS,
    Absence,
    Assignment,
    Employee,
    EmployeeConstraint,
    RosterSlot,
    ShiftDemand,
)
from app.scheduler.rules import FULL_BREAK, Qualifications, qualifies
from app.services import audit
from app.services.messaging.roster_notices import roster_changed
from app.services.people.permissions import require_manager
from app.services.planning.submissions import week_entries
from app.services.rostering.swap_close import expire_for_slots

# Rest shorter than `FULL_BREAK` before or after a shift needs approval; under this, it is red.
RED_BREAK = timedelta(hours=6)


class NotQualifiedError(Exception):
    """The person may not fill this position."""


class CancelledShiftError(Exception):
    """The shift was cancelled, so nobody can be put on it."""


class DeactivatedError(Exception):
    """The person left the department and cannot be assigned."""


class OverlapError(Exception):
    """The person is already on a shift at that time."""


@dataclass(frozen=True)
class ShortBreak:
    other_shift_id: int
    length: timedelta  # between the end of one shift and the report time of the next

    @property
    def level(self) -> str:
        return "red" if self.length < RED_BREAK else "yellow"


class ConfirmationNeededError(Exception):
    """Allowed, but not without confirmation. Carries every warning at once."""

    def __init__(
        self, conflicts: list[EmployeeConstraint | Absence], short_breaks: list[ShortBreak]
    ) -> None:
        super().__init__("the assignment needs confirmation")
        self.conflicts = conflicts
        self.short_breaks = short_breaks


class UnavailableError(ConfirmationNeededError):
    """The person has constraints or absences then. The manager may confirm anyway."""


class ShortBreakError(ConfirmationNeededError):
    """Too little rest before or after another shift. The manager must confirm, and
    record that the worker agreed.
    """


class SlotTakenError(Exception):
    """Someone is already on this position. They have to be removed first."""


def is_qualified(employee: Qualifications, slot: RosterSlot, tool_id: int) -> bool:
    """Job role, certification for the tool and, for position 1, the lead flag.

    The same rule the scheduler uses (`app/scheduler/rules.py`).
    """
    return qualifies(employee, slot.job_role, tool_id, lead=slot.position == LEAD_POSITION)


def find_conflicts(
    session: Session, employee: Employee, shift: ShiftDemand
) -> list[EmployeeConstraint | Absence]:
    """The constraints and approved absences that overlap the shift."""
    return find_conflicts_between(session, employee, shift.report_at, shift.end_at)


def find_conflicts_between(
    session: Session, employee: Employee, start: datetime, end: datetime
) -> list[EmployeeConstraint | Absence]:
    """The constraints and approved absences that overlap the hours (a shift's, or office work's).

    Constraints follow the submission rules of the week (see `week_entries`).
    """
    conflicts: dict[tuple[type, int], EmployeeConstraint | Absence] = {}
    for week_start in weeks_touched(start, end):
        entries = week_entries(session, employee, week_start)
        blocking: list[EmployeeConstraint | Absence] = [*entries.constraints, *entries.absences]
        for entry in blocking:
            if entry.start_at < end and entry.end_at > start:
                # A long entry appears in two weeks, so it is keyed to be listed once.
                conflicts[type(entry), entry.id] = entry
    return list(conflicts.values())


def find_short_breaks(session: Session, employee: Employee, shift: ShiftDemand) -> list[ShortBreak]:
    """The person's other shifts that leave less than `FULL_BREAK` of rest before or
    after this one. Overlapping shifts are not breaks: they are blocked.
    """
    query = (
        select(Assignment)
        .where(
            Assignment.employee_id == employee.id,
            Assignment.shift_demand_id != shift.id,
            Assignment.shared_with_id.is_(None),
            Assignment.start_at < shift.end_at + FULL_BREAK,
            Assignment.end_at > shift.report_at - FULL_BREAK,
        )
        .order_by(Assignment.start_at)
    )
    breaks = []
    for other in session.scalars(query):
        length = max(other.start_at - shift.end_at, shift.report_at - other.end_at)
        if timedelta(0) <= length < FULL_BREAK:
            breaks.append(ShortBreak(other.shift_demand_id, length))
    return breaks


def check_person(
    session: Session,
    employee: Employee,
    slot: RosterSlot,
    shift: ShiftDemand,
    *,
    confirm_unavailable: bool,
) -> None:
    """Raise if the person may not take the slot, or is unavailable and unconfirmed.

    Short breaks are checked by `assign`, because they need the worker's agreement too.
    """
    # Read again under a shared lock, so that a change to the shift happening at this
    # moment (times, tool, cancellation) finishes first and is seen here.
    session.refresh(shift, with_for_update={"read": True})
    if shift.cancelled_at is not None:
        raise CancelledShiftError
    # Read again under a shared lock: a deactivation happening at this moment either
    # finishes first and is seen here, or waits and then removes the new assignment.
    # An exclusive lock (FOR NO KEY UPDATE), so that two assignments of one person made at
    # the same moment take turns, and the second sees the short break the first created.
    session.refresh(employee, with_for_update={"key_share": True})
    if employee.deactivated_at is not None:
        raise DeactivatedError
    if not is_qualified(employee, slot, shift.tool_id):
        raise NotQualifiedError
    if not confirm_unavailable:
        conflicts = find_conflicts(session, employee, shift)
        if conflicts:
            raise UnavailableError(conflicts, find_short_breaks(session, employee, shift))


def new_assignment(slot: RosterSlot, shift: ShiftDemand, employee_id: int) -> Assignment:
    return Assignment(
        roster_slot_id=slot.id,
        shift_demand_id=shift.id,
        employee_id=employee_id,
        start_at=shift.report_at,
        end_at=shift.end_at,
        job_role=slot.job_role,
        position=slot.position,
    )


def assign(
    session: Session,
    manager: Employee,
    slot: RosterSlot,
    employee: Employee,
    *,
    confirm_unavailable: bool = False,
    confirm_short_break: bool = False,
    worker_agreed: bool = False,
) -> Assignment:
    require_manager(manager)
    shift = session.get_one(ShiftDemand, slot.shift_demand_id)
    check_person(session, employee, slot, shift, confirm_unavailable=confirm_unavailable)
    short_breaks = find_short_breaks(session, employee, shift)
    if short_breaks and not (confirm_short_break and worker_agreed):
        raise ShortBreakError([], short_breaks)
    assignment = new_assignment(slot, shift, employee.id)
    try:
        # A nested transaction, so that a rejected insert leaves the session usable.
        with session.begin_nested():
            session.add(assignment)
    except IntegrityError as error:
        if any(name in str(error.orig) for name in OVERLAP_CONSTRAINTS):
            raise OverlapError from error
        if "uq_assignment_roster_slot_id" in str(error.orig):
            raise SlotTakenError from error
        raise
    record_roster_change(
        session,
        audit.Action.ROSTER_ASSIGNED,
        manager,
        assignment,
        after={"confirmed_unavailable": confirm_unavailable},
    )
    roster_changed(session, shift)
    if short_breaks:
        audit.record(
            session,
            audit.Action.SHORT_BREAK_APPROVED,
            manager,
            audit.Subject.SHIFT,
            subject_id=shift.id,
            after={
                "employee_id": employee.id,
                "worker_agreed": True,
                "breaks": [
                    {
                        "other_shift_id": found.other_shift_id,
                        "minutes": int(found.length.total_seconds() // 60),
                        "level": found.level,
                    }
                    for found in short_breaks
                ],
            },
        )
    return assignment


def record_roster_change(
    session: Session,
    action: audit.Action,
    manager: Employee,
    assignment: Assignment,
    *,
    after: dict[str, object] | None = None,
) -> None:
    """One manual edit of the roster. Never the reason of a constraint."""
    person = session.get_one(Employee, assignment.employee_id)
    day = assignment.start_at.astimezone(local_time.LOCAL_ZONE).date()
    place = {
        "employee_id": person.id,
        "job_role": assignment.job_role,
        "position": assignment.position,
    }
    removed = action == audit.Action.ROSTER_REMOVED
    audit.record(
        session,
        action,
        manager,
        audit.Subject.SHIFT,
        subject_id=assignment.shift_demand_id,
        subject_name=f"{day.isoformat()} {person.first_name} {person.last_name}",
        before=place if removed else None,
        after=None if removed else {**place, **(after or {})},
    )


def set_lodging(session: Session, manager: Employee, assignment: Assignment, lodging: bool) -> None:
    """Mark a person as given a room (or take it back). Managers only; audited.

    It is not a change of the schedule, so nobody is notified and nothing is checked.
    """
    require_manager(manager)
    if assignment.lodging == lodging:
        return
    assignment.lodging = lodging
    session.flush()
    record_roster_change(
        session,
        audit.Action.ROSTER_LODGING_CHANGED,
        manager,
        assignment,
        after={"lodging": lodging},
    )


def unassign(session: Session, manager: Employee, assignment: Assignment) -> None:
    require_manager(manager)
    # The lock `check_person` takes, so that a publish in progress finishes first.
    person = session.get_one(Employee, assignment.employee_id)
    session.refresh(person, with_for_update={"key_share": True})
    record_roster_change(session, audit.Action.ROSTER_REMOVED, manager, assignment)
    # Removing a lead also removes them from the other shift of the mission, if shared.
    shared = select(Assignment.shift_demand_id).where(Assignment.shared_with_id == assignment.id)
    shift_ids = [assignment.shift_demand_id, *session.scalars(shared)]
    employee_id = assignment.employee_id
    expire_for_slots(session, [assignment.roster_slot_id])
    session.delete(assignment)
    session.flush()
    for shift_id in shift_ids:
        roster_changed(session, session.get_one(ShiftDemand, shift_id), also=[employee_id])


def remove_future_assignments(session: Session, employee_id: int) -> list[Assignment]:
    """Empty the positions of shifts that have not started. Returns what was removed.

    A shift already in progress keeps its person, because they are working it. A shared
    lead on a two-tool mission is removed from both shifts.
    """
    query = (
        select(Assignment)
        .where(Assignment.employee_id == employee_id, Assignment.start_at > local_time.now())
        .order_by(Assignment.start_at, Assignment.id)
    )
    removed = list(session.scalars(query))
    ids = [assignment.id for assignment in removed]
    expire_for_slots(session, [assignment.roster_slot_id for assignment in removed])
    session.execute(delete(Assignment).where(Assignment.id.in_(ids)))
    for shift_id in sorted({assignment.shift_demand_id for assignment in removed}):
        roster_changed(session, session.get_one(ShiftDemand, shift_id))
    return removed


def upcoming_assignments(session: Session, employee_id: int) -> list[Assignment]:
    """The person's shifts that have not ended yet, soonest first."""
    query = (
        select(Assignment)
        .where(Assignment.employee_id == employee_id, Assignment.end_at > local_time.now())
        .order_by(Assignment.start_at, Assignment.id)
    )
    return list(session.scalars(query))


def missing_slots(session: Session, shift: ShiftDemand) -> list[RosterSlot]:
    """The positions nobody fills, shown in red as "חסר". None on a cancelled shift."""
    if shift.cancelled_at is not None:
        return []
    query = (
        select(RosterSlot)
        .outerjoin(Assignment, Assignment.roster_slot_id == RosterSlot.id)
        .where(RosterSlot.shift_demand_id == shift.id, Assignment.id.is_(None))
        .order_by(RosterSlot.job_role, RosterSlot.position)
    )
    return list(session.scalars(query))
