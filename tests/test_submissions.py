from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.local_time import LOCAL_ZONE, week_start_of, weeks_touched
from app.models import Employee, PermissionRole, WeekDeadline, WeeklySubmission
from app.services.people.permissions import NotAManagerError, NotOwnerError
from app.services.planning import constraints, submissions
from app.services.planning.weeks import DeadlinePassedError, WeekNotOpenError
from tests.factories import make_employee

# "Now" is Monday 28 December 2026 (see the set_now fixture).
THIS_WEEK = date(2026, 12, 27)
NEXT_WEEK = date(2027, 1, 3)
SECOND_WEEK = date(2027, 1, 10)
THIRD_WEEK = date(2027, 1, 17)


def at(day: date, hour: int = 12) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=LOCAL_ZONE)


DEADLINE = at(date(2026, 12, 30))
AFTER_DEADLINE = DEADLINE + timedelta(minutes=1)


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def worker(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "worker@example.com")


@pytest.fixture
def manager(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    # A general manager who also works shifts.
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def deadline(session: Session, manager: Employee) -> WeekDeadline:
    deadline = submissions.set_deadline(session, manager, NEXT_WEEK, DEADLINE)
    session.commit()
    return deadline


def add_constraint(
    session: Session,
    actor: Employee,
    owner: Employee,
    start: datetime,
    end: datetime | None = None,
    reason: str = "busy",
) -> Any:
    return constraints.add_constraint(
        session,
        actor,
        employee_id=owner.id,
        start_at=start,
        end_at=start + timedelta(hours=2) if end is None else end,
        reason=reason,
    )


def reasons(session: Session, employee: Employee, week: date = NEXT_WEEK) -> list[str]:
    return [c.reason for c in submissions.week_entries(session, employee, week).constraints]


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2027, 1, 2), THIS_WEEK),  # Saturday ends a week
        (date(2027, 1, 3), NEXT_WEEK),  # Sunday starts one
        (date(2027, 1, 9), NEXT_WEEK),
    ],
)
def test_weeks_start_on_sunday(day: date, expected: date) -> None:
    assert week_start_of(day) == expected


def test_a_period_ending_at_sunday_midnight_stays_in_its_week() -> None:
    assert weeks_touched(at(date(2027, 1, 9)), at(SECOND_WEEK, 0)) == [NEXT_WEEK]
    assert weeks_touched(at(date(2027, 1, 9)), at(SECOND_WEEK, 1)) == [NEXT_WEEK, SECOND_WEEK]


@pytest.mark.parametrize("week", [NEXT_WEEK, SECOND_WEEK])
def test_employee_edits_the_two_coming_weeks(
    session: Session, worker: Employee, week: date
) -> None:
    add_constraint(session, worker, worker, at(week))
    submissions.submit_week(session, worker, worker.id, week)


@pytest.mark.parametrize("week", [THIS_WEEK, THIRD_WEEK])
def test_employee_cannot_edit_other_weeks(session: Session, worker: Employee, week: date) -> None:
    with pytest.raises(WeekNotOpenError):
        add_constraint(session, worker, worker, at(week))
    with pytest.raises(WeekNotOpenError):
        constraints.add_preference(session, worker, employee_id=worker.id, day=week)
    with pytest.raises(WeekNotOpenError):
        submissions.set_desired_shifts(session, worker, worker.id, week, 3)
    with pytest.raises(WeekNotOpenError):
        submissions.submit_week(session, worker, worker.id, week)


def test_employee_changes_nothing_after_the_deadline(
    session: Session,
    worker: Employee,
    deadline: WeekDeadline,
    set_now: Callable[[datetime], None],
) -> None:
    entry = add_constraint(session, worker, worker, at(NEXT_WEEK))
    preference = constraints.add_preference(session, worker, employee_id=worker.id, day=NEXT_WEEK)
    set_now(DEADLINE)  # the deadline itself is already too late

    with pytest.raises(DeadlinePassedError):
        add_constraint(session, worker, worker, at(NEXT_WEEK))
    with pytest.raises(DeadlinePassedError):
        constraints.delete_entry(session, worker, entry)
    with pytest.raises(DeadlinePassedError):
        constraints.delete_entry(session, worker, preference)
    with pytest.raises(DeadlinePassedError):
        submissions.set_desired_shifts(session, worker, worker.id, NEXT_WEEK, 3)
    with pytest.raises(DeadlinePassedError):
        submissions.submit_week(session, worker, worker.id, NEXT_WEEK)


