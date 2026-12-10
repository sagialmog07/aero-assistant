"""The "my constraints" requests: an employee's week, constraints and preferred days."""

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, UserAccount
from app.services import calendar
from app.services.planning import submissions
from tests.test_users_api import log_in, new_client, new_user

# "Now" is Monday 28 December 2026 (the set_now fixture): these two weeks are open.
WEEK = date(2027, 1, 3)
NEXT_WEEK = date(2027, 1, 10)
START = datetime(2027, 1, 4, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")


@pytest.fixture
def aviv_account(session: Session) -> UserAccount:
    return new_user(session, "aviv")


@pytest.fixture
def aviv(session: Session, aviv_account: UserAccount) -> Employee:
    return session.get_one(Employee, aviv_account.employee_id)


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def noa(session: Session) -> Employee:
    account = new_user(session, "noa", is_shift_manager=True)  # no manager permission
    return session.get_one(Employee, account.employee_id)


def client_for(username: str) -> TestClient:
    client = new_client()
    assert log_in(client, username).status_code == 200
    return client


@pytest.fixture
def mine(https: None, aviv_account: UserAccount) -> Iterator[TestClient]:
    with client_for("aviv") as client:
        yield client


@pytest.fixture
def office(https: None, boss: Employee) -> Iterator[TestClient]:
    with client_for("boss") as client:
        yield client


@pytest.fixture
def other(https: None, noa: Employee) -> Iterator[TestClient]:
    with client_for("noa") as client:
        yield client


def constraint_body(**overrides: Any) -> dict[str, Any]:
    body = {
        "start_at": START.isoformat(),
        "end_at": (START + timedelta(hours=10)).isoformat(),
        "reason": "wedding",
        "details": "a good friend's wedding",
    }
    return body | overrides


def add(client: TestClient, **overrides: Any) -> dict[str, Any]:
    response = client.post("/constraints", json=constraint_body(**overrides))
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def week(client: TestClient, week_start: date = WEEK) -> dict[str, Any]:
    response = client.get(f"/me/weeks/{week_start}")
    assert response.status_code == 200, response.json()
    found: dict[str, Any] = response.json()
    return found


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


# My week


def test_an_employee_adds_a_constraint_and_sees_it_in_their_week(
    mine: TestClient, aviv: Employee
) -> None:
    created = add(mine)

    shown = week(mine)
    assert shown["constraints"] == [created]
    assert created["employee_id"] == aviv.id
    assert (created["reason"], created["set_by_manager"]) == ("wedding", False)
    assert datetime.fromisoformat(created["start_at"]) == START
    assert created["start_at"].endswith("+02:00")  # shown in Israel time
    assert (shown["editable"], shown["submitted"], shown["deadline"]) == (True, False, None)


def test_a_week_must_start_on_sunday(mine: TestClient) -> None:
    assert code(mine.get("/me/weeks/2027-01-04")) == (422, "not_a_week_start")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/me/weeks/2027-01-03"),
        ("POST", "/constraints"),
        ("PUT", "/constraints/1"),
        ("DELETE", "/constraints/1?version=1"),
        ("POST", "/preferences"),
    ],
)
def test_needs_a_login(https: None, migrated_database: str, method: str, path: str) -> None:
    with new_client() as anonymous:
        assert anonymous.request(method, path, json={}).status_code == 401


def test_approved_absences_show_in_the_week_read_only(
    session: Session, mine: TestClient, aviv: Employee, boss: Employee
) -> None:
    calendar.add_absence(
        session,
        boss,  # a manager's entry is approved at once
        employee_id=aviv.id,
        start_at=START,
        end_at=START + timedelta(days=2),
        reason="vacation",
    )
    calendar.add_absence(  # still waiting for approval: not shown
        session,
        aviv,
        employee_id=aviv.id,
        start_at=START + timedelta(days=3),
        end_at=START + timedelta(days=4),
        reason="course",
    )
    session.commit()

    [absence] = week(mine)["absences"]

    assert absence["reason"] == "vacation"


