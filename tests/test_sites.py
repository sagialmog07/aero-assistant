"""Sites: the places the department works from, and the shift times they fill in."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import AuditEntry, PermissionRole, Site
from app.services.rostering import sites
from tests.factories import SHIFT_CAR_ID
from tests.test_users_api import NEW_SHIFT, SITE, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

# NEW_SHIFT is on 12 January. The clock starts before it.
START = datetime(2026, 12, 28, 12, 0, tzinfo=LOCAL_ZONE)
AT_A_SITE: dict[str, Any] = {
    "tool_id": 1,
    "operators": 2,
    "technicians": 2,
    "report_at": "2027-01-12T11:00:00+02:00",
    "vehicles": [{"vehicle_id": SHIFT_CAR_ID}],
}


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(START)


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def made(response: Response) -> dict[str, Any]:
    assert response.status_code in (200, 201), response.json()
    body: dict[str, Any] = response.json()
    return body


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


@pytest.fixture
def magen(office: TestClient) -> dict[str, Any]:
    """Three hours to takeoff, nine in the air, three to the end."""
    return made(office.post("/sites", json=SITE))


def moment(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_a_shift_at_a_site_takes_its_name_and_times(
    office: TestClient, magen: dict[str, Any]
) -> None:
    shift = made(office.post("/shifts", json=AT_A_SITE | {"site_id": magen["id"]}))

    assert (shift["site_id"], shift["location"]) == (magen["id"], "Magen")
    assert moment(shift["takeoff_at"]) == moment("2027-01-12T14:00:00+02:00")
    assert moment(shift["landing_at"]) == moment("2027-01-12T23:00:00+02:00")
    assert moment(shift["end_at"]) == moment("2027-01-13T02:00:00+02:00")


def test_a_time_given_by_hand_moves_the_times_after_it(
    office: TestClient, magen: dict[str, Any]
) -> None:
    late = AT_A_SITE | {"site_id": magen["id"], "takeoff_at": "2027-01-12T15:00:00+02:00"}

    shift = made(office.post("/shifts", json=late))

    assert moment(shift["landing_at"]) == moment("2027-01-13T00:00:00+02:00")
    assert moment(shift["end_at"]) == moment("2027-01-13T03:00:00+02:00")


def test_times_out_of_order_are_refused(office: TestClient, magen: dict[str, Any]) -> None:
    wrong = AT_A_SITE | {"site_id": magen["id"], "end_at": "2027-01-12T12:00:00+02:00"}

    assert code(office.post("/shifts", json=wrong)) == (422, "times_out_of_order")


def test_without_a_site_every_time_is_needed(office: TestClient) -> None:
    short = AT_A_SITE | {"location": "base"}

    assert code(office.post("/shifts", json=short)) == (422, "invalid_input")


@pytest.mark.parametrize("place", [{}, {"site_id": 1, "location": "base"}])
def test_a_shift_has_either_a_site_or_a_location(office: TestClient, place: dict[str, Any]) -> None:
    body = {key: value for key, value in NEW_SHIFT.items() if key != "location"} | place

    assert code(office.post("/shifts", json=body)) == (422, "invalid_input")


def test_the_hours_are_right_on_the_night_the_clock_changes() -> None:
    # Israel moves its clock forward at 02:00 on 26 March 2027.
    site = Site(name="x", to_takeoff_minutes=60, flight_minutes=240, to_end_minutes=60)
    report = datetime(2027, 3, 25, 23, 0, tzinfo=LOCAL_ZONE)

    times = sites.default_times(site, report)

    assert times.end_at - report.astimezone(times.end_at.tzinfo) == timedelta(hours=6)


def test_a_new_name_follows_to_coming_shifts_and_new_durations_do_not(
    office: TestClient, magen: dict[str, Any]
) -> None:
    shift = made(office.post("/shifts", json=AT_A_SITE | {"site_id": magen["id"]}))
    changed = SITE | {"name": "Magen north", "flight_minutes": 60, "version": magen["version"]}

    made(office.put(f"/sites/{magen['id']}", json=changed))

    after = made(office.get(f"/shifts/{shift['id']}"))
    assert after["location"] == "Magen north"
    assert after["landing_at"] == shift["landing_at"]


def test_two_sites_in_use_cannot_share_a_name(office: TestClient, magen: dict[str, Any]) -> None:
    again = SITE | {"name": " magen "}

    assert code(office.post("/sites", json=again)) == (409, "site_name_taken")


def test_a_retired_site_goes_on_no_new_shift_but_stays_where_it_is(
    office: TestClient, magen: dict[str, Any]
) -> None:
    shift = made(office.post("/shifts", json=AT_A_SITE | {"site_id": magen["id"]}))

    made(office.post(f"/sites/{magen['id']}/retire?version={magen['version']}"))

    new = office.post("/shifts", json=AT_A_SITE | {"site_id": magen["id"]})
    assert code(new) == (409, "site_retired")
    # The shift that has it can still be edited and keeps it.
    kept = {key: shift[key] for key in ("tool_id", "report_at", "takeoff_at", "landing_at")}
    kept |= {"end_at": shift["end_at"], "operators": 2, "technicians": 2}
    kept |= {"site_id": magen["id"], "version": shift["version"]}
    assert made(office.put(f"/shifts/{shift['id']}", json=kept))["shifts"][0]["location"] == "Magen"
    assert office.get("/sites").json() == []
    assert [site["name"] for site in office.get("/sites?retired=true").json()] == ["Magen"]


def test_a_retired_site_cannot_come_back_while_its_name_is_in_use(
    office: TestClient, magen: dict[str, Any]
) -> None:
    retired = made(office.post(f"/sites/{magen['id']}/retire?version={magen['version']}"))
    made(office.post("/sites", json=SITE))

    back = office.post(f"/sites/{magen['id']}/restore?version={retired['version']}")

    assert code(back) == (409, "site_name_taken")


def test_an_old_version_is_refused(office: TestClient, magen: dict[str, Any]) -> None:
    changed = SITE | {"flight_minutes": 60, "version": magen["version"]}
    made(office.put(f"/sites/{magen['id']}", json=changed))

    assert code(office.put(f"/sites/{magen['id']}", json=changed)) == (409, "stale_data")


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": "  "},
        {"name": "x" * 101},
        {"flight_minutes": -1},
        {"to_end_minutes": 1441},
        {"to_takeoff_minutes": 0, "flight_minutes": 0, "to_end_minutes": 0},
    ],
)
def test_limits(office: TestClient, wrong: dict[str, Any]) -> None:
    assert code(office.post("/sites", json=SITE | wrong)) == (422, "invalid_input")


def test_changes_are_logged(session: Session, office: TestClient, magen: dict[str, Any]) -> None:
    made(office.post(f"/sites/{magen['id']}/retire?version={magen['version']}"))

    logged = session.scalars(
        select(AuditEntry.action).where(AuditEntry.subject_type == "site").order_by(AuditEntry.id)
    ).all()

    assert logged == ["site_created", "site_retired"]
