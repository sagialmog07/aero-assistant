"""Creating, listing, cancelling and deleting shifts, and choosing vehicles. Managers only.

Functions flush but do not commit: the caller decides.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session, selectinload

from app import local_time
from app.local_time import has_time_zone
from app.models import (
    CANCEL_NOTE_LENGTH,
    LEAD_POSITION,
    Assignment,
    CancelledAssignment,
    Employee,
    JobRole,
    JointMission,
    RosterPublication,
    RosterSlot,
    SequenceType,
    ShiftDemand,
    ShiftType,
    ShiftVehicle,
    Site,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import audit, tools
from app.services import vehicles as fleet
from app.services.messaging.notifications import notify
from app.services.messaging.roster_notices import people_on, shift_values
from app.services.people.permissions import require_manager
from app.services.rostering import scramble, sites, swap_close
from app.services.rostering.assignments import new_assignment
from app.services.rostering.draft_errors import ShiftIsDraftError, ShiftNotDraftError

DEFAULT_VEHICLES = (VehicleLicense.REGULAR, VehicleLicense.C1)


class InvalidShiftError(Exception):
    """The requested shift is missing information or breaks a rule."""


class ShiftHasPeopleError(Exception):
    """Only a shift nobody was ever on can be deleted. Cancel it instead."""


class ShiftNotCancelledError(Exception):
    """Only a cancelled shift can be taken off the weekly plan."""


class CancelLabel(StrEnum):
    """How the department names a cancellation, by how short the notice was.

    Also the kind a manager chooses when cancelling (D34), where "cancelled" means "other".
    """

    WITHIN_12 = "within_12"  # "ביטול 12"
    WITHIN_24 = "within_24"  # "ביטול 24"
    CANCELLED = "cancelled"  # "מבוטלת"


def cancel_label(notice: timedelta) -> CancelLabel:
    """Less than 12 hours before the report time, including after it, then less than 24.

    Exactly 12 hours is "ביטול 24" and exactly 24 is a plain cancellation: "less than".
    """
    if notice < timedelta(hours=12):
        return CancelLabel.WITHIN_12
    if notice < timedelta(hours=24):
        return CancelLabel.WITHIN_24
    return CancelLabel.CANCELLED


class InvalidCancelNoteError(Exception):
    """The description of a cancellation is empty or longer than CANCEL_NOTE_LENGTH."""


def suggested_cancel_kind(shift: ShiftDemand) -> CancelLabel:
    """What the dialog pre-selects: the kind the notice would give if cancelled now."""
    return cancel_label(shift.report_at - local_time.now())


@dataclass(frozen=True)
class Cancellation:
    cancelled_at: datetime
    # How long before the report time. Negative if the shift had already started.
    notice: timedelta
    workers: list[CancelledAssignment]

    @property
    def label(self) -> CancelLabel:
        return cancel_label(self.notice)


def shift_vehicle(choice: Vehicle | VehicleLicense, note: str | None = None) -> ShiftVehicle:
    """Build a row from a saved vehicle, or from only the license that will be needed."""
    if isinstance(choice, Vehicle):
        return ShiftVehicle(
            vehicle_id=choice.id, license_required=choice.license_required, note=note
        )
    return ShiftVehicle(license_required=choice, note=note)


def vehicle_rows(
    choices: Sequence[Vehicle | VehicleLicense], notes: Mapping[int, str] | None = None
) -> list[ShiftVehicle]:
    found = notes or {}
    return [
        shift_vehicle(choice, found.get(choice.id) if isinstance(choice, Vehicle) else None)
        for choice in choices
    ]


def require_in_use(session: Session, chosen: Sequence[Vehicle]) -> None:
    """Refuse a retired vehicle. Locks the vehicles (see `vehicles.lock_for_use`)."""
    fleet.lock_for_use(session, chosen)
    if any(vehicle.retired_at is not None for vehicle in chosen):
        raise fleet.RetiredVehicleError


def create_shift(
    session: Session,
    manager: Employee,
    *,
    location: str = "",
    site: Site | None = None,
    report_at: datetime,
    takeoff_at: datetime,
    landing_at: datetime,
    end_at: datetime,
    shift_type: ShiftType | None = None,
    tool: Tool | None = None,
    operators: int | None = None,
    technicians: int | None = None,
    vehicles: Sequence[Vehicle | VehicleLicense] | None = None,
    vehicle_notes: Mapping[int, str] | None = None,  # by vehicle id
    project_number: str | None = None,
    notes: str | None = None,
    sequence_type: SequenceType = SequenceType.AIR,
    is_scramble: bool = False,
) -> ShiftDemand:
    """Create a shift by hand, or from a shift type.

    A scramble shift tells everyone certified for its tool at once (`scramble.announce`).

    With a type, `tool`, `operators` and `technicians` override its values for this
    shift only. Without one, all three are required. Both counts include the lead.
    Without `vehicles`, the shift gets one regular and one C1 vehicle.
    With a `site`, its name is the shift's location.
    """
    require_manager(manager)

    if shift_type is not None:
        tool = shift_type.tool if tool is None else tool
        operators = shift_type.operators_required if operators is None else operators
        technicians = shift_type.technicians_required if technicians is None else technicians
    if tool is None or operators is None or technicians is None:
        raise InvalidShiftError("tool, operators and technicians are required")
    # The database cannot easily require that a lead slot exists, so it is checked here.
    if operators < 1 or technicians < 1:
        raise InvalidShiftError("a shift needs a shift manager and a technical lead")
    if not all(has_time_zone(moment) for moment in (report_at, takeoff_at, landing_at, end_at)):
        raise InvalidShiftError("times must include a time zone")

    if site is not None:
        sites.require_in_use(session, site)
        location = site.name
    if not location.strip():
        raise InvalidShiftError("a shift needs a site or a location")

    tools.require_in_use(session, tool)
    chosen = DEFAULT_VEHICLES if vehicles is None else vehicles
    require_in_use(session, [choice for choice in chosen if isinstance(choice, Vehicle)])
    crew = ((JobRole.OPERATOR, operators), (JobRole.TECHNICIAN, technicians))
    shift = ShiftDemand(
        shift_type_id=None if shift_type is None else shift_type.id,
        tool=tool,
        sequence_type=sequence_type,
        is_scramble=is_scramble,
        site_id=None if site is None else site.id,
        location=location.strip(),
        project_number=project_number,
        notes=notes,
        report_at=report_at,
        takeoff_at=takeoff_at,
        landing_at=landing_at,
        end_at=end_at,
        slots=[
            RosterSlot(job_role=role, position=position)
            for role, count in crew
            for position in range(LEAD_POSITION, LEAD_POSITION + count)
        ],
        vehicles=vehicle_rows(chosen, vehicle_notes),
    )
    # A shift added to a week that is already published is held back as a draft, so that nobody
    # sees it or is told about it before the coordinator has called the people. A scramble is
    # the exception: it is announced at once.
    if not is_scramble and _touches_published_week(session, shift):
        shift.draft_at = local_time.now()
        shift.draft_by_id = manager.id
    session.add(shift)
    session.flush()
    if is_scramble:
        scramble.announce(session, manager, shift)
    return shift


def _touches_published_week(session: Session, shift: ShiftDemand) -> bool:
    weeks = local_time.weeks_touched(shift.report_at, shift.end_at)
    found = session.scalar(
        select(RosterPublication.week_start).where(RosterPublication.week_start.in_(weeks)).limit(1)
    )
    return found is not None


def choose_vehicle(
    session: Session, manager: Employee, row: ShiftVehicle, vehicle: Vehicle
) -> None:
    """Pick the saved vehicle for a shift. Its license replaces the requirement."""
    require_manager(manager)
    require_in_use(session, [vehicle])
    row.vehicle_id = vehicle.id
    row.license_required = vehicle.license_required
    session.flush()


def week_shifts(session: Session, manager: Employee, week_start: date) -> list[ShiftDemand]:
    """The shifts touching a week, by report time, with their positions and vehicles.

    A shift taken off the weekly plan is left out; a cancelled one stays, marked. Drafts
    are included: only managers read this.
    """
    require_manager(manager)
    return week_shifts_public(session, week_start, drafts=True)


def week_shifts_public(
    session: Session, week_start: date, *, drafts: bool = False
) -> list[ShiftDemand]:
    """Like week_shifts but requires no manager role: for a published roster.

    Drafts (shifts a manager added after publication and has not added to the plan yet) are
    left out unless `drafts` is set. Every read for workers goes through here, so none of them
    can show one.
    """
    begins = local_time.start_of_day(week_start)
    ends = local_time.start_of_day(week_start + timedelta(days=7))
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.report_at < ends,
            ShiftDemand.end_at > begins,
            ShiftDemand.hidden_at.is_(None),
        )
        .options(selectinload(ShiftDemand.slots), selectinload(ShiftDemand.vehicles))
        .order_by(ShiftDemand.report_at, ShiftDemand.id)
    )
    if not drafts:
        query = query.where(ShiftDemand.draft_at.is_(None))
    return list(session.scalars(query))


def cancellation_of(session: Session, shift: ShiftDemand) -> Cancellation | None:
    return cancellations_of(session, [shift]).get(shift.id)


def cancellations_of(session: Session, shifts: Sequence[ShiftDemand]) -> dict[int, Cancellation]:
    """The cancelled ones among these shifts, keyed by shift id, read with one query."""
    cancelled = {shift.id: shift for shift in shifts if shift.cancelled_at is not None}
    if not cancelled:
        return {}
    workers: dict[int, list[CancelledAssignment]] = {shift_id: [] for shift_id in cancelled}
    query = (
        select(CancelledAssignment)
        .where(CancelledAssignment.shift_demand_id.in_(cancelled))
        .order_by(CancelledAssignment.job_role, CancelledAssignment.position)
    )
    for worker in session.scalars(query):
        workers[worker.shift_demand_id].append(worker)
    result = {}
    for shift_id, shift in cancelled.items():
        assert shift.cancelled_at is not None  # how it got into `cancelled`
        result[shift_id] = Cancellation(
            cancelled_at=shift.cancelled_at,
            notice=shift.report_at - shift.cancelled_at,
            workers=workers[shift_id],
        )
    return result


def cancel_shift(
    session: Session, manager: Employee, shift: ShiftDemand, kind: CancelLabel, note: str
) -> Cancellation:
    """Keep the shift, marked cancelled with the manager's kind and description, free
    everyone on it, and take it off the weekly plan (D34).

    Who was on it is kept for their compensation and the weekly recap. Cancelling twice
    keeps the first time, kind and description.
    """
    require_manager(manager)
    note = note.strip()
    if not note or len(note) > CANCEL_NOTE_LENGTH:
        raise InvalidCancelNoteError
    # Held until the transaction ends, so that nobody is assigned while it is cancelled.
    session.refresh(shift, with_for_update=True)
    if shift.draft_at is not None:
        raise ShiftIsDraftError
    if shift.cancelled_at is not None:
        found = cancellation_of(session, shift)
        assert found is not None
        return found

    on_shift = list(
        session.scalars(select(Assignment).where(Assignment.shift_demand_id == shift.id))
    )
    # A lead shared with the other shift of a mission is copied there with a pointer to
    # this shift's row, and deleting the row would delete the copy too. That person
    # still leads the other shift, so their copy is rebuilt there as an ordinary row.
    shared_copies = list(
        session.scalars(
            select(Assignment).where(Assignment.shared_with_id.in_([a.id for a in on_shift]))
        )
    )
    kept_elsewhere = [(copy.roster_slot_id, copy.employee_id) for copy in shared_copies]

    shift.cancelled_at = local_time.now()
    shift.cancelled_by_id = manager.id
    shift.cancel_kind = kind
    shift.cancel_note = note
    swap_close.expire_for_shift(session, shift.id)
    for assignment in on_shift:
        session.add(
            CancelledAssignment(
                shift_demand_id=shift.id,
                employee_id=assignment.employee_id,
                job_role=assignment.job_role,
                position=assignment.position,
            )
        )
    # One statement, so the database's own cascade from a row to its copy cannot clash
    # with deleting the copy separately.
    removed = [row.id for row in [*shared_copies, *on_shift]]
    session.flush()
    session.execute(delete(Assignment).where(Assignment.id.in_(removed)))
    for row in [*shared_copies, *on_shift]:
        session.expunge(row)
    for slot_id, employee_id in kept_elsewhere:
        slot = session.get_one(RosterSlot, slot_id)
        other = session.get_one(ShiftDemand, slot.shift_demand_id)
        session.add(new_assignment(slot, other, employee_id))
    session.flush()

    cancellation = cancellation_of(session, shift)
    assert cancellation is not None
    notify(
        session,
        [worker.employee_id for worker in cancellation.workers],
        "shift_cancelled",
        {**shift_values(shift), "notice_minutes": int(cancellation.notice.total_seconds() // 60)},
    )
    audit.record(
        session,
        audit.Action.SHIFT_CANCELLED,
        manager,
        audit.Subject.SHIFT,
        subject_id=shift.id,
        subject_name=shift.report_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
        before={"cancelled": False},
        # The kind, never the description: free text stays out of the audit log.
        after={
            "cancelled": True,
            "kind": kind,
            "notice_minutes": int(cancellation.notice.total_seconds() // 60),
            "employee_ids": [worker.employee_id for worker in cancellation.workers],
        },
    )
    # Workers no longer see it; the recap still reads it.
    hide_shift(session, manager, shift)
    return cancellation


def hide_shift(session: Session, manager: Employee, shift: ShiftDemand) -> None:
    """Take a cancelled shift off the weekly plan and its publication.

    The shift and who was on it are kept, for their compensation. Hiding twice keeps
    the first time.
    """
    require_manager(manager)
    session.refresh(shift, with_for_update=True)
    if shift.cancelled_at is None:
        raise ShiftNotCancelledError
    if shift.hidden_at is not None:
        return
    shift.hidden_at = local_time.now()
    shift.hidden_by_id = manager.id
    session.flush()
    audit.record(
        session,
        audit.Action.SHIFT_HIDDEN,
        manager,
        audit.Subject.SHIFT,
        subject_id=shift.id,
        subject_name=shift.report_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
        before={"hidden": False},
        after={"hidden": True},
    )


def delete_shift(session: Session, manager: Employee, shift: ShiftDemand) -> None:
    """For a shift entered by mistake. One that has or had people must be cancelled.

    A draft is the exception: nobody was ever told about it, so it goes with whoever was put
    on it, and no notice is sent (`remove_draft`).
    """
    require_manager(manager)
    if shift.draft_at is not None:
        return remove_draft(session, manager, shift)
    had_people = session.scalar(
        select(
            exists().where(Assignment.shift_demand_id == shift.id)
            | exists().where(CancelledAssignment.shift_demand_id == shift.id)
        )
    )
    if had_people:
        raise ShiftHasPeopleError
    mission_id = shift.joint_mission_id
    session.delete(shift)
    session.flush()
    if mission_id is not None:
        # A mission needs both of its shifts; the other one becomes an ordinary shift.
        for other in session.scalars(
            select(ShiftDemand).where(ShiftDemand.joint_mission_id == mission_id)
        ):
            other.joint_mission_id = None
        session.flush()
        session.delete(session.get_one(JointMission, mission_id))
        session.flush()


def remove_draft(session: Session, manager: Employee, shift: ShiftDemand) -> None:
    """Delete a draft with whoever was put on it. Nobody is told: they never saw it."""
    require_manager(manager)
    session.refresh(shift, with_for_update=True)
    if shift.draft_at is None:
        raise ShiftNotDraftError
    audit.record(
        session,
        audit.Action.SHIFT_DRAFT_REMOVED,
        manager,
        audit.Subject.SHIFT,
        subject_id=shift.id,
    )
    mission_id = shift.joint_mission_id
    session.delete(shift)
    session.flush()
    if mission_id is not None:
        for other in session.scalars(
            select(ShiftDemand).where(ShiftDemand.joint_mission_id == mission_id)
        ):
            other.joint_mission_id = None
        session.flush()
        session.delete(session.get_one(JointMission, mission_id))
        session.flush()


def confirm_draft(session: Session, manager: Employee, shift: ShiftDemand) -> list[int]:
    """Add a draft to the weekly plan. From now on workers see it, and the people on it are
    told (`shift_added`). Returns who was told.
    """
    require_manager(manager)
    session.refresh(shift, with_for_update=True)
    if shift.draft_at is None:
        raise ShiftNotDraftError
    shift.draft_at = None
    shift.draft_by_id = None
    session.flush()
    audit.record(
        session,
        audit.Action.SHIFT_DRAFT_CONFIRMED,
        manager,
        audit.Subject.SHIFT,
        subject_id=shift.id,
    )
    told = people_on(session, shift.id)
    if shift.end_at > local_time.now():
        notify(session, told, "shift_added", shift_values(shift))
    return told
