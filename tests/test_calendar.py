from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Absence, ApprovalStatus, CalendarEvent, Employee, PermissionRole
from app.services import calendar
from app.services.people.approvals import AlreadyDecidedError
from app.services.people.permissions import NotAManagerError, NotOwnerError
from app.services.planning import submissions
from app.services.planning.open_days import OpenDays, open_days
from tests.factories import make_employee

# "Now" is Monday 28 December 2026 (see the set_now fixture).
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)
WEEK = date(2027, 1, 3)
# A vacation far beyond the two weeks open for weekly entries.
VACATION = datetime(2027, 3, 1, 8, 0, tzinfo=LOCAL_ZONE)


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def worker(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "worker@example.com")


@pytest.fixture
def colleague(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "colleague@example.com", is_shift_manager=True)


@pytest.fixture
def manager(session: Session, set_now: Callable[[datetime], None]) -> Employee:
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


def request(
    session: Session,
    actor: Employee,
    owner: Employee,
    start: datetime = VACATION,
    length: timedelta = timedelta(days=3),
) -> Absence:
    return calendar.add_absence(
        session,
        actor,
        employee_id=owner.id,
        start_at=start,
        end_at=start + length,
        reason="vacation",
    )


def add_event(session: Session, actor: Employee, title: str = "briefing") -> CalendarEvent:
    return calendar.add_event(
        session, actor, title=title, start_at=VACATION, end_at=VACATION + timedelta(hours=1)
    )


@pytest.fixture
def absence(session: Session, worker: Employee) -> Absence:
    absence = request(session, worker, worker)
    session.commit()
    return absence


@pytest.fixture
def event(session: Session, manager: Employee) -> CalendarEvent:
    event = add_event(session, manager)
    session.commit()
    return event


def test_manager_adds_changes_and_deletes_an_event(
    session: Session, manager: Employee, event: CalendarEvent
) -> None:
    calendar.update_event(
        session,
        manager,
        event,
        title="moved",
        start_at=event.start_at + timedelta(days=1),
        end_at=event.end_at + timedelta(days=1),
        description="room 2",
    )
    assert (event.title, event.description) == ("moved", "room 2")

    calendar.delete_event(session, manager, event)
    assert session.query(CalendarEvent).count() == 0


def test_worker_cannot_manage_events(
    session: Session, worker: Employee, event: CalendarEvent
) -> None:
    with pytest.raises(NotAManagerError):
        add_event(session, worker)
    with pytest.raises(NotAManagerError):
        calendar.update_event(
            session,
            worker,
            event,
            title="x",
            start_at=event.start_at,
            end_at=event.end_at,
            description=None,
        )
    with pytest.raises(NotAManagerError):
        calendar.delete_event(session, worker, event)

    assert session.query(CalendarEvent).one().title == "briefing"


def test_workers_request_waits_for_approval(absence: Absence) -> None:
    assert absence.status == ApprovalStatus.PENDING
    assert absence.decided_by_id is None


def test_managers_entry_is_approved_at_once(
    session: Session, manager: Employee, worker: Employee
) -> None:
    absence = request(session, manager, worker, start=NOW - timedelta(days=1))

    assert (absence.status, absence.decided_by_id) == (ApprovalStatus.APPROVED, manager.id)


def test_worker_cannot_request_the_past(session: Session, worker: Employee) -> None:
    with pytest.raises(calendar.AbsenceStartedError):
        request(session, worker, worker, start=NOW)


@pytest.mark.parametrize("decide", [calendar.approve_absence, calendar.reject_absence])
def test_only_a_manager_decides(
    session: Session,
    worker: Employee,
    absence: Absence,
    decide: Callable[[Session, Employee, Absence], None],
) -> None:
    with pytest.raises(NotAManagerError):
        decide(session, worker, absence)

    assert absence.status == ApprovalStatus.PENDING


def test_a_decision_is_final(session: Session, manager: Employee, absence: Absence) -> None:
    calendar.reject_absence(session, manager, absence)

    with pytest.raises(AlreadyDecidedError):
        calendar.approve_absence(session, manager, absence)


def test_colleague_cannot_request_or_cancel_for_someone_else(
    session: Session, worker: Employee, colleague: Employee, absence: Absence
) -> None:
    with pytest.raises(NotOwnerError):
        request(session, colleague, worker)
    with pytest.raises(NotOwnerError):
        calendar.cancel_absence(session, colleague, absence)


