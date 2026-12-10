"""The job queue, the worker's sleeping, the deadline notices and the inbox."""

import threading
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import worker
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Employee, Job, Notification, PermissionRole
from app.services import jobs
from app.services.messaging import notifications
from app.services.planning import submissions
from tests.test_users_api import log_in, new_client, new_user

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
WEEK = date(2027, 1, 10)
DEADLINE = NOW + timedelta(days=2)
SetNow = Callable[[datetime], None]


@pytest.fixture(autouse=True)
def clock(set_now: SetNow) -> None:
    set_now(NOW)
    jobs.wake.clear()


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """A job kind that records what it was given."""
    seen: list[dict[str, Any]] = []
    monkeypatch.setitem(jobs.HANDLERS, "record", lambda session, payload: seen.append(payload))
    return seen


def add(session: Session, run_at: datetime = NOW, **payload: Any) -> None:
    jobs.enqueue(session, "record", payload, run_at)
    session.commit()


def waiting(session: Session) -> list[Job]:
    session.expire_all()
    return list(session.scalars(select(Job).order_by(Job.id)))


def run_all() -> int:
    count = 0
    while jobs.run_one(get_engine()):
        count += 1
    return count


def test_a_due_job_runs_once_and_is_removed(session: Session, ran: list[dict[str, Any]]) -> None:
    add(session, n=1)

    assert run_all() == 1
    assert ran == [{"n": 1}]
    assert waiting(session) == []


def test_a_later_job_waits_for_its_time(
    session: Session, ran: list[dict[str, Any]], set_now: SetNow
) -> None:
    add(session, NOW + timedelta(hours=1))
    assert run_all() == 0

    set_now(NOW + timedelta(hours=1))
    assert run_all() == 1


def test_a_job_is_gone_if_the_request_that_added_it_is_not_saved(session: Session) -> None:
    jobs.enqueue(session, "record", {}, NOW)
    session.rollback()

    assert waiting(session) == []


def test_a_key_keeps_one_waiting_job(session: Session) -> None:
    jobs.enqueue(session, "record", {"n": 1}, NOW, key="k")
    jobs.enqueue(session, "record", {"n": 2}, NOW + timedelta(hours=1), key="k")
    session.commit()

    [job] = waiting(session)
    assert job.payload == {"n": 2}


def test_a_failing_job_is_retried_later_and_finally_set_aside(
    session: Session, monkeypatch: pytest.MonkeyPatch, set_now: SetNow
) -> None:
    def broken(inner: Session, payload: dict[str, Any]) -> None:
        notifications.notify(inner, [], "never", {})
        inner.execute(text("INSERT INTO signup_day (day) VALUES ('2027-01-01')"))
        raise RuntimeError("boom")

    monkeypatch.setitem(jobs.HANDLERS, "record", broken)
    add(session)
    moment = NOW
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        set_now(moment)
        assert run_all() == 1
        [job] = waiting(session)
        assert job.attempts == attempt
        moment = job.run_at
    assert job.failed_at is not None
    set_now(moment + timedelta(days=1))
    assert run_all() == 0
    # The half-done work of the failed tries was rolled back.
    assert session.execute(text("SELECT count(*) FROM signup_day")).scalar_one() == 0


def test_two_workers_never_run_the_same_job(session: Session, ran: list[dict[str, Any]]) -> None:
    add(session)
    with Session(get_engine()) as other:
        other.scalars(select(Job).with_for_update()).one()  # another worker holds it

        assert run_all() == 0
    assert run_all() == 1


def test_saving_a_new_job_wakes_the_worker(session: Session, ran: list[dict[str, Any]]) -> None:
    jobs.enqueue(session, "record", {}, NOW)
    assert not jobs.wake.is_set()  # not before it is saved
    session.commit()

    assert jobs.wake.is_set()


@pytest.mark.parametrize(
    ("planned", "sleep"),
    [
        (None, worker.SAFETY_CHECK_SECONDS),
        (timedelta(minutes=5), 300),
        (timedelta(days=3), worker.SAFETY_CHECK_SECONDS),
    ],
)
def test_the_worker_sleeps_until_the_next_job(
    session: Session, ran: list[dict[str, Any]], planned: timedelta | None, sleep: float
) -> None:
    if planned is not None:
        add(session, NOW + planned)

    assert worker.seconds_to_sleep() == pytest.approx(sleep)