# Privacy


def test_nobody_else_sees_an_employees_week_or_constraints(
    mine: TestClient, other: TestClient, aviv: Employee
) -> None:
    created = add(mine)
    url = f"/constraints/{created['id']}"
    body = constraint_body(version=created["version"])

    refusals = [
        other.get(f"/employees/{aviv.id}/weeks/{WEEK}"),
        other.put(url, json=body),
        other.delete(url, params={"version": created["version"]}),
        other.post("/constraints", json=constraint_body(employee_id=aviv.id)),
    ]

    # The same answer as for something that does not exist, and never the reason.
    missing = other.put("/constraints/999999", json=body)
    assert [code(r) for r in refusals] == [(404, "not_found")] * 4 == [code(missing)] * 4
    assert all("wedding" not in r.text for r in refusals)
    assert week(mine)["constraints"] == [created]
    assert week(other)["constraints"] == []


def test_an_unknown_employee_is_not_found(office: TestClient) -> None:
    assert code(office.get(f"/employees/999999/weeks/{WEEK}")) == (404, "not_found")
    response = office.post("/constraints", json=constraint_body(employee_id=999999))
    assert code(response) == (404, "not_found")


# Managers


def test_a_manager_sees_and_enters_an_employees_constraints(
    office: TestClient, mine: TestClient, aviv: Employee
) -> None:
    own = add(mine)

    entered = add(office, employee_id=aviv.id, reason="training", start_at=START.isoformat())

    assert (entered["employee_id"], entered["set_by_manager"]) == (aviv.id, True)
    managers_view = office.get(f"/employees/{aviv.id}/weeks/{WEEK}").json()
    assert {c["id"] for c in managers_view["constraints"]} == {own["id"], entered["id"]}
    assert {c["id"] for c in week(mine)["constraints"]} == {own["id"], entered["id"]}


def test_an_owner_changing_a_managers_entry_keeps_it_for_the_manager(
    office: TestClient, mine: TestClient, aviv: Employee
) -> None:
    entered = add(office, employee_id=aviv.id)

    response = mine.put(
        f"/constraints/{entered['id']}",
        json=constraint_body(reason="family", version=entered["version"]),
    )

    changed = response.json()
    assert response.status_code == 200
    assert changed["id"] != entered["id"]  # a new row
    assert [c["reason"] for c in week(mine)["constraints"]] == ["family"]
    managers_view = office.get(f"/employees/{aviv.id}/weeks/{WEEK}").json()
    assert sorted((c["reason"], c["replaced_by_owner"]) for c in managers_view["constraints"]) == [
        ("family", False),
        ("wedding", True),
    ]
    # The replaced entry is gone for the owner.
    old = mine.put(f"/constraints/{entered['id']}", json=constraint_body(version=2))
    assert code(old) == (404, "not_found")


def test_a_manager_may_edit_after_the_deadline(
    session: Session, office: TestClient, mine: TestClient, aviv: Employee, boss: Employee
) -> None:
    created = add(mine)
    submissions.set_deadline(session, boss, WEEK, datetime(2026, 12, 28, 11, 0, tzinfo=LOCAL_ZONE))
    session.commit()

    late = mine.post("/constraints", json=constraint_body())
    by_manager = office.put(
        f"/constraints/{created['id']}",
        json=constraint_body(reason="moved", version=created["version"]),
    )

    assert code(late) == (403, "deadline_passed")
    assert by_manager.status_code == 200
    shown = week(mine)
    assert shown["editable"] is False
    assert datetime.fromisoformat(shown["deadline"]) == datetime(
        2026, 12, 28, 11, 0, tzinfo=LOCAL_ZONE
    )
    assert office.get(f"/employees/{aviv.id}/weeks/{WEEK}").json()["editable"] is True


