"""Changing an existing shift: details, times, tool, crew size and vehicles.

The department's rules (docs/spec.md, "משמרת"):
- The system never removes anyone by itself. When a change cannot be saved as it is, it
  says why and who is involved, and the manager decides.
- Blocked: a person not certified for a new tool, a person who would be on two
  shifts at the same time, and a crew too small for the people on it.
- Not blocked: a constraint or absence. After a change of hours the manager gets the
  list of people to ask, with whatever conflicts each one has.
- The two shifts of a two-tool mission always share report and end times, so a
  change to one's hours changes both.

Managers only. Functions flush but do not commit.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import (
    LEAD_POSITION,
    OVERLAP_CONSTRAINTS,
    Absence,
    Assignment,
    Employee,
    EmployeeConstraint,
    JobRole,
    RosterSlot,
    SequenceType,
    ShiftDemand,
    Site,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import tools
from app.services.messaging.notifications import notify
from app.services.messaging.roster_notices import people_on, shift_values
from app.services.people.permissions import require_manager
from app.services.rostering import scramble, sites
from app.services.rostering.assignments import (
    CancelledShiftError,
    OverlapError,
    ShortBreak,
    find_conflicts,
    find_short_breaks,
    is_qualified,
)
from app.services.rostering.shifts import InvalidShiftError, vehicle_rows
from app.services.vehicles import RetiredVehicleError, lock_for_use


class SameToolError(Exception):
    """The two shifts of a mission must fly different tools."""


class PartnerTimesError(Exception):
    """The other shift of the mission flies outside the new report and end times."""


@dataclass(frozen=True)
class Details:
    """Everything the shift form shows, except the vehicles."""

    tool: Tool
    location: str
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    operators: int
    technicians: int
    site: Site | None = None  # when given, its name replaces `location`
    project_number: str | None = None
    notes: str | None = None
    sequence_type: SequenceType | None = None  # when not given, it stays
    is_scramble: bool | None = None  # when not given, it stays


@dataclass(frozen=True)
class Overlap:
    employee: Employee
    shift: ShiftDemand  # the other shift they are on at the new time


@dataclass(frozen=True)
class TooMany:
    """The manager has to take `remove` of these people off before the crew can shrink."""

    job_role: JobRole
    remove: int
    # Those below the lead: the lead keeps position 1, so removing the lead does not help.
    people: list[Employee]


@dataclass
class Blockers:
    not_certified: list[Employee] = field(default_factory=list)
    overlapping: list[Overlap] = field(default_factory=list)
    too_many: list[TooMany] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.not_certified or self.overlapping or self.too_many)


class ChangeBlockedError(Exception):
    def __init__(self, blockers: Blockers) -> None:
        super().__init__("the change is blocked")
        self.blockers = blockers


@dataclass(frozen=True)
class PersonToAsk:
    employee: Employee
    shift: ShiftDemand
    conflicts: list[EmployeeConstraint | Absence]  # may be empty
    short_breaks: list[ShortBreak]  # rest the new hours leave too short; may be empty


@dataclass(frozen=True)
class ChangeResult:
    shifts: list[ShiftDemand]  # the changed shift first, then its mission partner if moved
    to_ask: list[PersonToAsk]  # empty unless the report or end time changed


def _lock(session: Session, shift: ShiftDemand) -> None:
    """Hold the shift until the transaction ends.

    Assigning takes a shared lock on the shift (`assignments.check_person`), so nobody can
    be added while this change is being checked and saved.
    """
    session.refresh(shift, with_for_update=True)
    # Also the positions: removing one would silently remove a person added to it.
    session.scalars(
        select(RosterSlot)
        .where(RosterSlot.shift_demand_id == shift.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    session.expire(shift, ["slots", "vehicles"])


def _require_not_cancelled(shift: ShiftDemand) -> None:
    if shift.cancelled_at is not None:
        raise CancelledShiftError


def _lock_with_partner(session: Session, shift: ShiftDemand) -> ShiftDemand | None:
    """Lock the shift and its mission partner, and return the partner.

    Always in the order of their ids: two managers changing the two shifts of a mission
    at the same moment take turns, instead of each holding one and waiting for the other.
    """
    partner = _partner(session, shift)
    for row in sorted((s for s in (shift, partner) if s is not None), key=lambda s: s.id):
        _lock(session, row)
    _require_not_cancelled(shift)
    return partner


def _assignments(session: Session, shift: ShiftDemand) -> list[Assignment]:
    query = (
        select(Assignment)
        .where(Assignment.shift_demand_id == shift.id)
        .order_by(Assignment.job_role, Assignment.position)
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query))


def _lock_people(session: Session, employee_ids: list[int]) -> None:
    """Read these people again under a shared lock, in id order.

    A change to their certifications made at the same moment either finishes first and is
    seen here, or waits and then sees the new tool (`employees.update`).
    """
    session.scalars(
        select(Employee)
        .where(Employee.id.in_(employee_ids))
        .order_by(Employee.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).all()


def _partner(session: Session, shift: ShiftDemand) -> ShiftDemand | None:
    if shift.joint_mission_id is None:
        return None
    query = select(ShiftDemand).where(
        ShiftDemand.joint_mission_id == shift.joint_mission_id, ShiftDemand.id != shift.id
    )
    return session.scalars(query).first()


def _find_overlaps(
    session: Session, moved: Sequence[ShiftDemand], details: Details
) -> list[Overlap]:
    """People on the moved shifts who are also on another shift at the new time."""
    moved_ids = [shift.id for shift in moved]
    on_moved = select(Assignment.employee_id).where(Assignment.shift_demand_id.in_(moved_ids))
    query = (
        select(Employee, ShiftDemand)
        .join(Assignment, Assignment.employee_id == Employee.id)
        .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
        .where(
            Employee.id.in_(on_moved),
            ShiftDemand.id.not_in(moved_ids),
            # A shared lead mirrors an ordinary row, which is checked.
            Assignment.shared_with_id.is_(None),
            Assignment.start_at < details.end_at,
            Assignment.end_at > details.report_at,
        )
        .order_by(Employee.id, ShiftDemand.report_at)
    )
    return [Overlap(employee, shift) for employee, shift in session.execute(query)]


def _find_blockers(
    session: Session,
    shift: ShiftDemand,
    moved: Sequence[ShiftDemand],
    details: Details,
) -> Blockers:
    blockers = Blockers()
    current = _assignments(session, shift)
    new_tool = details.tool.id != shift.tool_id
    if new_tool:
        _lock_people(session, [a.employee_id for a in current])
    people = {a.employee_id: session.get_one(Employee, a.employee_id) for a in current}

    # Certifications matter only when the tool changes.
    if new_tool:
        slots = {slot.id: slot for slot in shift.slots}
        blockers.not_certified = [
            people[a.employee_id]
            for a in current
            if not is_qualified(people[a.employee_id], slots[a.roster_slot_id], details.tool.id)
        ]

    if moved:
        blockers.overlapping = _find_overlaps(session, moved, details)

    for role, size in (
        (JobRole.OPERATOR, details.operators),
        (JobRole.TECHNICIAN, details.technicians),
    ):
        below_lead = [a for a in current if a.job_role == role and a.position != LEAD_POSITION]
        excess = len(below_lead) - (size - 1)
        if excess > 0:
            blockers.too_many.append(
                TooMany(role, excess, [people[a.employee_id] for a in below_lead])
            )
    return blockers


def _resize(session: Session, shift: ShiftDemand, role: JobRole, size: int) -> None:
    """Add empty positions, or close the highest ones after moving their people down."""
    slots = {slot.position: slot for slot in shift.slots if slot.job_role == role}
    for position in range(LEAD_POSITION, LEAD_POSITION + size):
        if position not in slots:
            shift.slots.append(RosterSlot(job_role=role, position=position))

    extra = [slot for position, slot in sorted(slots.items()) if position > size]
    if not extra:
        return
    taken = {a.roster_slot_id: a for a in _assignments(session, shift) if a.job_role == role}
    free = [
        slot
        for position, slot in sorted(slots.items())
        if LEAD_POSITION < position <= size and slot.id not in taken
    ]
    # `_find_blockers` made sure everyone fits.
    for slot in extra:
        assignment = taken.get(slot.id)
        if assignment is not None:
            target = free.pop(0)
            assignment.roster_slot_id = target.id
            assignment.position = target.position
    session.flush()
    for slot in extra:
        shift.slots.remove(slot)


def change_shift(
    session: Session, manager: Employee, shift: ShiftDemand, details: Details
) -> ChangeResult:
    require_manager(manager)
    if details.site is not None:
        sites.lock_for_use(session, details.site)  # before the shift lock
    partner = _lock_with_partner(session, shift)
    # A retired site the shift already has may stay.
    if details.site is not None and details.site.id != shift.site_id:
        sites.require_in_use(session, details.site)
    if details.operators < 1 or details.technicians < 1:
        raise InvalidShiftError("a shift needs a shift manager and a technical lead")

    # A retired tool the shift already has may stay.
    if details.tool.id != shift.tool_id:
        tools.require_in_use(session, details.tool)
    if partner is not None and partner.tool_id == details.tool.id:
        raise SameToolError
    hours_change = (details.report_at, details.end_at) != (shift.report_at, shift.end_at)
    takeoff_change = (details.takeoff_at, details.landing_at) != (
        shift.takeoff_at,
        shift.landing_at,
    )
    moved: list[ShiftDemand] = []
    if hours_change:
        moved = [shift]
        # A cancelled partner keeps its hours: they are part of the cancellation record.
        if partner is not None and partner.cancelled_at is None:
            if not (
                details.report_at <= partner.takeoff_at and partner.landing_at <= details.end_at
            ):
                raise PartnerTimesError
            moved.append(partner)

    blockers = _find_blockers(session, shift, moved, details)
    if blockers:
        raise ChangeBlockedError(blockers)

    # A shared lead's second row must always have the same hours as the first, which the
    # database checks after each statement. So it is set aside and written again.
    shared: list[tuple[int, int, int, datetime]] = []
    if moved:
        ids = [row.id for row in moved]
        for copy in session.scalars(
            select(Assignment).where(
                Assignment.shift_demand_id.in_(ids), Assignment.shared_with_id.is_not(None)
            )
        ).all():
            assert copy.shared_with_id and copy.approved_by_id and copy.approved_at
            shared.append(
                (copy.roster_slot_id, copy.shared_with_id, copy.approved_by_id, copy.approved_at)
            )
            session.delete(copy)
        session.flush()

    for slot_role, size in (
        (JobRole.OPERATOR, details.operators),
        (JobRole.TECHNICIAN, details.technicians),
    ):
        _resize(session, shift, slot_role, size)

    shift.tool = details.tool
    if details.sequence_type is not None:
        shift.sequence_type = details.sequence_type
    became_scramble = details.is_scramble is True and not shift.is_scramble
    if details.is_scramble is not None:
        shift.is_scramble = details.is_scramble
    shift.project_number = details.project_number
    shift.notes = details.notes
    shift.site_id = None if details.site is None else details.site.id
    shift.location = (details.location if details.site is None else details.site.name).strip()
    shift.takeoff_at = details.takeoff_at
    shift.landing_at = details.landing_at
    for row in moved or [shift]:
        row.report_at = details.report_at
        row.end_at = details.end_at
    # Positions are separate rows, so the version is raised even if only they changed.
    flag_modified(shift, "location")
    try:
        session.flush()  # the database copies the new hours into the assignments
        for slot_id, original_id, approved_by_id, approved_at in shared:
            original = session.get_one(Assignment, original_id, populate_existing=True)
            slot = session.get_one(RosterSlot, slot_id)
            session.add(
                Assignment(
                    roster_slot_id=slot.id,
                    shift_demand_id=slot.shift_demand_id,
                    employee_id=original.employee_id,
                    start_at=original.start_at,
                    end_at=original.end_at,
                    job_role=slot.job_role,
                    position=slot.position,
                    shared_with_id=original.id,
                    approved_by_id=approved_by_id,
                    approved_at=approved_at,
                )
            )
        session.flush()
    except IntegrityError as error:
        # Someone was put on an overlapping shift at this very moment.
        if any(name in str(error.orig) for name in OVERLAP_CONSTRAINTS):
            raise OverlapError from error
        raise

    if became_scramble:
        scramble.announce(session, manager, shift)

    # A moved takeoff or landing matters to the crew too, even with the same hours.
    # A draft was never shown to anyone, so a change to it is not told either.
    for row in moved or ([shift] if takeoff_change else []):
        if row.draft_at is None:
            notify(session, people_on(session, row.id), "shift_times_changed", shift_values(row))

    to_ask = []
    for row in moved:
        seen: set[int] = set()
        for assignment in _assignments(session, row):
            if assignment.employee_id in seen:
                continue
            seen.add(assignment.employee_id)
            employee = session.get_one(Employee, assignment.employee_id)
            to_ask.append(
                PersonToAsk(
                    employee,
                    row,
                    find_conflicts(session, employee, row),
                    find_short_breaks(session, employee, row),
                )
            )
    return ChangeResult(shifts=moved or [shift], to_ask=to_ask)


def replace_vehicles(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    choices: Sequence[Vehicle | VehicleLicense],
    notes: Mapping[int, str] | None = None,  # by vehicle id
) -> None:
    require_manager(manager)
    saved = [choice for choice in choices if isinstance(choice, Vehicle)]
    lock_for_use(session, saved)  # before the shift lock
    _lock(session, shift)
    _require_not_cancelled(shift)
    # A retired vehicle already on this shift (one that has started) may stay.
    already_on = {row.vehicle_id for row in shift.vehicles}
    if any(v.retired_at is not None and v.id not in already_on for v in saved):
        raise RetiredVehicleError
    shift.vehicles.clear()
    session.flush()  # frees a vehicle that stays, before it is added again
    shift.vehicles.extend(vehicle_rows(choices, notes))
    flag_modified(shift, "location")
    session.flush()
