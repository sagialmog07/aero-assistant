"""Weekly submission: deadlines, "send", and what counts for each employee.

Functions that change data flush but do not commit.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Absence,
    DayPreference,
    Employee,
    EmployeeConstraint,
    PermissionRole,
    WeekDeadline,
    WeeklySubmission,
)
from app.services import audit
from app.services.calendar import approved_absences
from app.services.constraints import counted_entries
from app.services.permissions import NotOwnerError, require_manager, require_owner_or_manager
from app.services.weeks import (
    DeadlinePassedError,
    WeekNotOpenError,
    find_deadline,
    require_open_weeks,
)


class TooManyShiftsError(Exception):
    """A manager's number must be between zero and the worker's contract."""


@dataclass(frozen=True)
class SubmissionStatus:
    """For the manager's "submitted 11/12" line and the reminder."""

    submitted: list[Employee]
    missing: list[Employee]


@dataclass(frozen=True)
class WeekEntries:
    """What the scheduler should take into account for one employee and week."""

    constraints: list[EmployeeConstraint]
    absences: list[Absence]  # approved ones only; they count even without "send"
    preferences: list[DayPreference]
    desired_shifts: int


def _require_sunday(week_start: date) -> None:
    if local_time.week_start_of(week_start) != week_start:
        raise ValueError("a week starts on Sunday")


def set_deadline(
    session: Session, manager: Employee, week_start: date, edit_deadline: datetime
) -> WeekDeadline:
    """Set or move a week's deadline. Moving it later opens the week again."""
    require_manager(manager)
    _require_sunday(week_start)
    if not local_time.has_time_zone(edit_deadline):
        raise ValueError("the deadline must include a time zone")
    deadline = find_deadline(session, week_start)
    previous = None
    if deadline is None:
        deadline = WeekDeadline(week_start=week_start)
        session.add(deadline)
    else:
        previous = deadline.edit_deadline
    deadline.edit_deadline = edit_deadline
    session.flush()
    if previous != edit_deadline:
        audit.record(
            session,
            audit.Action.DEADLINE_SET,
            manager,
            audit.Subject.WEEK,
            subject_name=week_start.isoformat(),
            before=None if previous is None else {"edit_deadline": previous.isoformat()},
            after={"edit_deadline": edit_deadline.isoformat()},
        )
    return deadline


def _find_submission(
    session: Session, employee_id: int, week_start: date
) -> WeeklySubmission | None:
    query = select(WeeklySubmission).where(
        WeeklySubmission.employee_id == employee_id,
        WeeklySubmission.week_start == week_start,
    )
    return session.scalars(query).first()


def _get_or_add_submission(
    session: Session, employee_id: int, week_start: date
) -> WeeklySubmission:
    submission = _find_submission(session, employee_id, week_start)
    if submission is None:
        submission = WeeklySubmission(employee_id=employee_id, week_start=week_start)
        session.add(submission)
    return submission


def set_desired_shifts(
    session: Session, actor: Employee, employee_id: int, week_start: date, count: int
) -> WeeklySubmission:
    """How many shifts the week should have. A manager enters it for a worker who did
    not submit, and may not go above that worker's contract.
    """
    require_owner_or_manager(actor, employee_id)
    _require_sunday(week_start)
    require_open_weeks(session, actor, [week_start])
    by_manager = actor.permission_role == PermissionRole.MANAGER
    if by_manager:
        # Checked here, because a database constraint cannot compare two tables.
        contract = session.get_one(Employee, employee_id).shifts_per_week
        if not 0 <= count <= contract:
            raise TooManyShiftsError

    submission = _get_or_add_submission(session, employee_id, week_start)
    if by_manager:
        # The manager's number replaces both.
        submission.manager_desired_shifts = count
        submission.desired_shifts = None
    else:
        submission.desired_shifts = count
    session.flush()
    return submission


def submit_week(
    session: Session, actor: Employee, employee_id: int, week_start: date
) -> WeeklySubmission:
    """The "send" button. Only the employee presses it, because it vouches for their entries."""
    if actor.id != employee_id:
        raise NotOwnerError
    _require_sunday(week_start)
    require_open_weeks(session, actor, [week_start])
    submission = _get_or_add_submission(session, employee_id, week_start)
    submission.submitted_at = local_time.now()
    session.flush()
    return submission


