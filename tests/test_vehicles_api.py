from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, Tool, UserAccount, Vehicle
from app.services import vehicles
from app.services.rostering import shifts
from tests.factories import TOOL_2C
from tests.test_users_api import NEW_SHIFT, NEW_VEHICLE, log_in, new_client, new_user

# NEW_SHIFT runs on 12 January from 08:00 to 16:00. The clock starts before it.
REPORT = datetime(2027, 1, 12, 8, 0, tzinfo=LOCAL_ZONE)
START = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(START)


@pytest.fixture
def boss(session: Session) -> UserAccount:
    return new_user(session, "boss", permission_role=PermissionRole.MANAGER)


def client_for(username: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, username).status_code == 200
        yield client


@pytest.fixture
def office(boss: UserAccount, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_for("boss")


@pytest.fixture
def field(session: Session, office: TestClient) -> Iterator[TestClient]:
    """A client logged in as an employee."""
    new_user(session, "dana")
    yield from client_for("dana")


@pytest.fixture
def car(office: TestClient) -> dict[str, Any]:
    response = office.post("/vehicles", json=NEW_VEHICLE | {"km": 1000})
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def report(client: TestClient, car: dict[str, Any], km: int, **extra: Any) -> Response:
    response: Response = client.post(f"/vehicles/{car['id']}/km", json={"km": km} | extra)
    return response


def listed(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/vehicles").json()["vehicles"]
    return found


def pending(office: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = office.get("/km-updates/pending").json()["readings"]
    return found


def decide(office: TestClient, reading: dict[str, Any], what: str) -> Response:
    url = f"/km-updates/{reading['id']}/{what}?version={reading['version']}"
    response: Response = office.post(url)
    return response


def shift_with(office: TestClient, car: dict[str, Any], day: int = 12) -> dict[str, Any]:
    times = {
        name: NEW_SHIFT[name].replace("-12T", f"-{day}T")
        for name in ("report_at", "takeoff_at", "landing_at", "end_at")
    }
    body = NEW_SHIFT | times | {"vehicles": [{"vehicle_id": car["id"]}]}
    response = office.post("/shifts", json=body)
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def vehicle_on(office: TestClient, shift: dict[str, Any]) -> tuple[int | None, str, int]:
    saved = office.get(f"/shifts/{shift['id']}").json()
    row = saved["vehicles"][0]
    return row["vehicle_id"], row["license_required"], saved["version"]


def test_everyone_sees_the_vehicles(field: TestClient, car: dict[str, Any]) -> None:
    assert listed(field) == [car]
    assert (car["name"], car["km"], car["updated_by"]) == ("D-Max 334", 1000, "boss Levi")


def test_nobody_sees_them_without_logging_in(car: dict[str, Any]) -> None:
    with new_client() as stranger:
        assert stranger.get("/vehicles").status_code == 401
        assert report(stranger, car, 1100).status_code == 401


def test_the_list_comes_in_pages(office: TestClient, car: dict[str, Any]) -> None:
    second = office.post("/vehicles", json=NEW_VEHICLE | {"plate_number": "2", "km": 5}).json()

    first_page = office.get("/vehicles?limit=1").json()

    assert [v["id"] for v in first_page["vehicles"]] == [car["id"]]
    next_page = office.get(f"/vehicles?limit=1&after_id={first_page['next_after_id']}").json()
    assert ([v["id"] for v in next_page["vehicles"]], next_page["next_after_id"]) == (
        [second["id"]],
        None,
    )


@pytest.mark.parametrize(
    "changes",
    [{"name": " "}, {"name": "x" * 101}, {"plate_number": "1" * 21}, {"km": -1}, {"km": 10**8}],
)
def test_bad_vehicle_values_are_refused(office: TestClient, changes: dict[str, Any]) -> None:
    response = office.post("/vehicles", json=NEW_VEHICLE | {"km": 1} | changes)

    assert code(response) == (422, "invalid_input")


def test_two_vehicles_cannot_share_a_plate(office: TestClient, car: dict[str, Any]) -> None:
    response = office.post("/vehicles", json=NEW_VEHICLE | {"km": 1})

    assert code(response) == (409, "plate_taken")


def test_an_employees_reading_waits_for_approval(
    office: TestClient, field: TestClient, car: dict[str, Any]
) -> None:
    response = report(field, car, 1200)

    assert (response.status_code, response.json()["status"]) == (201, "pending")
    assert listed(field)[0]["km"] == 1000
    [waiting] = pending(office)
    assert (waiting["km"], waiting["current_km"], waiting["submitted_by"], waiting["lower"]) == (
        1200,
        1000,
        "dana Levi",
        False,
    )

    assert decide(office, waiting, "approve").status_code == 204

    assert (listed(field)[0]["km"], listed(field)[0]["updated_by"]) == (1200, "dana Levi")
    assert pending(office) == []


def test_a_lower_reading_needs_a_confirmation(
    office: TestClient, field: TestClient, car: dict[str, Any]
) -> None:
    refused = report(field, car, 900)

    assert code(refused) == (409, "lower_reading")
    assert refused.json()["details"] == {"current_km": 1000}
    assert pending(office) == []

    accepted = report(field, car, 900, confirm_lower=True)

    assert (accepted.status_code, accepted.json()["lower"]) == (201, True)
    assert pending(office)[0]["lower"] is True


def test_a_managers_reading_counts_at_once(office: TestClient, car: dict[str, Any]) -> None:
    response = report(office, car, 900)

    assert (response.json()["status"], response.json()["lower"]) == ("approved", True)
    assert listed(office)[0]["km"] == 900


def test_the_latest_reported_reading_counts(
    office: TestClient,
    field: TestClient,
    car: dict[str, Any],
    set_now: Callable[[datetime], None],
) -> None:
    set_now(START + timedelta(hours=1))
    report(field, car, 1100)
    set_now(START + timedelta(hours=2))
    report(field, car, 1200)
    older, newer = pending(office)

    set_now(START + timedelta(hours=3))
    decide(office, newer, "approve")
    set_now(START + timedelta(hours=4))
    decide(office, older, "approve")

    assert listed(office)[0]["km"] == 1200


def test_a_reading_is_decided_once(
    office: TestClient, field: TestClient, car: dict[str, Any]
) -> None:
    report(field, car, 1100)
    [waiting] = pending(office)
    assert decide(office, waiting, "reject").status_code == 204

    assert code(decide(office, waiting, "approve")) == (409, "stale_data")
    assert code(decide(office, waiting | {"version": 2}, "approve")) == (409, "already_decided")
    assert listed(office)[0]["km"] == 1000


def test_a_manager_edits_a_vehicle(office: TestClient, car: dict[str, Any]) -> None:
    shift = shift_with(office, car)
    body = NEW_VEHICLE | {"name": "Hilux", "license_required": "regular", "version": 1}

    response = office.put(f"/vehicles/{car['id']}", json=body)

    assert response.status_code == 200, response.json()
    assert (response.json()["name"], response.json()["version"]) == ("Hilux", 2)
    # The coming shift follows the new license, and its version says it changed.
    assert vehicle_on(office, shift) == (car["id"], "regular", 2)
    assert code(office.put(f"/vehicles/{car['id']}", json=body)) == (409, "stale_data")


def test_a_retired_vehicle_leaves_coming_shifts_only(
    office: TestClient, car: dict[str, Any], set_now: Callable[[datetime], None]
) -> None:
    started = shift_with(office, car, day=12)
    coming = shift_with(office, car, day=14)
    set_now(REPORT + timedelta(hours=1))

    response = office.post(f"/vehicles/{car['id']}/retire?version=1")

    assert response.status_code == 200, response.json()
    assert [s["shift_id"] for s in response.json()["removed_from_shifts"]] == [coming["id"]]
    assert vehicle_on(office, coming) == (None, "c1", 2)
    assert vehicle_on(office, started) == (car["id"], "c1", 1)
    assert listed(office) == []
    assert [v["id"] for v in office.get("/vehicles/retired").json()["vehicles"]] == [car["id"]]
    entry = office.get("/audit-log").json()["entries"][0]
    assert (entry["action"], entry["after"]["removed_from_shift_ids"]) == (
        "vehicle_retired",
        [coming["id"]],
    )


def test_a_retired_vehicle_takes_nothing_new(office: TestClient, car: dict[str, Any]) -> None:
    other = shift_with(office, car)
    office.post(f"/vehicles/{car['id']}/retire?version=1")
    choice = [{"vehicle_id": car["id"]}]

    for response in (
        report(office, car, 1100),
        office.post("/shifts", json=NEW_SHIFT | {"vehicles": choice}),
        office.put(f"/shifts/{other['id']}/vehicles", json={"version": 2, "vehicles": choice}),
    ):
        assert code(response) == (409, "vehicle_retired")


def test_a_started_shift_keeps_its_retired_vehicle(
    office: TestClient,
    car: dict[str, Any],
    shift_car: Vehicle,
    set_now: Callable[[datetime], None],
) -> None:
    shift = shift_with(office, car)
    set_now(REPORT + timedelta(hours=1))
    office.post(f"/vehicles/{car['id']}/retire?version=1")
    both = [{"vehicle_id": car["id"]}, {"vehicle_id": shift_car.id}]

    response = office.put(f"/shifts/{shift['id']}/vehicles", json={"version": 1, "vehicles": both})

    assert response.status_code == 200, response.json()


def test_a_restored_vehicle_can_be_used_again(office: TestClient, car: dict[str, Any]) -> None:
    office.post(f"/vehicles/{car['id']}/retire?version=1")

    assert office.post(f"/vehicles/{car['id']}/restore?version=2").status_code == 204

    assert [v["id"] for v in listed(office)] == [car["id"]]
    assert report(office, car, 1100).status_code == 201
    actions = [e["action"] for e in office.get("/audit-log").json()["entries"]]
    assert "vehicle_restored" in actions


def test_retiring_waits_for_a_shift_being_saved(
    session: Session, boss: UserAccount, car: dict[str, Any]
) -> None:
    manager = session.get_one(Employee, boss.employee_id)
    chosen = session.get_one(Vehicle, car["id"])
    shifts.create_shift(  # not committed yet
        session,
        manager,
        location="base",
        report_at=REPORT,
        takeoff_at=REPORT,
        landing_at=REPORT + timedelta(hours=1),
        end_at=REPORT + timedelta(hours=1),
        tool=session.get_one(Tool, TOOL_2C),
        operators=1,
        technicians=1,
        vehicles=[chosen],
    )

    def retire() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            vehicles.retire(
                other,
                other.get_one(Employee, manager.id),
                other.get_one(Vehicle, car["id"]),
                version=1,
            )

    # Without waiting, it would miss the new shift and leave the vehicle on it.
    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(retire).result()