def test_the_running_worker_picks_up_a_new_job(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = threading.Event()
    monkeypatch.setitem(jobs.HANDLERS, "record", lambda inner, payload: done.set())

    with worker.running():
        add(session)
        assert done.wait(10)


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def dana(session: Session) -> Employee:
    account = new_user(session, "dana", operator_2c=True)
    return session.get_one(Employee, account.employee_id)


def messages(session: Session, person: Employee) -> list[tuple[str, dict[str, Any]]]:
    session.expire_all()
    query = select(Notification).where(Notification.employee_id == person.id)
    return [(n.kind, n.params) for n in session.scalars(query.order_by(Notification.id))]


def set_deadline(session: Session, boss: Employee, deadline: datetime) -> None:
    submissions.set_deadline(session, boss, WEEK, deadline)
    session.commit()


def test_a_new_deadline_is_announced_to_employees(
    session: Session, boss: Employee, dana: Employee
) -> None:
    set_deadline(session, boss, DEADLINE)
    set_deadline(session, boss, DEADLINE)  # unchanged: nothing new

    [(kind, params)] = messages(session, dana)
    assert kind == "deadline_set"
    assert params["week_start"] == "2027-01-10"
    assert messages(session, boss) == []
    [job] = waiting(session)
    assert job.run_at == DEADLINE - timedelta(hours=2)


def test_two_hours_before_managers_hear_who_has_not_sent(
    session: Session, boss: Employee, dana: Employee, set_now: SetNow
) -> None:
    set_deadline(session, boss, DEADLINE)
    set_now(DEADLINE - timedelta(hours=2))

    assert run_all() == 1
    [(kind, params)] = messages(session, boss)
    assert (kind, params["count"]) == ("not_submitted", 1)
    assert params["names"] == [f"{dana.first_name} {dana.last_name}"]


def test_nothing_to_say_when_everyone_sent(
    session: Session, boss: Employee, dana: Employee, set_now: SetNow
) -> None:
    set_deadline(session, boss, DEADLINE)
    submissions.submit_week(session, dana, dana.id, WEEK)
    session.commit()
    set_now(DEADLINE - timedelta(hours=2))

    assert run_all() == 1
    assert messages(session, boss) == []


def test_a_moved_deadline_moves_the_reminder(
    session: Session, boss: Employee, dana: Employee
) -> None:
    set_deadline(session, boss, DEADLINE)
    set_deadline(session, boss, DEADLINE + timedelta(days=1))

    [job] = waiting(session)
    assert job.run_at == DEADLINE + timedelta(days=1) - timedelta(hours=2)
    assert len(messages(session, dana)) == 2


def test_a_deadline_set_in_the_past_announces_nothing(
    session: Session, boss: Employee, dana: Employee
) -> None:
    set_deadline(session, boss, DEADLINE)
    set_deadline(session, boss, NOW - timedelta(hours=1))

    assert waiting(session) == []
    assert len(messages(session, dana)) == 1


def test_a_reminder_that_runs_after_the_deadline_says_nothing(
    session: Session, boss: Employee, dana: Employee, set_now: SetNow
) -> None:
    set_deadline(session, boss, DEADLINE)
    set_now(DEADLINE + timedelta(hours=1))

    assert run_all() == 1
    assert messages(session, boss) == []


def client_for(username: str) -> TestClient:
    client = new_client()
    assert log_in(client, username).status_code == 200
    return client


@pytest.fixture
def as_dana(dana: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with client_for("dana") as client:
        yield client


def test_the_inbox_shows_only_ones_own_messages_newest_first(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient
) -> None:
    for n in range(3):
        notifications.notify(session, [dana.id], "test", {"n": n})
    notifications.notify(session, [boss.id], "test", {"n": 99})
    session.commit()

    first = as_dana.get("/me/notifications", params={"limit": 2}).json()
    assert [m["params"]["n"] for m in first["notifications"]] == [2, 1]
    assert first["unread"] == 3
    rest = as_dana.get(
        "/me/notifications", params={"older_than_id": first["next_older_than_id"]}
    ).json()
    assert [m["params"]["n"] for m in rest["notifications"]] == [0]


def test_reading_marks_up_to_a_message_and_only_ones_own(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient
) -> None:
    notifications.notify(session, [dana.id], "test", {"n": 1})
    notifications.notify(session, [boss.id], "test", {"n": 2})
    session.commit()
    seen = as_dana.get("/me/notifications").json()["notifications"][0]["id"]
    notifications.notify(session, [dana.id], "test", {"n": 3})
    session.commit()

    response = as_dana.post("/me/notifications/read", json={"up_to_id": seen + 100})
    assert response.status_code == 204
    assert as_dana.get("/me/notifications").json()["unread"] == 0
    session.expire_all()
    assert notifications.unread_count(session, boss) == 1