@pytest.mark.parametrize(
    "start",
    [
        datetime(2026, 12, 29, 8, 0, tzinfo=LOCAL_ZONE),  # this week
        datetime(2027, 1, 17, 8, 0, tzinfo=LOCAL_ZONE),  # three weeks ahead
    ],
)
def test_only_the_next_two_weeks_are_open(mine: TestClient, start: datetime) -> None:
    body = constraint_body(
        start_at=start.isoformat(), end_at=(start + timedelta(hours=2)).isoformat()
    )

    assert code(mine.post("/constraints", json=body)) == (403, "week_not_open")


# Saving over someone else's change


def test_an_old_copy_cannot_overwrite_a_newer_change(mine: TestClient, office: TestClient) -> None:
    created = add(mine)
    office.put(
        f"/constraints/{created['id']}",
        json=constraint_body(reason="manager", version=created["version"]),
    )

    stale_change = mine.put(
        f"/constraints/{created['id']}", json=constraint_body(version=created["version"])
    )
    stale_delete = mine.delete(
        f"/constraints/{created['id']}", params={"version": created["version"]}
    )

    assert code(stale_change) == code(stale_delete) == (409, "stale_data")


def test_deleting_needs_the_version(mine: TestClient) -> None:
    created = add(mine)

    assert mine.delete(f"/constraints/{created['id']}").status_code == 422

    response = mine.delete(f"/constraints/{created['id']}", params={"version": created["version"]})
    assert response.status_code == 204
    assert week(mine)["constraints"] == []


# What may be sent


@pytest.mark.parametrize(
    "overrides",
    [
        {"reason": "x" * 101},
        {"reason": "   "},
        {"details": "x" * 501},
        {"start_at": "2027-01-04T08:00:00"},  # no time zone
        {"end_at": START.isoformat()},  # ends when it starts
        {"unknown": 1},
    ],
)
def test_bad_constraints_are_refused(mine: TestClient, overrides: dict[str, Any]) -> None:
    response = mine.post("/constraints", json=constraint_body(**overrides))

    assert code(response) == (422, "invalid_input")


def test_the_longest_allowed_texts_are_accepted(mine: TestClient) -> None:
    add(mine, reason="x" * 100, details="y" * 500)


# Times


def test_a_constraint_over_midnight(mine: TestClient) -> None:
    night = datetime(2027, 1, 4, 22, 0, tzinfo=LOCAL_ZONE)
    created = add(mine, start_at=night.isoformat(), end_at=(night + timedelta(hours=8)).isoformat())

    assert datetime.fromisoformat(created["end_at"]) == datetime(
        2027, 1, 5, 6, 0, tzinfo=LOCAL_ZONE
    )
    assert week(mine)["constraints"] == [created]


def test_a_constraint_over_the_end_of_the_week_shows_in_both_weeks(mine: TestClient) -> None:
    saturday_night = datetime(2027, 1, 9, 22, 0, tzinfo=LOCAL_ZONE)
    created = add(
        mine,
        start_at=saturday_night.isoformat(),
        end_at=(saturday_night + timedelta(hours=8)).isoformat(),
    )

    assert week(mine, WEEK)["constraints"] == [created]
    assert week(mine, NEXT_WEEK)["constraints"] == [created]


def test_a_constraint_on_the_night_the_clocks_move_forward(
    mine: TestClient, set_now: Callable[[datetime], None]
) -> None:
    # Israel moves to summer time on Friday 26 March 2027 at 02:00.
    set_now(datetime(2027, 3, 15, 12, 0, tzinfo=LOCAL_ZONE))
    start = datetime(2027, 3, 25, 22, 0, tzinfo=LOCAL_ZONE)
    end = datetime(2027, 3, 26, 6, 0, tzinfo=LOCAL_ZONE)

    created = add(mine, start_at=start.isoformat(), end_at=end.isoformat())

    stored_start = datetime.fromisoformat(created["start_at"])
    stored_end = datetime.fromisoformat(created["end_at"])
    assert stored_end - stored_start == timedelta(hours=7)  # one hour is skipped
    assert (created["start_at"][-6:], created["end_at"][-6:]) == ("+02:00", "+03:00")
    assert week(mine, date(2027, 3, 21))["constraints"] == [created]


