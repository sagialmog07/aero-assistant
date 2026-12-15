"""The manager's warnings about a week's roster (`app/services/planning/roster_warnings.py`)."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import DriverLicense, Employee, ShiftDemand, Vehicle, VehicleLicense
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints, roster_warnings, submissions
from app.services.rostering import assignments, shifts
from tests.factories import TOOL_3B
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift, lead
from tests.test_users_api import log_in, new_client, new_user

C1, REGULAR = VehicleLicense.C1, VehicleLicense.REGULAR


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session, "boss", permission_role="manager", is_operator=False, operator_2c=False
    )


def warnings(session: Session, boss: Employee) -> roster_warnings.WeekWarnings:
    return roster_warnings.week_warnings(session, boss, WEEK)


def put(session: Session, boss: Employee, shift: ShiftDemand, person: Employee, n: int) -> None:
    """On the shift's operator position `n` (1 is the lead), confirming any warning."""
    slot = next(s for s in shift.slots if s.job_role == "operator" and s.position == n)
    assignments.assign(
        session,
        boss,
        slot,
        person,
        confirm_unavailable=True,
        confirm_short_break=True,
        worker_agreed=True,
    )


def driver(session: Session, name: str, license: DriverLicense, **fields: Any) -> Employee:
    return lead(session, name, driver_license=license, **fields)


def test_a_new_shift_misses_a_driver_for_each_vehicle(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)  # one regular and one C1 vehicle

    [found] = warnings(session, boss).missing_drivers

    assert (found.shift_id, found.c1, found.regular) == (shift.id, 1, 1)


def test_one_driver_is_not_enough_for_two_vehicles(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)
    put(session, boss, shift, driver(session, "dana", DriverLicense.C1), 1)

    found = warnings(session, boss)

    [missing] = found.missing_drivers
    assert (missing.c1, missing.regular) == (0, 1)
    # The C1 vehicle is covered, by one person only.
    assert [(w.license, w.employee.first_name) for w in found.single_drivers] == [(C1, "dana")]


def test_the_only_c1_driver_is_noted(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss, operators=2)
    put(session, boss, shift, driver(session, "dana", DriverLicense.C1), 1)
    put(session, boss, shift, driver(session, "noa", DriverLicense.REGULAR), 2)

    found = warnings(session, boss)

    assert found.missing_drivers == []
    # Two people can drive the regular vehicle, one the C1.
    assert [(w.license, w.employee.first_name) for w in found.single_drivers] == [(C1, "dana")]


def test_a_shift_without_vehicles_needs_no_drivers(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)
    shift.vehicles.clear()
    session.flush()

    found = warnings(session, boss)

    assert (found.missing_drivers, found.single_drivers) == ([], [])


# Leads


def test_a_lead_position_nobody_can_take(session: Session, boss: Employee) -> None:
    add_person(session, "noa")  # not a shift manager
    full = lead(session, "dana", shifts_per_week=0)
    shift = add_shift(session, boss)

    found = {w.job_role.value: w for w in warnings(session, boss).no_leads}

    assert set(found) == {"operator", "technician"}
    assert found["operator"].shift_id == shift.id
    assert [person.id for person in found["operator"].options] == [full.id]


