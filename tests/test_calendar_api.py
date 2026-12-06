from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, UserAccount
from tests.test_users_api import log_in, new_client, new_user

# The clock (set_now) starts on Monday 28 December 2026 at 12:00. Everything below is later.
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)
VACATION = datetime(2027, 3, 1, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


def client_for(username: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, username).status_code == 200
        yield client


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client logged in as a general manager, "boss"."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    yield from client_for("boss")


@pytest.fixture
def field(session: Session, office: TestClient) -> Iterator[TestClient]:
    """A client logged in as an employee, "dana"."""
    new_user(session, "dana")
    yield from client_for("dana")


@pytest.fixture
def other(session: Session, office: TestClient) -> Iterator[TestClient]:
    """A second employee, "noa"."""
    new_user(session, "noa")
    yield from client_for("noa")


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def stamp(moment: datetime) -> str:
    return moment.isoformat()


def event_body(start: datetime = VACATION, hours: int = 2, **extra: Any) -> dict[str, Any]:
    return {
        "title": "Safety briefing",
        "start_at": stamp(start),
        "end_at": stamp(start + timedelta(hours=hours)),
    } | extra


def absence_body(start: datetime = VACATION, days: int = 3, **extra: Any) -> dict[str, Any]:
    return {
        "start_at": stamp(start),
        "end_at": stamp(start + timedelta(days=days)),
        "reason": "vacation",
    } | extra


def created(response: Response) -> dict[str, Any]:
    assert response.status_code == 201, response.json()
    body: dict[str, Any] = response.json()
    return body


def employee_id(session: Session, username: str) -> int:
    account = session.query(UserAccount).filter_by(username=username).one()
    assert account.employee_id is not None
    return account.employee_id


def upcoming(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/calendar/upcoming", params=params)
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def month(client: TestClient) -> dict[str, Any]:
    response = client.get("/calendar", params={"from_day": "2027-03-01", "to_day": "2027-03-31"})
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def pending(office: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = office.get("/absences/pending").json()["absences"]
    return found


# Events


def test_everyone_sees_the_events(office: TestClient, field: TestClient) -> None:
    event = created(office.post("/calendar/events", json=event_body(description="Hangar 2")))

    for client in (office, field):
        assert [row["id"] for row in month(client)["events"]] == [event["id"]]
        entry = upcoming(client)["entries"][0]
        assert (entry["kind"], entry["title"], entry["description"]) == (
            "event",
            "Safety briefing",
            "Hangar 2",
        )
    # Times come back in Israel time.
    assert event["start_at"] == "2027-03-01T08:00:00+02:00"


def test_nobody_sees_the_calendar_without_logging_in(migrated_database: str) -> None:
    with new_client() as client:
        assert code(client.get("/calendar/upcoming")) == (401, "not_logged_in")


def test_a_manager_edits_and_deletes_an_event(office: TestClient) -> None:
    event = created(office.post("/calendar/events", json=event_body()))

    changed = office.put(
        f"/calendar/events/{event['id']}",
        json=event_body(title="Briefing moved", version=event["version"]),
    )
    assert changed.status_code == 200
    assert changed.json()["title"] == "Briefing moved"
    # A change based on the old copy is refused.
    stale = office.put(f"/calendar/events/{event['id']}", json=event_body(version=event["version"]))
    assert code(stale) == (409, "stale_data")

    url = f"/calendar/events/{event['id']}?version={changed.json()['version']}"
    assert office.delete(url).status_code == 204
    assert upcoming(office)["entries"] == []
    assert code(office.delete(url)) == (404, "not_found")


def test_a_worker_cannot_manage_events(office: TestClient, field: TestClient) -> None:
    event = created(office.post("/calendar/events", json=event_body()))
    url = f"/calendar/events/{event['id']}"

    assert code(field.post("/calendar/events", json=event_body())) == (403, "not_a_manager")
    assert code(field.put(url, json=event_body(version=event["version"]))) == (
        403,
        "not_a_manager",
    )
    assert code(field.delete(f"{url}?version={event['version']}")) == (403, "not_a_manager")


@pytest.mark.parametrize(
    "changes",
    [
        {"title": " "},
        {"title": "x" * 101},
        {"description": "x" * 1001},
        {"end_at": stamp(VACATION - timedelta(hours=1))},
        {"start_at": "2027-03-01T08:00:00"},  # no time zone
        {"colour": "red"},  # unknown field
    ],
)
def test_bad_event_values_are_refused(office: TestClient, changes: dict[str, Any]) -> None:
    assert code(office.post("/calendar/events", json=event_body() | changes)) == (
        422,
        "invalid_input",
    )


def test_an_event_may_cross_midnight(office: TestClient) -> None:
    night = datetime(2027, 3, 1, 22, 0, tzinfo=LOCAL_ZONE)
    event = created(office.post("/calendar/events", json=event_body(start=night, hours=4)))

    second = office.get("/calendar", params={"from_day": "2027-03-02", "to_day": "2027-03-02"})
    assert [row["id"] for row in second.json()["events"]] == [event["id"]]


# Absences


def test_a_workers_request_waits_for_a_manager(
    session: Session, office: TestClient, field: TestClient
) -> None:
    absence = created(field.post("/absences", json=absence_body(details="Trip abroad")))

    assert absence["status"] == "pending"
    assert absence["employee_id"] == employee_id(session, "dana")
    assert [row["id"] for row in pending(office)] == [absence["id"]]

    url = f"/absences/{absence['id']}/approve?version={absence['version']}"
    assert office.post(url).status_code == 204
    assert pending(office) == []
    assert upcoming(field)["entries"][0]["status"] == "approved"
    # Decided once only.
    fresh = upcoming(office)["entries"][0]
    again = office.post(f"/absences/{absence['id']}/reject?version={fresh['version']}")
    assert code(again) == (409, "already_decided")


def test_a_decision_on_an_old_copy_is_refused(office: TestClient, field: TestClient) -> None:
    absence = created(field.post("/absences", json=absence_body()))
    url = f"/absences/{absence['id']}/reject?version={absence['version'] + 1}"
    assert code(office.post(url)) == (409, "stale_data")


def test_a_managers_entry_is_approved_at_once(session: Session, office: TestClient) -> None:
    new_user(session, "dana")
    dana = employee_id(session, "dana")
    # A manager may also record an absence that already started.
    absence = created(
        office.post("/absences", json=absence_body(start=NOW - timedelta(days=1), employee_id=dana))
    )
    assert (absence["status"], absence["employee_id"]) == ("approved", dana)


def test_decisions_are_logged_without_the_reason(office: TestClient, field: TestClient) -> None:
    absence = created(field.post("/absences", json=absence_body(reason="medical treatment")))
    office.post(f"/absences/{absence['id']}/reject?version={absence['version']}")

    entries = office.get("/audit-log").json()["entries"]
    assert entries[0]["action"] == "absence_rejected"
    assert "medical treatment" not in str(entries)


def test_a_worker_sees_only_their_own_absences(
    office: TestClient, field: TestClient, other: TestClient
) -> None:
    mine = created(field.post("/absences", json=absence_body()))
    theirs = created(other.post("/absences", json=absence_body(reason="wedding")))

    for view in ([row for row in upcoming(field)["entries"]], month(field)["absences"]):
        assert [row["id"] for row in view] == [mine["id"]]
    # Managers see everyone's.
    assert {row["id"] for row in month(office)["absences"]} == {mine["id"], theirs["id"]}


def test_a_worker_cannot_touch_someone_elses_absence(
    session: Session, field: TestClient, other: TestClient
) -> None:
    theirs = created(other.post("/absences", json=absence_body()))
    noa = employee_id(session, "noa")

    # The same answer as for an absence that does not exist.
    assert code(field.delete(f"/absences/{theirs['id']}?version={theirs['version']}")) == (
        404,
        "not_found",
    )
    assert code(field.post("/absences", json=absence_body(employee_id=noa))) == (404, "not_found")
    assert code(field.get("/absences/pending")) == (403, "not_a_manager")
    url = f"/absences/{theirs['id']}/approve?version={theirs['version']}"
    assert code(field.post(url)) == (403, "not_a_manager")


def test_a_worker_cancels_before_the_start_only(
    field: TestClient, set_now: Callable[[datetime], None]
) -> None:
    first = created(field.post("/absences", json=absence_body()))
    assert field.delete(f"/absences/{first['id']}?version={first['version']}").status_code == 204
    assert upcoming(field)["entries"] == []

    second = created(field.post("/absences", json=absence_body()))
    set_now(VACATION + timedelta(hours=1))
    url = f"/absences/{second['id']}?version={second['version']}"
    assert code(field.delete(url)) == (409, "absence_started")


def test_a_manager_cancels_any_absence(office: TestClient, field: TestClient) -> None:
    absence = created(field.post("/absences", json=absence_body()))
    url = f"/absences/{absence['id']}?version={absence['version']}"
    assert office.delete(url).status_code == 204
    assert office.get("/audit-log").json()["entries"][0]["action"] == "absence_cancelled"


def test_a_worker_cannot_request_the_past(field: TestClient) -> None:
    started = absence_body(start=NOW - timedelta(hours=1))
    assert code(field.post("/absences", json=started)) == (409, "absence_started")


def test_no_absence_for_a_deactivated_employee(session: Session, office: TestClient) -> None:
    new_user(session, "dana")
    boss = employee_id(session, "boss")
    dana = session.get_one(Employee, employee_id(session, "dana"))
    dana.deactivated_at = NOW
    dana.deactivated_by_id = boss
    session.commit()
    response = office.post("/absences", json=absence_body(employee_id=dana.id))
    assert code(response) == (404, "not_found")


@pytest.mark.parametrize(
    "changes",
    [{"reason": ""}, {"reason": "x" * 101}, {"details": "x" * 501}, {"status": "approved"}],
)
def test_bad_absence_values_are_refused(field: TestClient, changes: dict[str, Any]) -> None:
    assert code(field.post("/absences", json=absence_body() | changes)) == (422, "invalid_input")


def test_an_absence_over_the_clock_change(field: TestClient) -> None:
    # Israel moves its clocks forward on Friday 26 March 2027.
    start = datetime(2027, 3, 25, 20, 0, tzinfo=LOCAL_ZONE)
    absence = created(field.post("/absences", json=absence_body(start=start, days=2)))
    assert absence["start_at"].endswith("+02:00")
    assert absence["end_at"].endswith("+03:00")


# The two lists


def test_the_upcoming_list_is_sorted_and_skips_what_ended(
    office: TestClient, field: TestClient, set_now: Callable[[datetime], None]
) -> None:
    soon = NOW + timedelta(days=1)
    over = created(office.post("/calendar/events", json=event_body(start=soon, hours=1)))
    later = created(office.post("/calendar/events", json=event_body(start=VACATION)))
    absence = created(field.post("/absences", json=absence_body(start=VACATION)))
    middle = created(office.post("/calendar/events", json=event_body(start=soon, hours=48)))

    set_now(soon + timedelta(hours=2))
    found = [(row["kind"], row["id"]) for row in upcoming(field)["entries"]]
    # At the same start, events come before absences.
    assert over["id"] not in [entry_id for kind, entry_id in found if kind == "event"]
    assert found == [("event", middle["id"]), ("event", later["id"]), ("absence", absence["id"])]


def test_the_upcoming_list_comes_in_pages(office: TestClient, field: TestClient) -> None:
    for day in range(3):
        start = VACATION + timedelta(days=day)
        office.post("/calendar/events", json=event_body(start=start))
        field.post("/absences", json=absence_body(start=start, days=1))
    everything = [(row["kind"], row["id"]) for row in upcoming(field)["entries"]]

    seen: list[tuple[str, int]] = []
    after = None
    while True:
        page = upcoming(field, limit=4, **({} if after is None else {"after": after}))
        seen += [(row["kind"], row["id"]) for row in page["entries"]]
        after = page["next_after"]
        if after is None:
            break
    assert seen == everything
    assert len(seen) == 6


@pytest.mark.parametrize(
    "after", ["nonsense", "trip.1.0", "event.x.0", "event.1.999999999999999999999"]
)
def test_a_bad_place_is_refused(field: TestClient, after: str) -> None:
    response = field.get("/calendar/upcoming", params={"after": after})
    assert code(response) == (422, "invalid_cursor")


@pytest.mark.parametrize(
    ("from_day", "to_day"), [("2027-03-02", "2027-03-01"), ("2027-01-01", "2027-03-04")]
)
def test_a_bad_range_is_refused(field: TestClient, from_day: str, to_day: str) -> None:
    response = field.get("/calendar", params={"from_day": from_day, "to_day": to_day})
    assert code(response) == (422, "invalid_period")


def test_pending_requests_come_in_pages(office: TestClient, field: TestClient) -> None:
    made = [
        created(field.post("/absences", json=absence_body(start=VACATION + timedelta(days=d))))
        for d in range(3)
    ]
    first = office.get("/absences/pending", params={"limit": 2}).json()
    rest = office.get(
        "/absences/pending", params={"limit": 2, "after_id": first["next_after_id"]}
    ).json()
    assert [row["id"] for row in first["absences"] + rest["absences"]] == [
        row["id"] for row in made
    ]
    assert rest["next_after_id"] is None
