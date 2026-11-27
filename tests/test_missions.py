from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    Employee,
    JobRole,
    JointMission,
    PermissionRole,
    Platform,
    RosterSlot,
    ShiftDemand,
)
from app.services import assignments, constraints, missions, shifts
from app.services.permissions import NotAManagerError
from tests.factories import make_employee

REPORT = datetime(2027, 1, 5, 8, 0, tzinfo=LOCAL_ZONE)
HOUR = timedelta(hours=1)
# Certified on both platforms and flagged for both lead roles.
EVERYTHING: dict[str, Any] = {
    "is_operator": True,
    "is_technician": True,
    "operator_2c": True,
    "operator_3b": True,
    "technician_2c": True,
    "technician_3b": True,
    "is_shift_manager": True,
    "is_technical_lead": True,
}


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def manager(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def leader(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "leader@example.com", **EVERYTHING)


def make_shift(
    session: Session,
    manager: Employee,
    platform: Platform,
    start: datetime = REPORT,
    **times: datetime,
) -> ShiftDemand:
    fields: dict[str, Any] = {
        "report_at": start,
        "takeoff_at": start + HOUR,
        "landing_at": start + 6 * HOUR,
        "end_at": start + 8 * HOUR,
    }
    shift = shifts.create_shift(
        session,
        manager,
        location="base",
        platform=platform,
        operators=2,
        technicians=2,
        **(fields | times),
    )
    session.commit()
    return shift


def slot_of(shift: ShiftDemand, role: JobRole = JobRole.OPERATOR, position: int = 1) -> RosterSlot:
    return next(s for s in shift.slots if (s.job_role, s.position) == (role, position))


Pair = tuple[ShiftDemand, ShiftDemand]


@pytest.fixture
def pair(session: Session, manager: Employee) -> Pair:
    """The two linked shifts of one mission. Takeoff times differ."""
    first = make_shift(session, manager, Platform.P2C)
    second = make_shift(session, manager, Platform.P3B, takeoff_at=REPORT + 2 * HOUR)
    missions.link_shifts(session, manager, first, second)
    session.commit()
    return first, second


def lead(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    person: Employee,
    role: JobRole = JobRole.OPERATOR,
    position: int = 1,
) -> Assignment:
    assignment = assignments.assign(session, manager, slot_of(shift, role, position), person)
    session.commit()
    return assignment


def test_links_shifts_with_different_takeoff_times(pair: Pair) -> None:
    first, second = pair

    assert first.joint_mission_id is not None
    assert first.joint_mission_id == second.joint_mission_id


@pytest.mark.parametrize(
    ("platform", "times"),
    [
        (Platform.P2C, {}),  # the same platform twice
        (Platform.P3B, {"report_at": REPORT - HOUR}),
        (Platform.P3B, {"end_at": REPORT + 9 * HOUR}),
    ],
)
def test_rejects_shifts_that_are_not_one_mission(
    session: Session, manager: Employee, platform: Platform, times: dict[str, datetime]
) -> None:
    first = make_shift(session, manager, Platform.P2C)
    second = make_shift(session, manager, platform, **times)

    with pytest.raises(missions.InvalidMissionError):
        missions.link_shifts(session, manager, first, second)


def test_a_shift_joins_only_one_mission(session: Session, manager: Employee, pair: Pair) -> None:
    third = make_shift(session, manager, Platform.P3B)

    with pytest.raises(missions.InvalidMissionError):
        missions.link_shifts(session, manager, pair[0], third)


def test_database_allows_one_shift_per_platform_in_a_mission(
    session: Session, manager: Employee, pair: Pair
) -> None:
    third = make_shift(session, manager, Platform.P2C)
    third.joint_mission_id = pair[0].joint_mission_id

    with pytest.raises(IntegrityError, match="uq_shift_demand_joint_mission_id_platform"):
        session.commit()


@pytest.mark.parametrize("role", [JobRole.OPERATOR, JobRole.TECHNICIAN])
def test_manager_approves_a_shared_lead(
    session: Session, manager: Employee, leader: Employee, pair: Pair, role: JobRole
) -> None:
    first = lead(session, manager, pair[0], leader, role)

    shared = missions.share_lead(session, manager, first, slot_of(pair[1], role))
    session.commit()

    assert (shared.employee_id, shared.shared_with_id) == (leader.id, first.id)
    assert shared.approved_by_id == manager.id
    assert shared.approved_at is not None


def test_without_approval_the_second_lead_is_an_overlap(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    lead(session, manager, pair[0], leader)

    with pytest.raises(assignments.OverlapError):
        assignments.assign(session, manager, slot_of(pair[1]), leader)


@pytest.mark.parametrize(
    ("first_role", "first_position", "role", "position"),
    [
        (JobRole.OPERATOR, 2, JobRole.OPERATOR, 2),
        (JobRole.TECHNICIAN, 2, JobRole.TECHNICIAN, 2),
        (JobRole.OPERATOR, 1, JobRole.OPERATOR, 2),
        (JobRole.OPERATOR, 2, JobRole.OPERATOR, 1),
        (JobRole.OPERATOR, 1, JobRole.TECHNICIAN, 1),
        (JobRole.TECHNICIAN, 1, JobRole.OPERATOR, 1),
    ],
)
def test_only_the_same_lead_role_can_be_shared(
    session: Session,
    manager: Employee,
    leader: Employee,
    pair: Pair,
    first_role: JobRole,
    first_position: int,
    role: JobRole,
    position: int,
) -> None:
    first = lead(session, manager, pair[0], leader, first_role, first_position)

    with pytest.raises(missions.SharedLeadError):
        missions.share_lead(session, manager, first, slot_of(pair[1], role, position))


def _forced_share(
    manager: Employee, first: Assignment, shift: ShiftDemand, slot: RosterSlot
) -> Assignment:
    """A shared row built directly, as a bug in application code might."""
    row = assignments.new_assignment(slot, shift, first.employee_id)
    row.shared_with_id = first.id
    row.approved_by_id = manager.id
    row.approved_at = REPORT
    return row


@pytest.mark.parametrize(
    ("first_role", "first_position", "role", "position", "rule"),
    [
        (JobRole.OPERATOR, 2, JobRole.OPERATOR, 2, "only_leads_shared"),
        (JobRole.TECHNICIAN, 2, JobRole.TECHNICIAN, 2, "only_leads_shared"),
        (JobRole.OPERATOR, 1, JobRole.OPERATOR, 2, "only_leads_shared"),
        (JobRole.OPERATOR, 2, JobRole.OPERATOR, 1, "fk_assignment_shared_with_id"),
        (JobRole.OPERATOR, 1, JobRole.TECHNICIAN, 1, "fk_assignment_shared_with_id"),
    ],
)
def test_database_rejects_sharing_anything_else(
    session: Session,
    manager: Employee,
    leader: Employee,
    pair: Pair,
    first_role: JobRole,
    first_position: int,
    role: JobRole,
    position: int,
    rule: str,
) -> None:
    first = lead(session, manager, pair[0], leader, first_role, first_position)
    session.add(_forced_share(manager, first, pair[1], slot_of(pair[1], role, position)))

    with pytest.raises(IntegrityError, match=rule):
        session.commit()


def test_database_rejects_sharing_with_other_times(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    first = lead(session, manager, pair[0], leader)
    later = make_shift(session, manager, Platform.P3B, REPORT + HOUR)
    session.add(_forced_share(manager, first, later, slot_of(later)))

    with pytest.raises(IntegrityError, match="fk_assignment_shared_with_id"):
        session.commit()


def test_database_rejects_rows_that_share_each_other(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    # Two shared rows pointing at each other would both escape the overlap rule.
    first = lead(session, manager, pair[0], leader)
    shared = missions.share_lead(session, manager, first, slot_of(pair[1]))
    session.commit()
    manager_id = manager.id  # reading it later would save a half-filled row
    first.shared_with_id = shared.id
    first.approved_by_id = manager_id
    first.approved_at = REPORT

    with pytest.raises(IntegrityError, match="fk_assignment_shared_with_id"):
        session.commit()


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("approved_by_id = NULL", "shared_needs_approval"),
        ("approved_at = NULL", "shared_needs_approval"),
        ("employee_id = approved_by_id", "fk_assignment_shared_with_id"),
    ],
)
def test_database_protects_a_shared_assignment(
    session: Session,
    manager: Employee,
    leader: Employee,
    pair: Pair,
    change: str,
    rule: str,
) -> None:
    first = lead(session, manager, pair[0], leader)
    shared = missions.share_lead(session, manager, first, slot_of(pair[1]))
    session.commit()

    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE assignment SET {change} WHERE id = {shared.id}"))


def test_a_third_shift_still_overlaps(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    first = lead(session, manager, pair[0], leader)
    missions.share_lead(session, manager, first, slot_of(pair[1]))
    third = make_shift(session, manager, Platform.P2C, REPORT + HOUR)

    with pytest.raises(assignments.OverlapError):
        assignments.assign(session, manager, slot_of(third), leader)


def test_shifts_must_be_linked(session: Session, manager: Employee, leader: Employee) -> None:
    first_shift = make_shift(session, manager, Platform.P2C)
    unlinked = make_shift(session, manager, Platform.P3B)
    first = lead(session, manager, first_shift, leader)

    with pytest.raises(missions.SharedLeadError):
        missions.share_lead(session, manager, first, slot_of(unlinked))


def test_shared_lead_needs_both_certifications(
    session: Session, manager: Employee, pair: Pair
) -> None:
    only_2c = _saved_employee(session, "2c@example.com", operator_2c=True, is_shift_manager=True)
    first = lead(session, manager, pair[0], only_2c)

    with pytest.raises(assignments.NotQualifiedError):
        missions.share_lead(session, manager, first, slot_of(pair[1]))


def test_shared_lead_warns_about_a_constraint(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    first = lead(session, manager, pair[0], leader)
    constraints.add_constraint(
        session,
        manager,
        employee_id=leader.id,
        start_at=REPORT,
        end_at=REPORT + HOUR,
        reason="busy",
    )

    with pytest.raises(assignments.UnavailableError):
        missions.share_lead(session, manager, first, slot_of(pair[1]))
    missions.share_lead(session, manager, first, slot_of(pair[1]), confirm_unavailable=True)


def test_only_a_general_manager_links_and_approves(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    first = lead(session, manager, pair[0], leader)
    mission = session.get_one(JointMission, pair[0].joint_mission_id)

    # The leader is a shift manager, which gives no management permission.
    with pytest.raises(NotAManagerError):
        missions.share_lead(session, leader, first, slot_of(pair[1]))
    with pytest.raises(NotAManagerError):
        missions.link_shifts(session, leader, *pair)
    with pytest.raises(NotAManagerError):
        missions.unlink_shifts(session, leader, mission)


@pytest.mark.parametrize(("remove_first", "remaining"), [(True, 0), (False, 1)])
def test_removing_assignments(
    session: Session,
    manager: Employee,
    leader: Employee,
    pair: Pair,
    remove_first: bool,
    remaining: int,
) -> None:
    first = lead(session, manager, pair[0], leader)
    shared = missions.share_lead(session, manager, first, slot_of(pair[1]))
    session.commit()

    assignments.unassign(session, manager, first if remove_first else shared)
    session.commit()

    assert session.query(Assignment).count() == remaining


def test_times_cannot_change_while_a_lead_is_shared(
    session: Session, manager: Employee, leader: Employee, pair: Pair
) -> None:
    first = lead(session, manager, pair[0], leader)
    missions.share_lead(session, manager, first, slot_of(pair[1]))
    session.commit()

    pair[0].end_at += HOUR

    with pytest.raises(IntegrityError, match="fk_assignment_shared_with_id"):
        session.commit()


def test_unlinking(session: Session, manager: Employee, leader: Employee, pair: Pair) -> None:
    first = lead(session, manager, pair[0], leader)
    shared = missions.share_lead(session, manager, first, slot_of(pair[1]))
    mission = session.get_one(JointMission, pair[0].joint_mission_id)

    with pytest.raises(missions.SharedLeadError):
        missions.unlink_shifts(session, manager, mission)

    assignments.unassign(session, manager, shared)
    missions.unlink_shifts(session, manager, mission)

    assert [shift.joint_mission_id for shift in pair] == [None, None]
    assert session.query(JointMission).count() == 0
