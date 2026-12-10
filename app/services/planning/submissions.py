"""Weekly submission: deadlines, "send", and what counts for each employee.

Functions that change data flush but do not commit.
"""

from collections.abc import Sequence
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
from app.models.submission import MAX_DESIRED_SHIFTS
from app.services import audit
from app.services.calendar import approved_absences
from app.services.messaging.deadline_notices import deadline_changed
from app.services.people.permissions import NotOwnerError, require_manager, require_owner_or_manager
from app.services.planning.constraints import counted_entries
from app.services.planning.open_days import OpenDays, open_days
from app.services.planning.weeks import (
    DeadlinePassedError,
    WeekNotOpenError,
    find_deadline,
    require_open_weeks,
)


class TooManyShiftsError(Exception):
    """An employee asks for 0 to 7 shifts; a manager sets 0 up to the worker's contract,
    which is 0 for a general manager.
    """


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


def contract_of(employee: Employee) -> int:
    """The shifts a week expected of this person. None of a general manager, whom a run
    places only where a weekly priority names them (D19), so this is also their number for
    every week. The number stored on
    their record is kept, and counts again if the permission is removed.
    """
    return 0 if employee.permission_role == PermissionRole.MANAGER else employee.shifts_per_week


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
        deadline_changed(session, week_start, edit_deadline)
    return deadline


