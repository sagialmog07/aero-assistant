from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    Employee,
    JobRole,
    PermissionRole,
    RosterSlot,
    ShiftDemand,
    Tool,
)
from app.services import calendar
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints
from app.services.rostering import assignments, shifts
from tests.factories import TOOL_2C, make_employee

# A night shift in the week of 3 January, which starts on Tuesday at 22:00.
REPORT = datetime(2027, 1, 5, 22, 0, tzinfo=LOCAL_ZONE)
HOUR = timedelta(hours=1)


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def manager(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def operator(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    """A shift manager certified on 2c."""
    return _saved_employee(session, "operator@example.com", operator_2c=True, is_shift_manager=True)


@pytest.fixture
def other(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "other@example.com", operator_2c=True, is_shift_manager=True)


def make_shift(
    session: Session, manager: Employee, start: datetime = REPORT, hours: int = 8
) -> ShiftDemand:
    end = start + hours * HOUR
    shift = shifts.create_shift(
        session,
        manager,
        location="base",
        report_at=start,
        takeoff_at=start,
        landing_at=end,
        end_at=end,
        tool=session.get_one(Tool, TOOL_2C),
        operators=2,
        technicians=1,
    )
    session.commit()
    return shift


@pytest.fixture
def shift(session: Session, manager: Employee) -> ShiftDemand:
    return make_shift(session, manager)


def slot_of(shift: ShiftDemand, position: int = 1, role: JobRole = JobRole.OPERATOR) -> RosterSlot:
    return next(s for s in shift.slots if (s.job_role, s.position) == (role, position))


@pytest.fixture
def assignment(
    session: Session, manager: Employee, shift: ShiftDemand, operator: Employee
) -> Assignment:
    assignment = assignments.assign(session, manager, slot_of(shift), operator)
    session.commit()
    return assignment


def test_assignment_copies_the_shift_times(shift: ShiftDemand, assignment: Assignment) -> None:
    assert (assignment.start_at, assignment.end_at) == (shift.report_at, shift.end_at)


def test_unfilled_positions_are_missing(
    session: Session, shift: ShiftDemand, assignment: Assignment
) -> None:
    missing = assignments.missing_slots(session, shift)

    assert [(s.job_role, s.position) for s in missing] == [
        (JobRole.OPERATOR, 2),
        (JobRole.TECHNICIAN, 1),
    ]


def test_removing_a_person_makes_the_slot_missing_again(
    session: Session, manager: Employee, shift: ShiftDemand, assignment: Assignment
) -> None:
    assignments.unassign(session, manager, assignment)

    assert len(assignments.missing_slots(session, shift)) == 3


def test_only_a_manager_assigns_and_removes(
    session: Session,
    shift: ShiftDemand,
    operator: Employee,
    other: Employee,
    assignment: Assignment,
) -> None:
    # Being a shift manager gives no permission to edit the roster.
    with pytest.raises(NotAManagerError):
        assignments.assign(session, operator, slot_of(shift, 2), other)
    with pytest.raises(NotAManagerError):
        assignments.unassign(session, operator, assignment)


@pytest.mark.parametrize(
    ("overrides", "position", "role"),
    [
        # Not an operator at all.
        ({"is_operator": False, "is_technician": True, "technician_2c": True}, 2, "operator"),
        # Certified on the other platform only.
        ({"operator_3b": True}, 2, "operator"),
        # Not a shift manager.
        ({"operator_2c": True}, 1, "operator"),
        # Not a technical lead.
        ({"is_technician": True, "technician_2c": True}, 1, "technician"),
    ],
)
def test_blocks_an_unqualified_person(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    overrides: dict[str, Any],
    position: int,
    role: str,
) -> None:
    person = _saved_employee(session, "unqualified@example.com", **overrides)
    slot = slot_of(shift, position, JobRole(role))

    # Confirming unavailability does not get around a qualification.
    with pytest.raises(assignments.NotQualifiedError):
        assignments.assign(session, manager, slot, person, confirm_unavailable=True)


@pytest.mark.parametrize(
    ("overrides", "position", "role"),
    [
        ({"operator_2c": True}, 2, "operator"),
        (
            {"is_technician": True, "technician_2c": True, "is_technical_lead": True},
            1,
            "technician",
        ),
    ],
)
def test_allows_a_qualified_person(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    overrides: dict[str, Any],
    position: int,
    role: str,
) -> None:
    person = _saved_employee(session, "qualified@example.com", **overrides)

    assignments.assign(session, manager, slot_of(shift, position, JobRole(role)), person)


def test_one_person_per_position(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    other: Employee,
    assignment: Assignment,
) -> None:
    with pytest.raises(assignments.SlotTakenError):
        assignments.assign(session, manager, slot_of(shift), other)


@pytest.mark.parametrize("offset", [-7, -1, 0, 1, 7])
def test_no_overlapping_shifts_for_one_person(
    session: Session,
    manager: Employee,
    operator: Employee,
    assignment: Assignment,
    offset: int,
) -> None:
    overlapping = make_shift(session, manager, REPORT + offset * HOUR)

    with pytest.raises(assignments.OverlapError):
        assignments.assign(session, manager, slot_of(overlapping), operator)

    assert session.query(Assignment).count() == 1  # the session is still usable


def test_one_person_cannot_hold_two_positions_in_a_shift(
    session: Session,
    manager: Employee,
    shift: ShiftDemand,
    operator: Employee,
    assignment: Assignment,
) -> None:
    with pytest.raises(assignments.OverlapError):
        assignments.assign(session, manager, slot_of(shift, 2), operator)


def test_overlapping_shifts_may_have_different_people(
    session: Session, manager: Employee, other: Employee, assignment: Assignment
) -> None:
    overlapping = make_shift(session, manager)

    assignments.assign(session, manager, slot_of(overlapping), other)


@pytest.mark.parametrize("offset", [-8, 8])
def test_back_to_back_shifts_are_allowed(
    session: Session,
    manager: Employee,
    operator: Employee,
    assignment: Assignment,
    offset: int,
) -> None:
    next_door = make_shift(session, manager, REPORT + offset * HOUR)

    # No rest at all, so it is a red short break: allowed once confirmed.
    assignments.assign(
        session,
        manager,
        slot_of(next_door),
        operator,
        confirm_short_break=True,
        worker_agreed=True,
    )


def test_the_database_itself_rejects_an_overlap(
    session: Session, manager: Employee, assignment: Assignment
) -> None:
    other_shift = make_shift(session, manager, REPORT + HOUR)
    slot = slot_of(other_shift)
    # Bypasses the service, as a bug in application code might.
    session.add(
        Assignment(
            roster_slot_id=slot.id,
            shift_demand_id=other_shift.id,
            employee_id=assignment.employee_id,
            start_at=other_shift.report_at,
            end_at=other_shift.end_at,
            job_role=slot.job_role,
            position=slot.position,
        )
    )

    with pytest.raises(IntegrityError, match="ex_assignment_no_overlap"):
        session.commit()


@pytest.mark.parametrize(
    "change",
    [
        "start_at = start_at - interval '1 hour'",
        "end_at = end_at + interval '1 hour'",
        # A shift other than the slot's.
        "shift_demand_id = shift_demand_id + 1",
    ],
)
def test_the_copy_must_match_the_shift(
    session: Session, manager: Employee, assignment: Assignment, change: str
) -> None:
    make_shift(session, manager)

    with pytest.raises(IntegrityError, match="fk_assignment_"):
        session.execute(text(f"UPDATE assignment SET {change}"))


def move(shift: ShiftDemand, delta: timedelta) -> None:
    shift.report_at += delta
    shift.takeoff_at += delta
    shift.landing_at += delta
    shift.end_at += delta


def test_assignments_follow_a_change_of_shift_times(
    session: Session, shift: ShiftDemand, assignment: Assignment
) -> None:
    move(shift, 24 * HOUR)
    session.commit()
    session.expire_all()

    assert assignment.start_at == REPORT + 24 * HOUR
    assert assignment.end_at == REPORT + 32 * HOUR


def test_a_time_change_that_creates_an_overlap_is_rejected(
    session: Session, manager: Employee, operator: Employee, assignment: Assignment
) -> None:
    later = make_shift(session, manager, REPORT + 24 * HOUR)
    assignments.assign(session, manager, slot_of(later), operator)
    session.commit()

    move(later, -23 * HOUR)

    with pytest.raises(IntegrityError, match="ex_assignment_no_overlap"):
        session.commit()


def test_deleting_a_shift_deletes_its_assignments(session: Session, assignment: Assignment) -> None:
    session.execute(text("DELETE FROM shift_demand"))

    assert session.query(Assignment).count() == 0


def block(session: Session, manager: Employee, person: Employee, start: datetime) -> None:
    constraints.add_constraint(
        session,
        manager,
        employee_id=person.id,
        start_at=start,
        end_at=start + 2 * HOUR,
        reason="busy",
    )


def test_warns_about_a_constraint_and_allows_confirmation(
    session: Session, manager: Employee, shift: ShiftDemand, operator: Employee
) -> None:
    block(session, manager, operator, REPORT + HOUR)

    with pytest.raises(assignments.UnavailableError) as raised:
        assignments.assign(session, manager, slot_of(shift), operator)
    assert len(raised.value.conflicts) == 1
    assert session.query(Assignment).count() == 0

    assignments.assign(session, manager, slot_of(shift), operator, confirm_unavailable=True)


def test_warns_about_an_approved_absence(
    session: Session, manager: Employee, shift: ShiftDemand, operator: Employee
) -> None:
    calendar.add_absence(
        session,
        manager,
        employee_id=operator.id,
        start_at=REPORT - 48 * HOUR,
        end_at=REPORT + HOUR,
        reason="vacation",
    )

    with pytest.raises(assignments.UnavailableError):
        assignments.assign(session, manager, slot_of(shift), operator)


def test_pending_absence_and_unsubmitted_constraint_do_not_warn(
    session: Session, manager: Employee, shift: ShiftDemand, operator: Employee
) -> None:
    calendar.add_absence(
        session,
        operator,
        employee_id=operator.id,
        start_at=REPORT,
        end_at=REPORT + HOUR,
        reason="maybe",
    )
    block(session, operator, operator, REPORT)

    assignments.assign(session, manager, slot_of(shift), operator)


def test_a_constraint_that_only_touches_the_shift_does_not_warn(
    session: Session, manager: Employee, shift: ShiftDemand, operator: Employee
) -> None:
    block(session, manager, operator, REPORT - 2 * HOUR)  # ends as the shift starts
    block(session, manager, operator, REPORT + 8 * HOUR)  # starts as the shift ends

    assignments.assign(session, manager, slot_of(shift), operator)


def test_a_conflict_spanning_two_weeks_is_listed_once(
    session: Session, manager: Employee, operator: Employee
) -> None:
    # Saturday night into Sunday.
    saturday = datetime(2027, 1, 9, 22, 0, tzinfo=LOCAL_ZONE)
    night = make_shift(session, manager, saturday)
    block(session, manager, operator, saturday + HOUR)

    assert len(assignments.find_conflicts(session, operator, night)) == 1


def test_stale_assignment_update_is_rejected(
    session: Session, assignment: Assignment, other: Employee, manager: Employee
) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(Assignment, assignment.id)
        second_copy = second.get_one(Assignment, assignment.id)

        first_copy.employee_id = other.id
        first.commit()

        second_copy.employee_id = manager.id
        with pytest.raises(StaleDataError):
            second.commit()
