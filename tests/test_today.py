"""Today on the home screen: today's shifts with who is on them, and today's office work."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.local_time import LOCAL_ZONE
from app.models import Employee
from tests.approvals import approve_all_through_the_api
from tests.test_office import TUESDAY, client_for, crew, duty_body, put_person  # noqa: F401
from tests.test_users_api import NEW_SHIFT

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK = "2027-01-10"


@pytest.fixture(autouse=True)
def morning(set_now: Callable[[datetime], None]) -> None:
    set_now(TUESDAY.replace(hour=7))  # before the day's first shift reports


@pytest.fixture
def boss(crew: dict[str, Employee]) -> Iterator[TestClient]:  # noqa: F811
    yield from client_for("boss")


def shift_at(boss: TestClient, report: datetime, hours: int = 8, **fields: Any) -> dict[str, Any]:
    times = {
        "report_at": report,
        "takeoff_at": report + timedelta(hours=1),
        "landing_at": report + timedelta(hours=hours - 2),
        "end_at": report + timedelta(hours=hours),
    }
    body = NEW_SHIFT | {name: moment.isoformat() for name, moment in times.items()} | fields
    response = boss.post("/shifts", json=body)
    assert response.status_code == 201, response.json()
    made: dict[str, Any] = response.json()
    return made


def put_on(boss: TestClient, shift: dict[str, Any], person: Employee) -> None:
    slot = next(p for p in shift["positions"] if p["job_role"] == "operator" and p["position"] == 2)
    response = boss.post(
        f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
        json={"employee_id": person.id},
    )
    assert response.status_code in (200, 201), response.json()


@pytest.fixture
def day(boss: TestClient, crew: dict[str, Employee]) -> dict[str, Any]:  # noqa: F811
    """Tuesday: a morning shift with Dana, a night shift into Wednesday, and an office post
    with Noa. Monday's night shift, which ends on Tuesday morning, belongs to Monday.
    """
    morning_shift = shift_at(boss, TUESDAY.replace(hour=8))
    put_on(boss, morning_shift, crew["dana"])
    night = shift_at(boss, TUESDAY.replace(hour=22), location="night-site")
    shift_at(boss, TUESDAY - timedelta(hours=2), location="monday-night")
    duty = boss.post("/office-duties", json=duty_body(headcount=2)).json()
    assert put_person(boss, duty, crew, "noa").status_code == 201
    return {"morning": morning_shift, "night": night, "duty": duty}


def today_of(client: TestClient) -> dict[str, Any]:
    response = client.get("/today")
    assert response.status_code == 200, response.json()
    found: dict[str, Any] = response.json()
    return found


def people_on(shift: dict[str, Any]) -> list[str]:
    return [p["person"]["first_name"] for p in shift["positions"] if p["person"]]


def test_a_manager_sees_todays_shifts_and_office_work(
    boss: TestClient, day: dict[str, Any]
) -> None:
    found = today_of(boss)

    assert found["day"] == "2027-01-12"
    # By report time; the night shift is today's, Monday's night shift is not.
    assert [s["id"] for s in found["shifts"]] == [day["morning"]["id"], day["night"]["id"]]
    assert people_on(found["shifts"][0]) == ["dana"]
    [office] = found["office"]
    assert (office["job_role"], office["headcount"]) == ("operator", 2)
    assert office["people"] == ["noa Levi"]
    start = datetime.fromisoformat(office["start_at"]).astimezone(LOCAL_ZONE)
    end = datetime.fromisoformat(office["end_at"]).astimezone(LOCAL_ZONE)
    assert (start.hour, end.hour) == (9, 18)


def test_a_worker_sees_nothing_before_the_week_is_published(
    day: dict[str, Any],
    crew: dict[str, Employee],  # noqa: F811
) -> None:
    for client in client_for("dana"):
        assert today_of(client) == {
            "day": "2027-01-12",
            "published": False,
            "shifts": [],
            "office": [],
        }


def test_a_worker_sees_today_once_the_week_is_published(
    boss: TestClient,
    day: dict[str, Any],
    crew: dict[str, Employee],  # noqa: F811
) -> None:
    approve_all_through_the_api(boss, WEEK)
    assert boss.post(f"/weeks/{WEEK}/publish").status_code == 200

    for client in client_for("tal"):
        found = today_of(client)

    assert found["published"] is True
    assert [s["id"] for s in found["shifts"]] == [day["morning"]["id"], day["night"]["id"]]
    assert people_on(found["shifts"][0]) == ["dana"]
    assert [o["people"] for o in found["office"]] == [["noa Levi"]]


def test_a_day_without_anything_is_empty(boss: TestClient) -> None:
    found = today_of(boss)

    assert (found["shifts"], found["office"]) == ([], [])