def find_submission(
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
    submission = find_submission(session, employee_id, week_start)
    if submission is None:
        submission = WeeklySubmission(employee_id=employee_id, week_start=week_start)
        session.add(submission)
    return submission


def set_desired_shifts(
    session: Session, actor: Employee, employee_id: int, week_start: date, count: int
) -> WeeklySubmission:
    """How many shifts the week should have.

    The employee may ask for more than their contract, up to one a day, and the manager
    decides. A manager enters a number for a worker who did not submit, and may not go
    above that worker's contract. So nobody can give a general manager shifts (D19).
    """
    require_owner_or_manager(actor, employee_id)
    _require_sunday(week_start)
    require_open_weeks(session, actor, [week_start])
    by_manager = actor.permission_role == PermissionRole.MANAGER
    # Checked here, because a database constraint cannot compare two tables.
    limit = (
        contract_of(session.get_one(Employee, employee_id)) if by_manager else MAX_DESIRED_SHIFTS
    )
    if not 0 <= count <= limit:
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
    desired_shifts: int | None  # the employee's own number
    manager_desired_shifts: int | None
    contract_shifts: int
    general_manager: bool  # of the week's owner: they have no shift number (D19)
    submission_version: int | None  # empty until something is saved for the week


def _week_rows(
    session: Session, employee_ids: Sequence[int], week_start: date
) -> tuple[list[EmployeeConstraint], list[DayPreference]]:
    """These employees' constraint and preference rows in the week, before any submission
    rule.
    """
    next_week = week_start + timedelta(days=7)
    constraints = session.scalars(
        select(EmployeeConstraint)
        .where(
            EmployeeConstraint.employee_id.in_(employee_ids),
            EmployeeConstraint.start_at < local_time.start_of_day(next_week),
            EmployeeConstraint.end_at > local_time.start_of_day(week_start),
        )
        .order_by(EmployeeConstraint.start_at, EmployeeConstraint.id)
    )
    preferences = session.scalars(
        select(DayPreference)
        .where(
            DayPreference.employee_id.in_(employee_ids),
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
    constraints, preferences = _week_rows(session, [employee_id], week_start)
    if viewer.permission_role != PermissionRole.MANAGER:
        constraints = [row for row in constraints if not row.replaced_by_owner]
        preferences = [row for row in preferences if not row.replaced_by_owner]
    submission = find_submission(session, employee_id, week_start)
    deadline = find_deadline(session, week_start)
    try:
        require_open_weeks(session, viewer, [week_start])
        editable = True
    except (WeekNotOpenError, DeadlinePassedError):
        editable = False
    owner = session.get_one(Employee, employee_id)
    return WeekView(
        constraints=constraints,
        preferences=preferences,
        absences=approved_absences(
            session,
            [employee_id],
            local_time.start_of_day(week_start),
            local_time.start_of_day(week_start + timedelta(days=7)),
        ),
        submitted=submission is not None and submission.submitted_at is not None,
        deadline=None if deadline is None else deadline.edit_deadline,
        editable=editable,
        desired_shifts=None if submission is None else submission.desired_shifts,
        manager_desired_shifts=None if submission is None else submission.manager_desired_shifts,
        contract_shifts=contract_of(owner),
        general_manager=owner.permission_role == PermissionRole.MANAGER,
        submission_version=None if submission is None else submission.version,
    )


@dataclass(frozen=True)
class EmployeeWeekStatus:
    employee: Employee
    submitted: bool
    desired_shifts: int  # what the scheduler will use
    open_days: OpenDays


@dataclass(frozen=True)
class WeekOverview:
    """The manager's screen for a week: "submitted 11/12", and each person's week."""

    deadline: datetime | None
    deadline_version: int | None
    employees: list[EmployeeWeekStatus]


def week_overview(session: Session, manager: Employee, week_start: date) -> WeekOverview:
    """For general managers. Covers the people expected to submit (see `submission_status`)."""
    require_manager(manager)
    _require_sunday(week_start)
    status = submission_status(session, week_start)
    sent = {employee.id for employee in status.submitted}
    people = sorted(
        [*status.submitted, *status.missing],
        key=lambda employee: (employee.first_name, employee.last_name, employee.id),
    )
    entries_of = week_entries_for(session, people, week_start)
    rows = []
    for employee in people:
        entries = entries_of[employee.id]
        rows.append(
            EmployeeWeekStatus(
                employee=employee,
                submitted=employee.id in sent,
                desired_shifts=entries.desired_shifts,
                open_days=open_days(week_start, [*entries.constraints, *entries.absences]),
            )
        )
    deadline = find_deadline(session, week_start)
    return WeekOverview(
        deadline=None if deadline is None else deadline.edit_deadline,
        deadline_version=None if deadline is None else deadline.version,
        employees=rows,
    )


def week_entries(session: Session, employee: Employee, week_start: date) -> WeekEntries:
    """`week_entries_for` one employee."""
    return week_entries_for(session, [employee], week_start)[employee.id]


def week_entries_for(
    session: Session, employees: Sequence[Employee], week_start: date
) -> dict[int, WeekEntries]:
    """Apply the submission rules to each employee's week. Keyed by employee id.

    Submitted: the employee's view counts. Not submitted: only what managers entered,
    and the shift count from the contract (`contract_of`) unless a manager set one.
    A general manager's count is always 0, whatever is stored (D19).

    Everyone's rows are read together, so the number of queries does not grow with the
    number of employees.
    """
    _require_sunday(week_start)
    next_week = week_start + timedelta(days=7)
    ids = [employee.id for employee in employees]
    submissions = {
        row.employee_id: row
        for row in session.scalars(
            select(WeeklySubmission).where(
                WeeklySubmission.employee_id.in_(ids),
                WeeklySubmission.week_start == week_start,
            )
        )
    }
    constraints, preferences = _week_rows(session, ids, week_start)
    absences = approved_absences(
        session,
        ids,
        local_time.start_of_day(week_start),
        local_time.start_of_day(next_week),
    )

    result = {}
    for employee in employees:
        submission = submissions.get(employee.id)
        submitted = submission is not None and submission.submitted_at is not None
        desired = None
        if submission is not None and employee.permission_role != PermissionRole.MANAGER:
            if submitted:
                desired = submission.desired_shifts
            if desired is None:
                desired = submission.manager_desired_shifts
        result[employee.id] = WeekEntries(
            constraints=counted_entries(
                [row for row in constraints if row.employee_id == employee.id],
                submitted=submitted,
            ),
            absences=[row for row in absences if row.employee_id == employee.id],
            preferences=counted_entries(
                [row for row in preferences if row.employee_id == employee.id],
                submitted=submitted,
            ),
            desired_shifts=contract_of(employee) if desired is None else desired,
        )
    return result
