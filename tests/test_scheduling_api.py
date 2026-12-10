"""The scheduler requests. Who may call them is also checked in `test_users_api.py`."""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from app.models import PermissionRole
from app.services.planning import scheduling
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK = "2027-01-10"  # the week of NEW_SHIFT


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def run(client: TestClient, body: dict[str, Any] | None = None) -> dict[str, Any]:
    response = client.post(f"/weeks/{WEEK}/schedule", json=body or {})
    assert response.status_code == 201, response.json()
    result: dict[str, Any] = response.json()
    return result


def test_a_manager_runs_the_scheduler_and_reads_the_run(
    session: Session, office: TestClient
) -> None:
    new_user(session, "dana", operator_2c=True, is_shift_manager=True, shifts_per_week=0)
    new_user(session, "noa", operator_2c=True, shifts_per_week=3)
    shift = office.post("/shifts", json=NEW_SHIFT).json()

    made = run(office, {"seed": 5})

    assert (made["seed"], made["week_start"], made["filled_count"]) == (5, WEEK, 1)
    assert [person["first_name"] for person in made["not_submitted"]] == ["dana", "noa"]
    # Dana asked for no shifts, so the lead position is missing, with Dana to ask.
    lead = next(m for m in made["missing"] if m["job_role"] == "operator")
    assert (lead["shift_id"], lead["position"]) == (shift["id"], 1)
    assert [person["first_name"] for person in lead["options"]] == ["dana"]
    positions = office.get(f"/shifts/{shift['id']}").json()["positions"]
    assert sum(not position["missing"] for position in positions) == 1

    read = office.get(f"/schedule-runs/{made['id']}").json()
    assert read == {key: value for key, value in made.items() if key != "not_submitted"}


def test_an_unknown_run_is_not_found(office: TestClient) -> None:
    assert code(office.get("/schedule-runs/999")) == (404, "not_found")


def test_the_week_must_start_on_sunday(office: TestClient) -> None:
    response = office.post("/weeks/2027-01-11/schedule", json={})

    assert code(response) == (422, "not_a_week_start")


@pytest.mark.parametrize("body", [{"seed": -1}, {"seed": 2**31}, {"seed": "x"}, {"unknown": 1}])
def test_bad_input_is_refused(office: TestClient, body: dict[str, Any]) -> None:
    response = office.post(f"/weeks/{WEEK}/schedule", json=body)

    assert code(response) == (422, "invalid_input")


@pytest.mark.parametrize(
    ("error", "name"),
    [
        (scheduling.SchedulerBusyError, "schedule_running"),
        (scheduling.RosterChangedError, "roster_changed"),
    ],
)
def test_refusals_answer_409(
    office: TestClient, monkeypatch: pytest.MonkeyPatch, error: type[Exception], name: str
) -> None:
    def refuse(*args: object) -> None:
        raise error

    monkeypatch.setattr(scheduling, "run_week", refuse)

    assert code(office.post(f"/weeks/{WEEK}/schedule", json={})) == (409, name)


def test_options_are_generated_without_saving_and_one_is_applied(
    session: Session, office: TestClient
) -> None:
    new_user(session, "noa", operator_2c=True, is_shift_manager=True, shifts_per_week=3)
    shift = office.post("/shifts", json=NEW_SHIFT).json()

    made = office.post(f"/weeks/{WEEK}/options")

    assert made.status_code == 200, made.json()
    option = made.json()["options"][0]
    assert [p["person"]["first_name"] for p in option["placements"]] == ["noa"]
    positions = office.get(f"/shifts/{shift['id']}").json()["positions"]
    assert all(position["missing"] for position in positions)

    body = {"seed": option["seed"], "fingerprint": option["fingerprint"]}
    applied = office.post(f"/weeks/{WEEK}/options/apply", json=body)

    assert applied.status_code == 201, applied.json()
    assert applied.json()["filled_count"] == 1
    # The same option again: the position it filled is no longer empty.
    again = office.post(f"/weeks/{WEEK}/options/apply", json=body)
    assert code(again) == (409, "option_outdated")