def test_a_constraint_on_the_night_the_clocks_move_back(
    mine: TestClient, set_now: Callable[[datetime], None]
) -> None:
    # Israel returns to winter time on Sunday 31 October 2027 at 02:00.
    set_now(datetime(2027, 10, 18, 12, 0, tzinfo=LOCAL_ZONE))
    start = datetime(2027, 10, 30, 22, 0, tzinfo=LOCAL_ZONE)
    end = datetime(2027, 10, 31, 6, 0, tzinfo=LOCAL_ZONE)

    created = add(mine, start_at=start.isoformat(), end_at=end.isoformat())

    duration = datetime.fromisoformat(created["end_at"]) - datetime.fromisoformat(
        created["start_at"]
    )
    assert duration == timedelta(hours=9)  # one hour happens twice
    # Saturday night belongs to the week of 24 October; the early hours of Sunday to the next.
    assert week(mine, date(2027, 10, 24))["constraints"] == [created]
    assert week(mine, date(2027, 10, 31))["constraints"] == [created]


# Preferred days


def test_preferred_days_are_added_changed_and_deleted(mine: TestClient) -> None:
    response = mine.post("/preferences", json={"day": "2027-01-05", "note": "morning please"})
    created = response.json()
    assert response.status_code == 201
    assert (created["day"], created["note"]) == ("2027-01-05", "morning please")

    changed = mine.put(
        f"/preferences/{created['id']}",
        json={"day": "2027-01-06", "note": None, "version": created["version"]},
    ).json()
    assert week(mine)["preferences"] == [changed]

    mine.delete(f"/preferences/{changed['id']}", params={"version": changed["version"]})
    assert week(mine)["preferences"] == []


def test_one_preference_per_day(mine: TestClient) -> None:
    mine.post("/preferences", json={"day": "2027-01-05"})

    again = mine.post("/preferences", json={"day": "2027-01-05"})

    assert code(again) == (409, "day_already_preferred")


def test_an_owner_deleting_a_managers_preference_hides_it_only_for_them(
    office: TestClient, mine: TestClient, aviv: Employee
) -> None:
    entered = office.post("/preferences", json={"day": "2027-01-05", "employee_id": aviv.id}).json()

    mine.delete(f"/preferences/{entered['id']}", params={"version": entered["version"]})

    assert week(mine)["preferences"] == []
    [kept] = office.get(f"/employees/{aviv.id}/weeks/{WEEK}").json()["preferences"]
    assert (kept["id"], kept["replaced_by_owner"]) == (entered["id"], True)


def test_a_note_is_limited(mine: TestClient) -> None:
    response = mine.post("/preferences", json={"day": "2027-01-05", "note": "x" * 201})

    assert code(response) == (422, "invalid_input")


def test_another_employees_preference_is_not_found(
    mine: TestClient, other: TestClient, aviv: Employee
) -> None:
    created = mine.post("/preferences", json={"day": "2027-01-05"}).json()

    response = other.put(
        f"/preferences/{created['id']}", json={"day": "2027-01-06", "version": created["version"]}
    )

    assert code(response) == (404, "not_found")
    assert (
        other.post("/preferences", json={"day": "2027-01-05", "employee_id": aviv.id}).json()[
            "code"
        ]
        == "not_found"
    )


# Desired shift count


