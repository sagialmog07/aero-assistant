"""The weekly recap (סיכום שבועי): numbers from shifts, flights, rooms and office work."""

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Aircraft, Assignment, Employee, JobRole, PermissionRole, ShiftDemand, Sortie
from app.services.planning import recap as recap_service
from app.services.rostering import assignments, office, shifts
from tests.factories import TOOL_2C, TOOL_3B, make_employee
from tests.test_missions import make_shift, slot_of
from tests.test_users_api import log_in, new_client, new_user

WEEK = date(2027, 1, 10)  # a Sunday
SUNDAY = datetime(2027, 1, 10, 8, 0, tzinfo=LOCAL_ZONE)


def day(offset: int, hour: int = 8) -> datetime:
    return (SUNDAY + timedelta(days=offset)).replace(hour=hour)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


def person(session: Session, name: str, **fields: Any) -> Employee:
    return session.get_one(Employee, new_user(session, name, **fields).employee_id)


@pytest.fixture
def crew(session: Session) -> dict[str, Employee]:
    return {
        "boss": person(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False),
        "dana": person(session, "dana", operator_2c=True, operator_3b=True, is_shift_manager=True),
        "noa": person(session, "noa", operator_2c=True),
        "tal": person(session, "tal", is_operator=False, is_technician=True, technician_2c=True),
    }


def sortie(
    session: Session,
    shift: ShiftDemand,
    aircraft: Aircraft,
    start: datetime,
    minutes: int,
    operator: Employee,
    took_off: Employee,
    landed: Employee,
) -> None:
    session.add(
        Sortie(
            shift_demand_id=shift.id,
            aircraft_id=aircraft.id,
            operator_id=operator.id,
            takeoff_by_id=took_off.id,
            landing_by_id=landed.id,
            takeoff_at=start,
            landing_at=start + timedelta(minutes=minutes),
            payload_type="p",
            payload_serial="1",
            gcs_serial="2",
            antenna_type="MR",
            antenna_serial="3",
            created_by_id=operator.id,
        )
    )


@pytest.fixture
def busy_week(session: Session, crew: dict[str, Employee]) -> dict[str, ShiftDemand]:
    boss, dana, noa, tal = crew["boss"], crew["dana"], crew["noa"], crew["tal"]
    ids = (dana.id, noa.id, tal.id)  # read first: a lazy load flushes half a change
    first = make_shift(session, boss, TOOL_2C, day(2))
    first.project_number = "P1"
    second = make_shift(session, boss, TOOL_3B, day(3))
    second.is_scramble = True
    cancelled = make_shift(session, boss, TOOL_2C, day(4))
    empty = make_shift(session, boss, TOOL_2C, day(5))
    # Saturday night into the next week's Sunday: it belongs to this week.
    night = make_shift(session, boss, TOOL_2C, day(6, 22))
    # Next week: not in this recap.
    later = make_shift(session, boss, TOOL_2C, day(7))
    session.commit()
    assignments.assign(session, boss, slot_of(first), dana)
    assignments.assign(session, boss, slot_of(first, position=2), noa)
    assignments.assign(session, boss, slot_of(first, JobRole.TECHNICIAN, 2), tal)
    assignments.assign(session, boss, slot_of(second), dana)
    assignments.assign(session, boss, slot_of(cancelled, position=2), noa)
    assignments.assign(session, boss, slot_of(night), dana)
    assignments.assign(session, boss, slot_of(later, position=2), noa)
    on_first = session.scalars(
        select(Assignment).where(
            Assignment.shift_demand_id == first.id, Assignment.employee_id == ids[0]
        )
    ).one()
    assignments.set_lodging(session, boss, on_first, True)
    shifts.cancel_shift(session, boss, cancelled, shifts.CancelLabel.WITHIN_12, "מזג אוויר")

    two_c = Aircraft(tool_id=TOOL_2C, tail_number="4X-A")
    three_b = Aircraft(tool_id=TOOL_3B, tail_number="4X-B")
    session.add_all([two_c, three_b])
    session.flush()
    sortie(session, first, two_c, day(2, 9), 150, dana, dana, noa)
    sortie(session, first, two_c, day(2, 12), 60, noa, noa, noa)
    sortie(session, second, three_b, day(3, 9), 90, dana, dana, dana)
    # A flight of next week does not count.
    sortie(session, later, two_c, day(7, 9), 600, dana, dana, dana)

    monday = day(1)
    duty = office.create_duty(
        session,
        boss,
        office.Details(
            JobRole.TECHNICIAN, 2, "P7", monday.replace(hour=9), monday.replace(hour=18)
        ),
    )
    office.assign(session, boss, duty, tal)
    session.commit()
    return {
        "first": first,
        "second": second,
        "cancelled": cancelled,
        "empty": empty,
        "night": night,
        "later": later,
    }


@pytest.fixture
def boss_client(crew: dict[str, Employee]) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def recap(client: TestClient, week: str = "2027-01-10") -> dict[str, Any]:
    response = client.get(f"/weeks/{week}/recap")
    assert response.status_code == 200, response.json()
    body: dict[str, Any] = response.json()
    return body