@pytest.mark.parametrize("approved", [True, False])
def test_worker_cancels_a_future_absence(
    session: Session, worker: Employee, manager: Employee, absence: Absence, approved: bool
) -> None:
    if approved:
        calendar.approve_absence(session, manager, absence)

    calendar.cancel_absence(session, worker, absence)

    assert session.query(Absence).count() == 0


def test_only_a_manager_cancels_a_started_absence(
    session: Session,
    worker: Employee,
    manager: Employee,
    absence: Absence,
    set_now: Callable[[datetime], None],
) -> None:
    set_now(VACATION + timedelta(hours=1))

    with pytest.raises(calendar.AbsenceStartedError):
        calendar.cancel_absence(session, worker, absence)
    calendar.cancel_absence(session, manager, absence)


@pytest.mark.parametrize("submitted", [True, False])
def test_only_an_approved_absence_counts_for_the_week(
    session: Session, worker: Employee, manager: Employee, submitted: bool
) -> None:
    # Monday and Tuesday of the coming week.
    absence = request(
        session,
        worker,
        worker,
        start=datetime(2027, 1, 4, 0, 0, tzinfo=LOCAL_ZONE),
        length=timedelta(days=2),
    )
    if submitted:
        submissions.submit_week(session, worker, worker.id, WEEK)
    assert submissions.week_entries(session, worker, WEEK).absences == []

    calendar.approve_absence(session, manager, absence)

    entries = submissions.week_entries(session, worker, WEEK)
    assert entries.absences == [absence]
    assert open_days(WEEK, [*entries.constraints, *entries.absences]) == OpenDays(3, 2)


def test_rejected_absence_does_not_count(
    session: Session, worker: Employee, manager: Employee, absence: Absence
) -> None:
    calendar.reject_absence(session, manager, absence)

    found = calendar.approved_absences(session, [worker.id], VACATION, VACATION + timedelta(days=1))

    assert found == []


def test_who_sees_what(
    session: Session,
    worker: Employee,
    colleague: Employee,
    manager: Employee,
    absence: Absence,
    event: CalendarEvent,
) -> None:
    others = request(session, colleague, colleague)
    period = (VACATION - timedelta(days=1), VACATION + timedelta(days=7))

    seen_by_worker = calendar.view_calendar(session, worker, *period)
    seen_by_manager = calendar.view_calendar(session, manager, *period)

    assert seen_by_worker.events == seen_by_manager.events == [event]
    assert seen_by_worker.absences == [absence]
    assert seen_by_manager.absences == [absence, others]


def test_view_leaves_out_other_periods(
    session: Session, manager: Employee, absence: Absence, event: CalendarEvent
) -> None:
    view = calendar.view_calendar(session, manager, NOW, NOW + timedelta(days=7))

    assert (view.events, view.absences) == ([], [])


def test_times_need_a_time_zone(session: Session, worker: Employee, manager: Employee) -> None:
    naive = VACATION.replace(tzinfo=None)

    with pytest.raises(calendar.InvalidPeriodError):
        request(session, worker, worker, start=naive)
    with pytest.raises(calendar.InvalidPeriodError):
        calendar.add_event(
            session, manager, title="x", start_at=naive, end_at=naive + timedelta(hours=1)
        )


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("calendar_event SET title = ' '", "title_not_blank"),
        ("calendar_event SET end_at = start_at", "ck_calendar_event_ends_after_start"),
        ("calendar_event SET created_by_id = 999", "fk_calendar_event_created_by_id"),
        ("absence SET reason = ' '", "reason_not_blank"),
        ("absence SET end_at = start_at", "ck_absence_ends_after_start"),
        ("absence SET status = 'approved'", "decision_matches_status"),
        ("absence SET decided_by_id = employee_id", "decision_matches_status"),
        ("absence SET status = 'x'", "ck_absence_"),
        ("absence SET employee_id = 999", "fk_absence_employee_id"),
    ],
)
def test_database_rejects_bad_data(
    session: Session, absence: Absence, event: CalendarEvent, change: str, rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE {change}"))


def test_stale_event_update_is_rejected(session: Session, event: CalendarEvent) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(CalendarEvent, event.id)
        second_copy = second.get_one(CalendarEvent, event.id)

        first_copy.title = "first"
        first.commit()

        second_copy.title = "second"
        with pytest.raises(StaleDataError):
            second.commit()


def test_two_managers_cannot_decide_at_once(
    session: Session, manager: Employee, absence: Absence
) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(Absence, absence.id)
        second_copy = second.get_one(Absence, absence.id)

        calendar.approve_absence(first, manager, first_copy)
        first.commit()

        with pytest.raises(StaleDataError):
            calendar.reject_absence(second, manager, second_copy)
