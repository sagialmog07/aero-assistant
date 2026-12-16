"""The nightly cleanup: two years of records, 400 days of unused logins."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import worker
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import (
    Absence,
    Aircraft,
    Assignment,
    AuditEntry,
    Employee,
    EmployeeConstraint,
    Job,
    JobRole,
    JointMission,
    Notification,
    OfficeAssignment,
    OfficeDuty,
    PermissionRole,
    PriorityKind,
    RosterPublication,
    RosterPublicationVersion,
    SchedulePriority,
    ScheduleRun,
    ShiftDemand,
    Sortie,
    UserSession,
    WeekDeadline,
    WeeklySubmission,
)
from app.services import calendar, cleanup, jobs
from app.services.messaging import notifications
from app.services.people import sessions
from app.services.planning import priorities, publication, scheduling, submissions
from app.services.rostering import assignments, missions, office, shifts
from tests.approvals import approve_all
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_missions import make_shift, slot_of
from tests.test_users_api import new_user

THEN = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
SUNDAY = datetime(2027, 1, 10, 8, 0, tzinfo=LOCAL_ZONE)
WEEK = SUNDAY.date()
LATER = THEN.replace(year=2030)
SetNow = Callable[[datetime], None]

RECORDS = [
    OfficeAssignment,
    OfficeDuty,
    Sortie,
    ShiftDemand,
    Assignment,
    JointMission,
    SchedulePriority,
    ScheduleRun,
    RosterPublication,
    RosterPublicationVersion,
    WeekDeadline,
    WeeklySubmission,
    Absence,
    EmployeeConstraint,
]


def count(session: Session, model: Any) -> int:
    session.expire_all()
    return session.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture
def history(session: Session, set_now: SetNow) -> Employee:
    """A week of records of every kind."""
    set_now(THEN)
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    boss = session.get_one(Employee, account.employee_id)
    worker_account = new_user(session, "dana", operator_2c=True, is_shift_manager=True)
    dana = session.get_one(Employee, worker_account.employee_id)
    first = make_shift(session, boss, TOOL_2C, SUNDAY)
    second = make_shift(session, boss, TOOL_3B, SUNDAY)
    missions.link_shifts(session, boss, first, second)
    assignments.assign(session, boss, slot_of(first), dana)
    # An aircraft stays (a department record); its flights go with their shift.
    aircraft = Aircraft(tool_id=TOOL_2C, tail_number="4X-OLD")
    session.add(aircraft)
    session.flush()
    session.add(
        Sortie(
            shift_demand_id=first.id,
            aircraft_id=aircraft.id,
            operator_id=dana.id,
            takeoff_at=first.takeoff_at,
            landing_at=first.takeoff_at + timedelta(hours=2),
            payload_type="p",
            payload_serial="1",
            gcs_serial="2",
            antenna_type="MR",
            antenna_serial="3",
            created_by_id=dana.id,
        )
    )
    # Office work on the Saturday, when nothing else is planned.
    saturday = SUNDAY + timedelta(days=6)
    duty = office.create_duty(
        session,
        boss,
        office.Details(
            JobRole.OPERATOR, 1, "P1", saturday.replace(hour=9), saturday.replace(hour=18)
        ),
    )
    office.assign(session, boss, duty, dana)
    cancelled = make_shift(session, boss, TOOL_2C, SUNDAY + timedelta(days=2))
    assignments.assign(session, boss, slot_of(cancelled), dana)
    shifts.cancel_shift(session, boss, cancelled, shifts.CancelLabel.CANCELLED, "סיבה")
    submissions.set_deadline(session, boss, WEEK, THEN + timedelta(days=1))
    submissions.submit_week(session, dana, dana.id, WEEK)
    priorities.add(session, boss, WEEK, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)
    on_first = PriorityKind.PERSON_ON_SHIFT
    priorities.add(session, boss, WEEK, on_first, employee_id=dana.id, shift_id=first.id)
    scheduling.run_week(session, boss, WEEK, seed=1)
    approve_all(session, boss, WEEK)
    publication.publish_week(session, boss, WEEK)
    calendar.add_absence(
        session,
        boss,
        employee_id=dana.id,
        start_at=SUNDAY + timedelta(days=4),
        end_at=SUNDAY + timedelta(days=5),
        reason="trip",
    )
    session.add(
        EmployeeConstraint(
            employee_id=dana.id,
            start_at=SUNDAY,
            end_at=SUNDAY + timedelta(hours=2),
            reason="doctor",
            last_edited_by_id=dana.id,
        )
    )
    sessions.create_session(session, worker_account.id, "browser")
    session.commit()
    return boss


def clean(session: Session) -> dict[str, int]:
    removed = cleanup.remove_old_data(session)
    session.commit()
    return removed


def test_records_younger_than_two_years_stay(
    session: Session, history: Employee, set_now: SetNow
) -> None:
    before = {model: count(session, model) for model in RECORDS}
    assert all(before.values()), before
    set_now(SUNDAY.replace(year=2029) - timedelta(days=1))

    removed = clean(session)

    assert {model: count(session, model) for model in RECORDS} == before
    assert removed["shifts"] == 0


def test_older_records_are_removed_and_people_stay(
    session: Session, history: Employee, set_now: SetNow
) -> None:
    people = count(session, Employee)
    set_now(LATER)

    clean(session)

    assert {model.__name__: count(session, model) for model in RECORDS} == {
        model.__name__: 0 for model in RECORDS
    }
    assert count(session, Employee) == people
    assert count(session, Aircraft) == 1


def test_audit_rows_are_removed_only_when_two_years_old_by_the_databases_clock(
    session: Session, history: Employee, set_now: SetNow
) -> None:
    recent = count(session, AuditEntry)
    session.execute(
        text(
            "INSERT INTO audit_log (at, action, subject_type) "
            "VALUES (now() - interval '2 years 1 day', 'old', 'x')"
        )
    )
    session.commit()
    set_now(LATER)  # the app's clock alone must not remove recent audit rows

    assert clean(session)["audit rows"] == 1
    assert count(session, AuditEntry) == recent


def test_logins_unused_for_400_days_and_old_messages_go(
    session: Session, history: Employee, set_now: SetNow
) -> None:
    notifications.notify(session, [history.id], "test", {})
    session.execute(text("UPDATE notification SET created_at = '2027-01-04'"))
    session.commit()
    set_now(THEN + timedelta(days=399))
    clean(session)
    assert count(session, UserSession) == 1
    assert count(session, Notification) > 0

    set_now(LATER)
    clean(session)

    assert count(session, UserSession) == 0
    assert count(session, Notification) == 0


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2028, 2, 29, 3, tzinfo=LOCAL_ZONE), datetime(2026, 2, 28, 3, tzinfo=LOCAL_ZONE)),
        (datetime(2027, 6, 1, 3, tzinfo=LOCAL_ZONE), datetime(2025, 6, 1, 3, tzinfo=LOCAL_ZONE)),
    ],
)
def test_two_years_back(moment: datetime, expected: datetime) -> None:
    assert cleanup.two_years_before(moment) == expected


def test_one_cleanup_is_queued_for_the_coming_night_and_runs(
    session: Session, set_now: SetNow
) -> None:
    set_now(THEN)
    jobs.wake.clear()
    worker.plan_recurring()
    worker.plan_recurring()

    [job] = session.scalars(select(Job)).all()
    assert job.run_at == datetime(2027, 1, 5, 3, 0, tzinfo=LOCAL_ZONE)
    assert not jobs.wake.is_set()  # or the worker would wake itself for ever
    set_now(job.run_at)
    assert jobs.run_one(get_engine())
    worker.plan_recurring()
    session.expire_all()
    [following] = session.scalars(select(Job)).all()
    assert following.run_at == datetime(2027, 1, 6, 3, 0, tzinfo=LOCAL_ZONE)