def pairs(slices: list[dict[str, Any]]) -> list[tuple[str, int]]:
    return [(entry["key"], entry["value"]) for entry in slices]


def test_flight_time_is_counted_per_platform_in_minutes(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client)

    assert pairs(body["flight_minutes_by_platform"]) == [("2C", 210), ("3B", 90)]
    # The platform's color comes along for the chart.
    assert all(entry["color"] for entry in body["flight_minutes_by_platform"])


def test_shifts_that_went_out_are_counted_by_project_and_by_platform(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client)

    # Out: Tuesday (2C, P1), Wednesday (3B) and the Saturday night (2C). The cancelled one and
    # the one nobody was on are not.
    assert body["shifts_out"] == 3
    assert pairs(body["shifts_by_platform"]) == [("2C", 2), ("3B", 1)]
    assert pairs(body["shifts_by_project"]) == [("", 2), ("P1", 1)]


def test_a_cancelled_shift_is_listed_with_its_kind_and_reason(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client)

    [entry] = body["cancelled"]
    assert entry["shift_id"] == busy_week["cancelled"].id
    assert (entry["kind"], entry["note"], entry["tool_name"]) == ("within_12", "מזג אוויר", "2C")
    assert entry["day"] == "2027-01-14"


def test_a_hidden_cancelled_shift_is_still_listed(
    session: Session,
    crew: dict[str, Employee],
    boss_client: TestClient,
    busy_week: dict[str, ShiftDemand],
) -> None:
    shifts.hide_shift(session, crew["boss"], busy_week["cancelled"])
    session.commit()

    assert [c["shift_id"] for c in recap(boss_client)["cancelled"]] == [busy_week["cancelled"].id]


def test_scrambles_are_listed_only_when_they_went_out(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client)

    [entry] = body["scrambles"]
    assert entry["shift_id"] == busy_week["second"].id
    assert entry["day"] == "2027-01-13"


def test_rooms_are_listed_with_the_person_the_day_and_the_site(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    [room] = recap(boss_client)["lodging"]

    assert room["employee_name"] == "dana Levi"
    assert room["day"] == "2027-01-12"
    assert room["site"] == busy_week["first"].location


def test_the_top_lists_count_shift_hours_flights_takeoffs_and_landings(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client)

    def ranked(key: str) -> list[tuple[str, int]]:
        return [(entry["name"], entry["value"]) for entry in body[key]]

    # Eight hours a shift; dana managed three of the shifts that went out.
    assert ranked("top_shift_managers") == [("dana Levi", 3 * 480)]
    assert ranked("top_operators") == [("noa Levi", 480)]
    assert ranked("top_technicians") == [("tal Levi", 480)]
    assert ranked("top_flight_hours") == [("dana Levi", 240), ("noa Levi", 60)]
    assert ranked("top_takeoffs") == [("dana Levi", 2), ("noa Levi", 1)]
    assert ranked("top_landings") == [("noa Levi", 2), ("dana Levi", 1)]


def test_only_the_top_three_are_listed_and_ties_go_by_name() -> None:
    names = {1: "eli", 2: "avi", 3: "dov", 4: "bar", 5: "cal"}
    people = {}
    for employee_id, name in names.items():
        employee = make_employee(first_name=name, work_email=f"{name}@example.com")
        employee.id = employee_id
        people[employee_id] = employee

    ranked = recap_service._top({1: 100, 2: 100, 3: 100, 4: 100, 5: 50}, people)

    assert [(r.name, r.value) for r in ranked] == [
        ("avi Levi", 100),
        ("bar Levi", 100),
        ("dov Levi", 100),
    ]


def test_office_work_of_the_week_is_listed_with_who_is_on_it(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    [duty] = recap(boss_client)["office"]

    assert (duty["job_role"], duty["headcount"], duty["project_number"]) == (
        "technician",
        2,
        "P7",
    )
    assert duty["people"] == ["tal Levi"]
    assert duty["day"] == "2027-01-11"


def test_the_next_week_has_its_own_recap(
    boss_client: TestClient, busy_week: dict[str, ShiftDemand]
) -> None:
    body = recap(boss_client, "2027-01-17")

    assert body["shifts_out"] == 1
    assert pairs(body["flight_minutes_by_platform"]) == [("2C", 600)]
    assert body["cancelled"] == [] and body["office"] == []


def test_an_empty_week_has_empty_lists(boss_client: TestClient) -> None:
    body = recap(boss_client, "2027-03-07")

    assert body["shifts_out"] == 0
    for key in body:
        if key != "week_start" and key != "shifts_out":
            assert body[key] == [], key


def test_a_day_that_is_not_a_sunday_is_refused(boss_client: TestClient) -> None:
    response = boss_client.get("/weeks/2027-01-11/recap")

    assert (response.status_code, response.json()["code"]) == (422, "not_a_week_start")


def test_a_worker_may_not_read_the_recap(crew: dict[str, Employee]) -> None:
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200

        response = client.get("/weeks/2027-01-10/recap")

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")