def test_an_entry_cannot_be_moved_out_of_a_closed_week(
    session: Session,
    worker: Employee,
    deadline: WeekDeadline,
    set_now: Callable[[datetime], None],
) -> None:
    preference = constraints.add_preference(session, worker, employee_id=worker.id, day=NEXT_WEEK)
    set_now(AFTER_DEADLINE)

    with pytest.raises(DeadlinePassedError):
        constraints.update_preference(session, worker, preference, day=SECOND_WEEK, note=None)


def test_a_two_week_constraint_needs_both_weeks_open(
    session: Session,
    worker: Employee,
    deadline: WeekDeadline,
    set_now: Callable[[datetime], None],
) -> None:
    set_now(AFTER_DEADLINE)

    with pytest.raises(DeadlinePassedError):
        add_constraint(session, worker, worker, at(date(2027, 1, 9)), at(SECOND_WEEK))
    # The following week alone is still open.
    add_constraint(session, worker, worker, at(SECOND_WEEK))


def test_manager_edits_after_the_deadline(
    session: Session,
    worker: Employee,
    manager: Employee,
    deadline: WeekDeadline,
    set_now: Callable[[datetime], None],
) -> None:
    set_now(AFTER_DEADLINE)

    entry = add_constraint(session, manager, worker, at(NEXT_WEEK))
    submissions.set_desired_shifts(session, manager, worker.id, NEXT_WEEK, 2)
    constraints.delete_entry(session, manager, entry)


def test_moving_the_deadline_opens_the_week_again(
    session: Session,
    worker: Employee,
    manager: Employee,
    deadline: WeekDeadline,
    set_now: Callable[[datetime], None],
) -> None:
    set_now(AFTER_DEADLINE)

    submissions.set_deadline(session, manager, NEXT_WEEK, AFTER_DEADLINE + timedelta(days=1))

    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)
    assert session.query(WeekDeadline).count() == 1


def test_only_a_manager_sets_a_deadline(session: Session, worker: Employee) -> None:
    with pytest.raises(NotAManagerError):
        submissions.set_deadline(session, worker, NEXT_WEEK, DEADLINE)


@pytest.mark.parametrize(
    ("week", "moment"),
    [(date(2027, 1, 4), DEADLINE), (NEXT_WEEK, DEADLINE.replace(tzinfo=None))],
)
def test_rejects_a_bad_deadline(
    session: Session, manager: Employee, week: date, moment: datetime
) -> None:
    with pytest.raises(ValueError):
        submissions.set_deadline(session, manager, week, moment)


def test_nobody_else_can_submit_or_set_shifts(
    session: Session, worker: Employee, manager: Employee
) -> None:
    colleague = _saved_employee(session, "colleague@example.com")

    with pytest.raises(NotOwnerError):
        submissions.submit_week(session, colleague, worker.id, NEXT_WEEK)
    with pytest.raises(NotOwnerError):
        submissions.set_desired_shifts(session, colleague, worker.id, NEXT_WEEK, 1)
    # Even a manager cannot press "send" for someone else.
    with pytest.raises(NotOwnerError):
        submissions.submit_week(session, manager, worker.id, NEXT_WEEK)


def test_edits_after_sending_still_count(session: Session, worker: Employee) -> None:
    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)

    add_constraint(session, worker, worker, at(NEXT_WEEK), reason="added later")

    assert reasons(session, worker) == ["added later"]


def test_non_submitter_keeps_only_the_managers_entries(
    session: Session, worker: Employee, manager: Employee
) -> None:
    add_constraint(session, worker, worker, at(NEXT_WEEK), reason="own")
    add_constraint(session, manager, worker, at(NEXT_WEEK, 15), reason="course")
    constraints.add_preference(session, worker, employee_id=worker.id, day=NEXT_WEEK)
    submissions.set_desired_shifts(session, worker, worker.id, NEXT_WEEK, 1)

    entries = submissions.week_entries(session, worker, NEXT_WEEK)

    assert [c.reason for c in entries.constraints] == ["course"]
    assert entries.preferences == []
    assert entries.desired_shifts == worker.shifts_per_week

    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)
    entries = submissions.week_entries(session, worker, NEXT_WEEK)

    assert [c.reason for c in entries.constraints] == ["own", "course"]
    assert len(entries.preferences) == 1
    assert entries.desired_shifts == 1


def test_submitting_one_week_does_not_submit_another(session: Session, worker: Employee) -> None:
    add_constraint(session, worker, worker, at(SECOND_WEEK), reason="later week")
    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)

    assert reasons(session, worker, SECOND_WEEK) == []
    assert reasons(session, worker, NEXT_WEEK) == []