def test_an_employee_may_ask_for_more_than_their_contract_up_to_seven(
    mine: TestClient, aviv: Employee
) -> None:
    assert aviv.shifts_per_week == 4

    shown = mine.put(f"/me/weeks/{WEEK}/desired-shifts", json={"count": 7, "version": None}).json()

    assert (shown["desired_shifts"], shown["contract_shifts"]) == (7, 4)
    too_many = mine.put(
        f"/me/weeks/{WEEK}/desired-shifts",
        json={"count": 8, "version": shown["submission_version"]},
    )
    assert code(too_many) == (422, "too_many_shifts")


def test_a_manager_sets_a_count_up_to_the_contract(
    office: TestClient, mine: TestClient, aviv: Employee
) -> None:
    url = f"/employees/{aviv.id}/weeks/{WEEK}/desired-shifts"

    above = office.put(url, json={"count": 5, "version": None})
    shown = office.put(url, json={"count": 2, "version": None}).json()

    assert code(above) == (422, "too_many_shifts")
    assert (shown["manager_desired_shifts"], shown["desired_shifts"]) == (2, None)
    assert week(mine)["manager_desired_shifts"] == 2


def test_nobody_else_sets_an_employees_count(other: TestClient, aviv: Employee) -> None:
    response = other.put(
        f"/employees/{aviv.id}/weeks/{WEEK}/desired-shifts", json={"count": 1, "version": None}
    )

    assert code(response) == (404, "not_found")


@pytest.mark.parametrize("count", [-1, "three"])
def test_a_count_must_be_a_whole_number(mine: TestClient, count: object) -> None:
    response = mine.put(f"/me/weeks/{WEEK}/desired-shifts", json={"count": count, "version": None})

    assert code(response) == (422, "invalid_input")


def test_the_database_limits_an_employees_count(session: Session, aviv: Employee) -> None:
    with pytest.raises(IntegrityError, match="desired_shifts_at_most_7"):
        session.execute(
            text(
                "INSERT INTO weekly_submission (employee_id, week_start, desired_shifts, version) "
                f"VALUES ({aviv.id}, '{WEEK}', 8, 1)"
            )
        )


# "Send"


def test_send_marks_the_week_and_editing_stays_open(mine: TestClient) -> None:
    response = mine.post(f"/me/weeks/{WEEK}/submit")

    assert (response.status_code, response.json()["submitted"]) == (200, True)
    add(mine)  # still editable until the deadline
    assert week(mine)["submitted"] is True


def test_send_is_refused_after_the_deadline(
    session: Session, mine: TestClient, boss: Employee
) -> None:
    submissions.set_deadline(session, boss, WEEK, datetime(2026, 12, 28, 11, 0, tzinfo=LOCAL_ZONE))
    session.commit()

    assert code(mine.post(f"/me/weeks/{WEEK}/submit")) == (403, "deadline_passed")


def test_send_only_for_an_open_week(mine: TestClient) -> None:
    assert code(mine.post("/me/weeks/2027-01-17/submit")) == (403, "week_not_open")
    assert code(mine.post("/me/weeks/2027-01-05/submit")) == (422, "not_a_week_start")


# The deadline


def test_a_manager_sets_and_moves_the_deadline(office: TestClient, mine: TestClient) -> None:
    first = office.put(
        f"/weeks/{WEEK}/deadline", json={"edit_deadline": "2027-01-01T12:00:00Z", "version": None}
    )
    moved = office.put(
        f"/weeks/{WEEK}/deadline",
        json={"edit_deadline": "2027-01-02T20:00:00+02:00", "version": first.json()["version"]},
    )

    assert first.status_code == moved.status_code == 200
    assert first.json()["edit_deadline"] == "2027-01-01T14:00:00+02:00"  # shown in Israel time
    assert datetime.fromisoformat(week(mine)["deadline"]) == datetime(
        2027, 1, 2, 20, 0, tzinfo=LOCAL_ZONE
    )