def submission_status(session: Session, week_start: date) -> SubmissionStatus:
    """Who has submitted.

    General managers are not expected to, and deactivated employees have left, so both
    are left out.
    """
    expected = session.scalars(
        select(Employee)
        .where(
            Employee.permission_role != PermissionRole.MANAGER,
            Employee.deactivated_at.is_(None),
        )
        .order_by(Employee.id)
    ).all()
    sent = set(
        session.scalars(
            select(WeeklySubmission.employee_id).where(
                WeeklySubmission.week_start == week_start,
                WeeklySubmission.submitted_at.is_not(None),
            )
        )
    )
    return SubmissionStatus(
        submitted=[e for e in expected if e.id in sent],
        missing=[e for e in expected if e.id not in sent],
    )


@dataclass(frozen=True)
class WeekView:
    """One employee's week as a screen shows it, to the employee or to a manager.

    The owner does not see a manager's entry that they replaced; a manager sees every row,
    because that entry still counts if the owner does not submit.
    """

    constraints: list[EmployeeConstraint]
    preferences: list[DayPreference]
    absences: list[Absence]  # approved ones only, read-only here
    submitted: bool
    deadline: datetime | None
    editable: bool  # whether the viewer may still change this week


def _week_rows(
    session: Session, employee_id: int, week_start: date
) -> tuple[list[EmployeeConstraint], list[DayPreference]]:
    """Every constraint and preference row in the week, before any submission rule."""
    next_week = week_start + timedelta(days=7)
    constraints = session.scalars(
        select(EmployeeConstraint)
        .where(
            EmployeeConstraint.employee_id == employee_id,
            EmployeeConstraint.start_at < local_time.start_of_day(next_week),
            EmployeeConstraint.end_at > local_time.start_of_day(week_start),
        )
        .order_by(EmployeeConstraint.start_at, EmployeeConstraint.id)
    )
    preferences = session.scalars(
        select(DayPreference)
        .where(
            DayPreference.employee_id == employee_id,
            DayPreference.day >= week_start,
            DayPreference.day < next_week,
        )
        .order_by(DayPreference.day, DayPreference.id)
    )
    return list(constraints), list(preferences)


def week_view(session: Session, viewer: Employee, employee_id: int, week_start: date) -> WeekView:
    """For the owner and general managers only. Raises `NotOwnerError` for anyone else."""
    require_owner_or_manager(viewer, employee_id)
    _require_sunday(week_start)
    constraints, preferences = _week_rows(session, employee_id, week_start)
    if viewer.permission_role != PermissionRole.MANAGER:
        constraints = [row for row in constraints if not row.replaced_by_owner]
        preferences = [row for row in preferences if not row.replaced_by_owner]
    submission = _find_submission(session, employee_id, week_start)
    deadline = find_deadline(session, week_start)
    try:
        require_open_weeks(session, viewer, [week_start])
        editable = True
    except (WeekNotOpenError, DeadlinePassedError):
        editable = False
    return WeekView(
        constraints=constraints,
        preferences=preferences,
        absences=approved_absences(
            session,
            employee_id,
            local_time.start_of_day(week_start),
            local_time.start_of_day(week_start + timedelta(days=7)),
        ),
        submitted=submission is not None and submission.submitted_at is not None,
        deadline=None if deadline is None else deadline.edit_deadline,
        editable=editable,
    )


def week_entries(session: Session, employee: Employee, week_start: date) -> WeekEntries:
    """Apply the submission rules to one employee's week.

    Submitted: the employee's view counts. Not submitted: only what managers entered,
    and the shift count from the contract unless a manager set one.
    """
    _require_sunday(week_start)
    next_week = week_start + timedelta(days=7)
    submission = _find_submission(session, employee.id, week_start)
    submitted = submission is not None and submission.submitted_at is not None
    constraints, preferences = _week_rows(session, employee.id, week_start)

    desired = None
    if submission is not None:
        if submitted:
            desired = submission.desired_shifts
        if desired is None:
            desired = submission.manager_desired_shifts

    return WeekEntries(
        constraints=counted_entries(constraints, submitted=submitted),
        absences=approved_absences(
            session,
            employee.id,
            local_time.start_of_day(week_start),
            local_time.start_of_day(next_week),
        ),
        preferences=counted_entries(preferences, submitted=submitted),
        desired_shifts=employee.shifts_per_week if desired is None else desired,
    )