@pytest.mark.parametrize("submitted", [True, False])
def test_managers_shift_count(
    session: Session, worker: Employee, manager: Employee, submitted: bool
) -> None:
    submissions.set_desired_shifts(session, worker, worker.id, NEXT_WEEK, 1)
    submissions.set_desired_shifts(session, manager, worker.id, NEXT_WEEK, 2)
    if submitted:
        submissions.submit_week(session, worker, worker.id, NEXT_WEEK)

    assert submissions.week_entries(session, worker, NEXT_WEEK).desired_shifts == 2


@pytest.mark.parametrize("count", [0, 3, 4])
def test_manager_may_set_up_to_the_contract(
    session: Session, worker: Employee, manager: Employee, count: int
) -> None:
    submissions.set_desired_shifts(session, manager, worker.id, NEXT_WEEK, count)

    assert submissions.week_entries(session, worker, NEXT_WEEK).desired_shifts == count


@pytest.mark.parametrize("count", [-1, 5])
def test_manager_cannot_go_outside_the_contract(
    session: Session, worker: Employee, manager: Employee, count: int
) -> None:
    with pytest.raises(submissions.TooManyShiftsError):
        submissions.set_desired_shifts(session, manager, worker.id, NEXT_WEEK, count)

    assert session.query(WeeklySubmission).count() == 0


@pytest.mark.parametrize(("submitted", "expected"), [(True, 5), (False, 2)])
def test_employee_changes_the_managers_shift_count(
    session: Session, worker: Employee, manager: Employee, submitted: bool, expected: int
) -> None:
    submissions.set_desired_shifts(session, manager, worker.id, NEXT_WEEK, 2)
    submissions.set_desired_shifts(session, worker, worker.id, NEXT_WEEK, 5)
    if submitted:
        submissions.submit_week(session, worker, worker.id, NEXT_WEEK)

    assert submissions.week_entries(session, worker, NEXT_WEEK).desired_shifts == expected


def test_status_leaves_out_general_managers(
    session: Session, worker: Employee, manager: Employee
) -> None:
    other = _saved_employee(session, "other@example.com")
    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)
    # Setting a number does not count as sending.
    submissions.set_desired_shifts(session, other, other.id, NEXT_WEEK, 3)

    status = submissions.submission_status(session, NEXT_WEEK)

    assert status.submitted == [worker]
    assert status.missing == [other]


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("week_deadline SET week_start = '2027-01-04'", "week_starts_on_sunday"),
        ("weekly_submission SET week_start = '2027-01-04'", "week_starts_on_sunday"),
        ("weekly_submission SET desired_shifts = -1", "desired_shifts_not_negative"),
        ("weekly_submission SET manager_desired_shifts = -1", "manager_desired_shifts_not"),
        ("weekly_submission SET employee_id = 999", "fk_weekly_submission_employee_id"),
    ],
)
def test_database_rejects_bad_data(
    session: Session, worker: Employee, deadline: WeekDeadline, change: str, rule: str
) -> None:
    submissions.submit_week(session, worker, worker.id, NEXT_WEEK)

    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE {change}"))


def test_one_deadline_per_week(session: Session, deadline: WeekDeadline) -> None:
    session.add(WeekDeadline(week_start=NEXT_WEEK, edit_deadline=DEADLINE))

    with pytest.raises(IntegrityError, match="uq_week_deadline_week_start"):
        session.commit()


def test_one_submission_per_employee_per_week(session: Session, worker: Employee) -> None:
    session.add_all(
        [WeeklySubmission(employee_id=worker.id, week_start=NEXT_WEEK) for _ in range(2)]
    )

    with pytest.raises(IntegrityError, match="uq_weekly_submission_employee_id_week_start"):
        session.commit()


def test_stale_deadline_update_is_rejected(session: Session, deadline: WeekDeadline) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(WeekDeadline, deadline.id)
        second_copy = second.get_one(WeekDeadline, deadline.id)

        first_copy.edit_deadline = DEADLINE + timedelta(days=1)
        first.commit()

        second_copy.edit_deadline = DEADLINE + timedelta(days=2)
        with pytest.raises(StaleDataError):
            second.commit()


def test_stale_submission_update_is_rejected(session: Session, worker: Employee) -> None:
    row_id = submissions.submit_week(session, worker, worker.id, NEXT_WEEK).id
    session.commit()

    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(WeeklySubmission, row_id)
        second_copy = second.get_one(WeeklySubmission, row_id)

        first_copy.desired_shifts = 1
        first.commit()

        second_copy.desired_shifts = 2
        with pytest.raises(StaleDataError):
            second.commit()
