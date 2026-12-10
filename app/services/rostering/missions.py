"""Two-tool missions and the shared lead. General managers only.

Functions flush but do not commit.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    LEAD_POSITION,
    Assignment,
    Employee,
    JointMission,
    RosterSlot,
    ShiftDemand,
)
from app.services import audit
from app.services.messaging.roster_notices import roster_changed
from app.services.people.permissions import require_manager
from app.services.rostering.assignments import (
    SlotTakenError,
    check_person,
    new_assignment,
    record_roster_change,
)


class InvalidMissionError(Exception):
    """These shifts cannot form one mission. `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class SharedLeadError(Exception):
    """The lead cannot be shared, or a shared lead prevents the change. `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def link_shifts(
    session: Session, manager: Employee, first: ShiftDemand, second: ShiftDemand
) -> JointMission:
    """Join two shifts with different tools and the same report and end times.

    Takeoff and landing may differ.
    """
    require_manager(manager)
    # Locked in id order, so that neither shift changes while they are being joined.
    for shift in sorted((first, second), key=lambda shift: shift.id):
        session.refresh(shift, with_for_update=True)
    if first.cancelled_at is not None or second.cancelled_at is not None:
        raise InvalidMissionError("shift_cancelled")
    if first.tool_id == second.tool_id:
        raise InvalidMissionError("same_tool")
    if (first.report_at, first.end_at) != (second.report_at, second.end_at):
        raise InvalidMissionError("hours_differ")
    if first.joint_mission_id is not None or second.joint_mission_id is not None:
        raise InvalidMissionError("already_linked")
    mission = JointMission()
    session.add(mission)
    session.flush()  # assigns mission.id
    first.joint_mission_id = second.joint_mission_id = mission.id
    session.flush()
    return mission


def unlink_shifts(session: Session, manager: Employee, mission: JointMission) -> None:
    require_manager(manager)
    shifts = list(
        session.scalars(select(ShiftDemand).where(ShiftDemand.joint_mission_id == mission.id))
    )
    shared = select(Assignment.id).where(
        Assignment.shift_demand_id.in_([shift.id for shift in shifts]),
        Assignment.shared_with_id.is_not(None),
    )
    if session.scalars(shared).first() is not None:
        raise SharedLeadError("remove_shared_lead_first")
    for shift in shifts:
        shift.joint_mission_id = None
    session.flush()
    session.delete(mission)
    session.flush()


def share_lead(
    session: Session,
    manager: Employee,
    first: Assignment,
    slot: RosterSlot,
    *,
    confirm_unavailable: bool = False,
) -> Assignment:
    """Approve the person leading one shift to also lead the other, in the same role.

    The person must be qualified for the other shift's tool too. Remove it with
    `unassign`; removing the first assignment removes it as well.
    """
    require_manager(manager)
    if first.shared_with_id is not None:
        raise SharedLeadError("already_shared")
    if first.position != LEAD_POSITION or slot.position != LEAD_POSITION:
        raise SharedLeadError("not_a_lead_position")
    if first.job_role != slot.job_role:
        raise SharedLeadError("different_role")
    first_shift = session.get_one(ShiftDemand, first.shift_demand_id)
    shift = session.get_one(ShiftDemand, slot.shift_demand_id)
    mission_id = first_shift.joint_mission_id
    if shift.id == first_shift.id or mission_id is None or shift.joint_mission_id != mission_id:
        raise SharedLeadError("not_the_same_mission")

    employee = session.get_one(Employee, first.employee_id)
    check_person(session, employee, slot, shift, confirm_unavailable=confirm_unavailable)

    shared = new_assignment(slot, shift, employee.id)
    shared.shared_with_id = first.id
    shared.approved_by_id = manager.id
    shared.approved_at = local_time.now()
    try:
        with session.begin_nested():
            session.add(shared)
    except IntegrityError as error:
        if "uq_assignment_roster_slot_id" in str(error.orig):
            raise SlotTakenError from error
        raise
    record_roster_change(
        session,
        audit.Action.ROSTER_LEAD_SHARED,
        manager,
        shared,
        after={"confirmed_unavailable": confirm_unavailable},
    )
    roster_changed(session, shift)
    return shared
