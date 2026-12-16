"""Which changes tell whom (spec: messages)."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, Notification, PermissionRole, ShiftDemand, VehicleLicense
from app.services import calendar, vehicles
from app.services.people import accounts
from app.services.planning import publication, scheduling
from app.services.rostering import assignments, shift_changes, shifts
from tests.approvals import approve_all
from tests.factories import TOOL_2C
from tests.test_missions import make_shift, slot_of
from tests.test_users_api import new_user

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
SUNDAY = datetime(2027, 1, 10, 8, 0, tzinfo=LOCAL_ZONE)
WEEK = SUNDAY.date()
REASON = "wedding-in-the-family"
SetNow = Callable[[datetime], None]


@pytest.fixture(autouse=True)
def clock(set_now: SetNow) -> None:
    set_now(NOW)


def person(session: Session, name: str, **fields: Any) -> Employee:
    account = new_user(session, name, **({"operator_2c": True} | fields))
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def boss(session: Session) -> Employee:
    return person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )


@pytest.fixture
def dana(session: Session) -> Employee:
    return person(session, "dana", is_shift_manager=True)


@pytest.fixture
def noa(session: Session) -> Employee:
    return person(session, "noa")


# Everyone gets "the week is out" on the first publication (tests/test_publish_notice.py);
# these tests are about the notices of a change, so that one is left out.
ABOUT_A_CHANGE = Notification.kind != "week_published"


def inbox(session: Session, who: Employee) -> list[str]:
    session.flush()
    query = select(Notification.kind).where(Notification.employee_id == who.id, ABOUT_A_CHANGE)
    return list(session.scalars(query.order_by(Notification.id)))


def values(session: Session, who: Employee) -> list[dict[str, Any]]:
    query = select(Notification.params).where(Notification.employee_id == who.id, ABOUT_A_CHANGE)
    return list(session.scalars(query.order_by(Notification.id)))


def clear(session: Session) -> None:
    for message in session.scalars(select(Notification)):
        session.delete(message)
    session.flush()


def staffed(session: Session, boss: Employee, *people: Employee) -> ShiftDemand:
    shift = make_shift(session, boss, TOOL_2C, SUNDAY)
    for position, who in enumerate(people, start=1):
        assignments.assign(session, boss, slot_of(shift, position=position), who)
    session.commit()
    return shift


def test_a_sign_up_tells_the_managers(session: Session, boss: Employee) -> None:
    accounts.sign_up(
        session,
        first_name="New",
        last_name="Person",
        work_email="n@example.com",
        username="newperson",
        password="Correct-horse",
    )

    assert inbox(session, boss) == ["signup_requested"]
    assert values(session, boss) == [{"name": "New Person"}]


def test_an_absence_request_and_its_answer_never_carry_the_reason(
    session: Session, boss: Employee, dana: Employee
) -> None:
    absence = calendar.add_absence(
        session,
        dana,
        employee_id=dana.id,
        start_at=SUNDAY,
        end_at=SUNDAY + timedelta(days=1),
        reason=REASON,
        details=REASON,
    )
    calendar.approve_absence(session, boss, absence)
    calendar.cancel_absence(session, dana, absence)

    assert inbox(session, boss) == ["absence_requested", "absence_withdrawn"]
    assert inbox(session, dana) == ["absence_approved"]
    assert REASON not in str(values(session, boss) + values(session, dana))


def test_a_manager_entering_and_removing_an_absence_tells_the_worker(
    session: Session, boss: Employee, dana: Employee
) -> None:
    absence = calendar.add_absence(
        session,
        boss,
        employee_id=dana.id,
        start_at=SUNDAY,
        end_at=SUNDAY + timedelta(days=1),
        reason=REASON,
    )
    calendar.cancel_absence(session, boss, absence)

    assert inbox(session, dana) == ["absence_approved", "absence_cancelled"]
    assert inbox(session, boss) == []


def test_events_tell_everyone_but_whoever_made_them(
    session: Session, boss: Employee, dana: Employee
) -> None:
    event = calendar.add_event(
        session, boss, title="drill", start_at=SUNDAY, end_at=SUNDAY + timedelta(hours=1)
    )
    calendar.update_event(
        session,
        boss,
        event,
        title="drill",
        start_at=SUNDAY,
        end_at=SUNDAY + timedelta(hours=2),
        description=None,
    )
    calendar.delete_event(session, boss, event)

    assert inbox(session, dana) == ["event_added", "event_changed", "event_removed"]
    assert inbox(session, boss) == []


def test_a_lower_reading_tells_the_managers(
    session: Session, boss: Employee, dana: Employee
) -> None:
    car = vehicles.create_vehicle(
        session, boss, name="van", plate_number="1", license_required=VehicleLicense.REGULAR, km=500
    )
    vehicles.submit_km(session, dana, car.id, 600)
    assert inbox(session, boss) == []

    vehicles.submit_km(session, dana, car.id, 400, confirm_lower=True)

    assert inbox(session, boss) == ["km_lower"]


def test_before_publication_roster_changes_are_silent(
    session: Session, boss: Employee, dana: Employee
) -> None:
    staffed(session, boss, dana)

    assert inbox(session, dana) == []


def test_after_publication_both_the_removed_and_the_remaining_are_told(
    session: Session, boss: Employee, dana: Employee, noa: Employee
) -> None:
    shift = staffed(session, boss, dana, noa)
    approve_all(session, boss, WEEK)
    publication.publish_week(session, boss, WEEK)
    [leaving] = [a for a in assignments.upcoming_assignments(session, dana.id)]

    assignments.unassign(session, boss, leaving)

    assert inbox(session, dana) == ["roster_changed"]
    assert inbox(session, noa) == ["roster_changed"]
    # A second change before anyone read leaves one message, not two.
    assignments.assign(session, boss, slot_of(shift), dana)
    assert inbox(session, noa) == ["roster_changed"]


def test_a_run_after_publication_tells_those_it_placed(
    session: Session, boss: Employee, dana: Employee
) -> None:
    make_shift(session, boss, TOOL_2C, SUNDAY)
    approve_all(session, boss, WEEK)
    publication.publish_week(session, boss, WEEK)

    scheduling.run_week(session, boss, WEEK, seed=1)

    assert inbox(session, dana) == ["roster_changed"]


def test_cancelling_tells_each_worker_how_late_it_was(
    session: Session, boss: Employee, dana: Employee, set_now: SetNow
) -> None:
    shift = staffed(session, boss, dana)
    set_now(SUNDAY - timedelta(hours=18))

    shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.CANCELLED, "סיבה")

    assert inbox(session, dana) == ["shift_cancelled"]
    assert values(session, dana)[0]["notice_minutes"] == 18 * 60


def test_changed_hours_tell_the_people_on_the_shift(
    session: Session, boss: Employee, dana: Employee, noa: Employee
) -> None:
    shift = staffed(session, boss, dana)
    details = shift_changes.Details(
        tool=shift.tool,
        location=shift.location,
        report_at=shift.report_at,
        takeoff_at=shift.takeoff_at,
        landing_at=shift.landing_at,
        end_at=shift.end_at + timedelta(hours=1),
        operators=2,
        technicians=2,
    )
    clear(session)

    shift_changes.change_shift(session, boss, shift, details)

    assert inbox(session, dana) == ["shift_times_changed"]
    assert inbox(session, noa) == []