def test_moving_the_deadline_earlier_closes_the_week(office: TestClient, mine: TestClient) -> None:
    closed = office.put(
        f"/weeks/{WEEK}/deadline",
        json={"edit_deadline": "2026-12-28T11:00:00+02:00", "version": None},
    ).json()

    assert code(mine.post("/constraints", json=constraint_body())) == (403, "deadline_passed")

    office.put(
        f"/weeks/{WEEK}/deadline",
        json={"edit_deadline": "2027-01-01T12:00:00+02:00", "version": closed["version"]},
    )
    add(mine)  # open again


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (
            f"/weeks/{WEEK}/deadline",
            {"edit_deadline": "2027-01-01T12:00:00", "version": None},
        ),  # no time zone
        (
            "/weeks/2027-01-04/deadline",
            {"edit_deadline": "2027-01-01T12:00:00+02:00", "version": None},
        ),
    ],
)
def test_a_bad_deadline_is_refused(office: TestClient, path: str, body: dict[str, Any]) -> None:
    assert office.put(path, json=body).status_code == 422


# The manager's view of the week


def test_the_manager_sees_who_submitted_their_counts_and_open_days(
    session: Session,
    office: TestClient,
    mine: TestClient,
    aviv: Employee,
    noa: Employee,
    boss: Employee,
) -> None:
    # Aviv: busy all Monday and Friday, asks for 5, and sends.
    monday = datetime(2027, 1, 4, 0, 0, tzinfo=LOCAL_ZONE)
    friday = datetime(2027, 1, 8, 9, 0, tzinfo=LOCAL_ZONE)
    add(mine, start_at=monday.isoformat(), end_at=(monday + timedelta(hours=24)).isoformat())
    add(mine, start_at=friday.isoformat(), end_at=(friday + timedelta(hours=2)).isoformat())
    mine.put(f"/me/weeks/{WEEK}/desired-shifts", json={"count": 5, "version": None})
    mine.post(f"/me/weeks/{WEEK}/submit")
    office.put(
        f"/weeks/{WEEK}/deadline",
        json={"edit_deadline": "2027-01-01T12:00:00+02:00", "version": None},
    )

    status = office.get(f"/weeks/{WEEK}/status").json()

    # The general manager is not expected to submit.
    assert (status["submitted_count"], status["expected_count"]) == (1, 2)
    assert datetime.fromisoformat(status["deadline"]) == datetime(
        2027, 1, 1, 12, 0, tzinfo=LOCAL_ZONE
    )
    by_name = {row["first_name"]: row for row in status["employees"]}
    assert set(by_name) == {"aviv", "noa"}
    assert by_name["aviv"]["submitted"] is True
    assert by_name["aviv"]["desired_shifts"] == 5
    assert by_name["aviv"]["open_days"] == {"weekdays": 4, "weekend": 1}
    # Noa sent nothing: available all week, with the contract's count.
    assert by_name["noa"]["submitted"] is False
    assert by_name["noa"]["desired_shifts"] == noa.shifts_per_week
    assert by_name["noa"]["open_days"] == {"weekdays": 5, "weekend": 2}
    assert "wedding" not in str(status)  # no reasons on this screen


def test_a_non_submitters_own_entries_do_not_count_in_the_view(
    office: TestClient, mine: TestClient
) -> None:
    monday = datetime(2027, 1, 4, 0, 0, tzinfo=LOCAL_ZONE)
    add(mine, start_at=monday.isoformat(), end_at=(monday + timedelta(hours=24)).isoformat())
    mine.put(f"/me/weeks/{WEEK}/desired-shifts", json={"count": 1, "version": None})

    [aviv_row] = [
        row
        for row in office.get(f"/weeks/{WEEK}/status").json()["employees"]
        if row["first_name"] == "aviv"
    ]

    # Not sent, so treated as available all week with the contract's count.
    assert aviv_row["open_days"] == {"weekdays": 5, "weekend": 2}
    assert aviv_row["desired_shifts"] == 4


def test_the_status_needs_a_sunday(office: TestClient) -> None:
    assert code(office.get("/weeks/2027-01-04/status")) == (422, "not_a_week_start")