def test_a_lead_somebody_free_can_take_is_not_reported(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    add_shift(session, boss)

    assert [w.job_role.value for w in warnings(session, boss).no_leads] == ["technician"]


def test_a_busy_lead_does_not_count(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    add_shift(session, boss)
    constraints.add_constraint(
        session,
        boss,
        employee_id=dana.id,
        start_at=MONDAY,
        end_at=MONDAY + timedelta(hours=1),
        reason="x",
    )

    assert len(warnings(session, boss).no_leads) == 2


def test_a_started_shift_asks_for_no_lead(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    add_shift(session, boss)
    set_now(MONDAY + timedelta(hours=1))

    assert warnings(session, boss).no_leads == []


# Rest, vehicles and submissions


@pytest.mark.parametrize(
    ("gap", "level"), [(0, "red"), (5.5, "red"), (6, "yellow"), (11.5, "yellow"), (12, None)]
)
def test_short_breaks(session: Session, boss: Employee, gap: float, level: str | None) -> None:
    dana = lead(session, "dana")
    first = add_shift(session, boss, MONDAY)
    second = add_shift(session, boss, MONDAY + timedelta(hours=8 + gap))
    put(session, boss, first, dana, 1)
    put(session, boss, second, dana, 1)

    found = warnings(session, boss).short_breaks

    assert [w.rest.level for w in found] == ([] if level is None else [level])
    if level:
        assert (found[0].first_shift_id, found[0].rest.other_shift_id) == (first.id, second.id)


def test_a_short_break_across_the_start_of_the_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    saturday = add_shift(session, boss, MONDAY - timedelta(days=1, hours=10))
    sunday = add_shift(session, boss, MONDAY - timedelta(hours=20))
    put(session, boss, saturday, dana, 1)
    put(session, boss, sunday, dana, 1)

    assert [w.employee.id for w in warnings(session, boss).short_breaks] == [dana.id]


def test_three_close_shifts_report_each_pair(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    first, second, third = (
        add_shift(session, boss, MONDAY + timedelta(hours=hours)) for hours in (0, 14, 28)
    )
    for shift in (first, second, third):
        put(session, boss, shift, dana, 1)

    found = warnings(session, boss).short_breaks

    assert [(w.first_shift_id, w.rest.other_shift_id) for w in found] == [
        (first.id, second.id),
        (second.id, third.id),
    ]


def test_a_short_break_across_the_end_of_the_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    # Saturday 16:00 to midnight, then Sunday 06:00, which is next week's shift.
    saturday = datetime(2027, 1, 16, 16, 0, tzinfo=LOCAL_ZONE)
    last = add_shift(session, boss, saturday)
    following = add_shift(session, boss, saturday + timedelta(hours=14))
    put(session, boss, last, dana, 1)
    put(session, boss, following, dana, 1)

    [found] = warnings(session, boss).short_breaks

    assert (found.first_shift_id, found.rest.other_shift_id) == (last.id, following.id)


def add_vehicle(session: Session) -> Vehicle:
    vehicle = Vehicle(name="D-Max", plate_number="12-345-67", license_required=REGULAR)
    session.add(vehicle)
    session.flush()
    return vehicle


@pytest.mark.parametrize(("hours_later", "clash"), [(4, True), (8, False)])
def test_one_vehicle_on_two_overlapping_shifts(
    session: Session, boss: Employee, hours_later: int, clash: bool
) -> None:
    vehicle = add_vehicle(session)
    first = add_shift(session, boss, MONDAY)
    second = add_shift(session, boss, MONDAY + timedelta(hours=hours_later))
    for shift in (first, second):
        shifts.choose_vehicle(session, boss, shift.vehicles[0], vehicle)

    found = warnings(session, boss).vehicles_twice

    expected = [(vehicle.id, (first.id, second.id))] if clash else []
    assert [(w.vehicle.id, w.shift_ids) for w in found] == expected


def test_a_cancelled_shift_warns_about_nothing(session: Session, boss: Employee) -> None:
    vehicle = add_vehicle(session)
    first = add_shift(session, boss, MONDAY)
    second = add_shift(session, boss, MONDAY)
    for shift in (first, second):
        shifts.choose_vehicle(session, boss, shift.vehicles[0], vehicle)
    shifts.cancel_shift(session, boss, second, shifts.CancelLabel.CANCELLED, "סיבה")

    found = warnings(session, boss)

    assert found.vehicles_twice == []
    assert {w.shift_id for w in found.missing_drivers} == {first.id}


def test_placed_without_sending_the_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    noa = add_person(session, "noa")
    manager = lead(session, "second", permission_role="manager")
    shift = add_shift(session, boss, operators=3)
    for position, person in enumerate((dana, noa, manager), start=1):
        put(session, boss, shift, person, position)
    submissions.submit_week(session, noa, noa.id, WEEK)

    found = warnings(session, boss).not_sent

    # Noa sent, and general managers are not expected to.
    assert [(w.shift_id, w.employee.id) for w in found] == [(shift.id, dana.id)]


def test_an_empty_week_has_no_warnings(session: Session, boss: Employee) -> None:
    assert warnings(session, boss) == roster_warnings.WeekWarnings([], [], [], [], [], [])


def test_needs_a_manager_and_a_sunday(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")

    with pytest.raises(NotAManagerError):
        roster_warnings.week_warnings(session, dana, WEEK)
    with pytest.raises(ValueError):
        roster_warnings.week_warnings(session, boss, MONDAY.date())


# The request


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role="manager", is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def test_the_request_shows_every_kind(session: Session, office: TestClient) -> None:
    manager = session.query(Employee).filter_by(first_name="boss").one()
    dana = driver(session, "dana", DriverLicense.C1)
    vehicle = add_vehicle(session)
    first = add_shift(session, manager, MONDAY)
    second = add_shift(session, manager, MONDAY + timedelta(hours=13))
    third = add_shift(session, manager, MONDAY + timedelta(hours=14), operators=1)
    for shift in (second, third):
        shifts.choose_vehicle(session, manager, shift.vehicles[0], vehicle)
    put(session, manager, first, dana, 1)
    put(session, manager, second, dana, 1)
    session.commit()

    body = office.get(f"/weeks/{WEEK}/warnings").json()

    assert body["week_start"] == str(WEEK)
    assert body["short_breaks"] == [
        {
            "person": {"employee_id": dana.id, "first_name": "dana", "last_name": "Levi"},
            "first_shift_id": first.id,
            "second_shift_id": second.id,
            "minutes": 300,
            "level": "red",
        }
    ]
    assert body["vehicles_twice"] == [
        {"vehicle_id": vehicle.id, "vehicle_name": "D-Max", "shift_ids": [second.id, third.id]}
    ]
    assert body["missing_drivers"] and body["single_drivers"]
    assert body["no_leads"] and body["not_sent"]


def test_only_a_manager_reads_the_warnings(session: Session, office: TestClient) -> None:
    new_user(session, "dana", is_shift_manager=True, operator_2c=True)

    with new_client() as client:
        assert client.get(f"/weeks/{WEEK}/warnings").status_code == 401
        assert log_in(client, "dana").status_code == 200
        response = client.get(f"/weeks/{WEEK}/warnings")

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")


@pytest.mark.parametrize("day", ["not-a-date", "2027-13-40"])
def test_a_date_that_is_not_one_is_refused(office: TestClient, day: str) -> None:
    response = office.get(f"/weeks/{day}/warnings")

    assert (response.status_code, response.json()["code"]) == (422, "invalid_input")


def test_another_value_error_is_not_called_a_bad_week(
    office: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> None:
        raise ValueError("something else")

    monkeypatch.setattr(roster_warnings, "week_warnings", broken)

    # The test client raises what the server would log and answer with 500.
    with pytest.raises(ValueError, match="something else"):
        office.get(f"/weeks/{WEEK}/warnings")


def test_the_request_needs_a_sunday(office: TestClient) -> None:
    response = office.get("/weeks/2027-01-11/warnings")

    assert (response.status_code, response.json()["code"]) == (422, "not_a_week_start")


def test_the_tool_matters_for_a_lead(session: Session, boss: Employee) -> None:
    lead(session, "dana")  # certified on 2c only
    shift = add_shift(session, boss)
    shift.tool_id = TOOL_3B
    session.flush()

    assert len(warnings(session, boss).no_leads) == 2
