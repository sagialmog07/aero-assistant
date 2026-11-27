"""Two-platform missions and the shared lead. General managers only.

Functions flush but do not commit.
"""

from sqlalchemy import select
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
from app.services.assignments import check_person, new_assignment
from app.services.permissions import require_manager


class InvalidMissionError(Exception):
    """These shifts cannot form one mission."""


class SharedLeadError(Exception):
    """The lead cannot be shared, or a shared lead prevents the change."""


def link_shifts(
    session: Session, manager: Employee, first: ShiftDemand, second: ShiftDemand
) -> JointMission:
    """Join two shifts with different platforms and the same report and end times.

    Takeoff and landing may differ.
    """
    require_manager(manager)
    if first.platform == second.platform:
        raise InvalidMissionError("the shifts must use different platforms")
    if (first.report_at, first.end_at) != (second.report_at, second.end_at):
        raise InvalidMissionError("the report and end times must match")
    if first.joint_mission_id is not None or second.joint_mission_id is not None:
        raise InvalidMissionError("a shift already belongs to a mission")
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
        raise SharedLeadError("remove the shared lead first")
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

    The person must be qualified for the other shift's platform too. Remove it with
    `unassign`; removing the first assignment removes it as well.
    """
    require_manager(manager)
    if first.shared_with_id is not None:
        raise SharedLeadError("share from the original assignment")
    if first.position != LEAD_POSITION or slot.position != LEAD_POSITION:
        raise SharedLeadError("only a shift manager or technical lead can be shared")
    if first.job_role != slot.job_role:
        raise SharedLeadError("the role must be the same on both shifts")
    first_shift = session.get_one(ShiftDemand, first.shift_demand_id)
    shift = session.get_one(ShiftDemand, slot.shift_demand_id)
    mission_id = first_shift.joint_mission_id
    if shift.id == first_shift.id or mission_id is None or shift.joint_mission_id != mission_id:
        raise SharedLeadError("the shifts must be the two shifts of one mission")

    employee = session.get_one(Employee, first.employee_id)
    check_person(session, employee, slot, shift, confirm_unavailable=confirm_unavailable)

    shared = new_assignment(slot, shift, employee.id)
    shared.shared_with_id = first.id
    shared.approved_by_id = manager.id
    shared.approved_at = local_time.now()
    session.add(shared)
    session.flush()
    return shared
