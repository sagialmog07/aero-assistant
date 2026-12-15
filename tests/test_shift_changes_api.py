"""Changing a shift: hours, tool, crew size, vehicles, and removing people."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    Employee,
    JobRole,
    PermissionRole,
    RosterSlot,
    ShiftDemand,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import calendar, vehicles
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints
from app.services.rostering import assignments, missions, shift_changes, shifts
from tests.factories import CANCEL_BODY, SHIFT_CAR_ID, TOOL_2C, TOOL_3B, make_employee
from tests.test_missions import EVERYTHING, slot_of
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

# "Now" is 28 December 2026 (set_now). The shift is on 12 January, 08:00 to 16:00.
REPORT = datetime(2027, 1, 12, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Any) -> None:
    pass


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def office(boss: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def person(session: Session, name: str, **overrides: Any) -> Employee:
    fields = EVERYTHING | overrides
    employee = make_employee(first_name=name, work_email=f"{name}@example.com", **fields)
    session.add(employee)
    session.commit()
    return employee


def create(office: TestClient, **overrides: Any) -> dict[str, Any]:
    body = NEW_SHIFT | {"operators": 3, "technicians": 2} | overrides
    response = office.post("/shifts", json=body)
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def put(session: Session, office: TestClient, shift_id: int, **overrides: Any) -> Response:
    """Send the shift as it is now, with the given changes."""
    current = office.get(f"/shifts/{shift_id}").json()
    count = {
        role: sum(p["job_role"] == role for p in current["positions"])
        for role in ("operator", "technician")
    }
    body = {
        key: current[key]
        for key in (
            "version",
            "tool_id",
            "location",
            "report_at",
            "takeoff_at",
            "landing_at",
            "end_at",
        )
    }
    body |= {"operators": count["operator"], "technicians": count["technician"]}
    response: Response = office.put(f"/shifts/{shift_id}", json=body | overrides)
    return response


def assign(
    session: Session,
    boss: Employee,
    shift_id: int,
    who: Employee,
    role: JobRole = JobRole.OPERATOR,
    position: int = 1,
) -> Assignment:
    shift = session.get_one(ShiftDemand, shift_id)
    session.refresh(shift)
    # These tests are about changing shifts, so any short break is approved.
    assignment = assignments.assign(
        session,
        boss,
        slot_of(shift, role, position),
        who,
        confirm_short_break=True,
        worker_agreed=True,
    )
    session.commit()
    return assignment


def on_shift(office: TestClient, shift_id: int, role: str = "operator") -> list[str | None]:
    """The first name on each position of the role, in order."""
    positions = office.get(f"/shifts/{shift_id}").json()["positions"]
    return [
        None if p["person"] is None else p["person"]["first_name"]
        for p in positions
        if p["job_role"] == role
    ]


def hours(start: datetime) -> dict[str, str]:
    return {
        "report_at": start.isoformat(),
        "takeoff_at": (start + timedelta(hours=1)).isoformat(),
        "landing_at": (start + timedelta(hours=6)).isoformat(),
        "end_at": (start + timedelta(hours=8)).isoformat(),
    }


# Simple changes


def test_changes_the_location_without_asking_anyone(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift = create(office)
    assign(session, boss, shift["id"], person(session, "aviv"))

    response = put(session, office, shift["id"], location="north")

    body = response.json()
    assert response.status_code == 200, body
    assert body["to_ask"] == []
    [changed] = body["shifts"]
    assert (changed["location"], changed["version"]) == ("north", shift["version"] + 1)
    assert on_shift(office, shift["id"])[0] == "aviv"


def test_an_old_copy_cannot_overwrite(session: Session, office: TestClient) -> None:
    shift = create(office)
    put(session, office, shift["id"], location="north")

    response = office.put(
        f"/shifts/{shift['id']}",
        json=NEW_SHIFT | {"version": shift["version"], "operators": 3, "technicians": 2},
    )

    assert (response.status_code, response.json()) == (409, {"code": "stale_data"})


def test_changing_only_the_crew_raises_the_version(session: Session, office: TestClient) -> None:
    shift = create(office)

    [changed] = put(session, office, shift["id"], operators=4).json()["shifts"]

    assert changed["version"] == shift["version"] + 1
    assert [p["position"] for p in changed["positions"] if p["job_role"] == "operator"] == [
        1,
        2,
        3,
        4,
    ]


def test_times_out_of_order_are_refused(session: Session, office: TestClient) -> None:
    shift = create(office)

    response = put(session, office, shift["id"], end_at=REPORT.isoformat())

    assert response.json()["code"] == "invalid_input"


def test_a_cancelled_shift_cannot_be_changed(session: Session, office: TestClient) -> None:
    shift = create(office)
    office.post(
        f"/shifts/{shift['id']}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )

    change = put(session, office, shift["id"], location="north")
    cars = office.put(
        f"/shifts/{shift['id']}/vehicles",
        json={
            "version": office.get(f"/shifts/{shift['id']}").json()["version"],
            "vehicles": [{"vehicle_id": SHIFT_CAR_ID}],
        },
    )

    assert change.json() == cars.json() == {"code": "shift_cancelled"}


# Changing the hours


def test_new_hours_are_saved_and_everyone_on_the_shift_is_listed(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift = create(office)
    aviv, noa = person(session, "aviv"), person(session, "noa")
    assign(session, boss, shift["id"], aviv)
    assign(session, boss, shift["id"], noa, JobRole.TECHNICIAN)
    earlier = REPORT - timedelta(hours=2)
    constraints.add_constraint(
        session,
        boss,
        employee_id=aviv.id,
        start_at=earlier - timedelta(hours=1),
        end_at=REPORT,
        reason="doctor",
    )
    calendar.add_absence(
        session,
        boss,
        employee_id=aviv.id,
        start_at=earlier,
        end_at=earlier + timedelta(hours=1),
        reason="course",
    )
    session.commit()

    body = put(session, office, shift["id"], **hours(earlier)).json()

    assert body["shifts"][0]["report_at"] == "2027-01-12T06:00:00+02:00"
    asked = {p["first_name"]: p for p in body["to_ask"]}
    assert set(asked) == {"aviv", "noa"}  # everyone is asked, with or without a conflict
    assert [(c["kind"], c["reason"]) for c in asked["aviv"]["conflicts"]] == [
        ("constraint", "doctor"),
        ("absence", "course"),
    ]
    assert asked["noa"]["conflicts"] == []
    assert on_shift(office, shift["id"])[0] == "aviv"  # nobody is removed
    session.expire_all()
    stored = session.scalars(select(Assignment).where(Assignment.employee_id == aviv.id)).one()
    assert stored.start_at == earlier


def test_new_hours_that_clash_with_another_shift_are_blocked(
    session: Session, office: TestClient, boss: Employee
) -> None:
    morning = create(office)
    evening = create(office, **hours(REPORT + timedelta(hours=12)))
    aviv = person(session, "aviv")
    assign(session, boss, morning["id"], aviv)
    assign(session, boss, evening["id"], aviv)

    response = put(session, office, morning["id"], **hours(REPORT + timedelta(hours=6)))

    body = response.json()
    assert (response.status_code, body["code"]) == (409, "change_blocked")
    [clash] = body["details"]["overlapping"]
    assert (clash["first_name"], clash["shift_id"]) == ("aviv", evening["id"])
    assert office.get(f"/shifts/{morning['id']}").json()["report_at"] == morning["report_at"]


def test_back_to_back_hours_are_allowed(
    session: Session, office: TestClient, boss: Employee
) -> None:
    morning = create(office)
    evening = create(office, **hours(REPORT + timedelta(hours=12)))
    aviv = person(session, "aviv")
    assign(session, boss, morning["id"], aviv)
    assign(session, boss, evening["id"], aviv)

    response = put(session, office, morning["id"], **hours(REPORT + timedelta(hours=4)))

    assert response.status_code == 200, response.json()


def test_after_removing_the_person_the_change_is_saved(
    session: Session, office: TestClient, boss: Employee
) -> None:
    morning = create(office)
    evening = create(office, **hours(REPORT + timedelta(hours=12)))
    aviv = person(session, "aviv")
    assign(session, boss, morning["id"], aviv)
    assign(session, boss, evening["id"], aviv)
    slot_id = office.get(f"/shifts/{morning['id']}").json()["positions"][0]["slot_id"]

    removed = office.delete(
        f"/shifts/{morning['id']}/positions/{slot_id}/person", params={"employee_id": aviv.id}
    )
    changed = put(session, office, morning["id"], **hours(REPORT + timedelta(hours=6)))

    assert removed.status_code == changed.status_code == 200
    assert removed.json()[0]["positions"][0]["missing"] is True


# Changing the tool


def test_a_person_not_certified_for_the_new_tool_blocks_the_change(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift = create(office)
    assign(session, boss, shift["id"], person(session, "aviv"))
    assign(session, boss, shift["id"], person(session, "noa", operator_3b=False), position=2)

    response = put(session, office, shift["id"], tool_id=TOOL_3B)

    body = response.json()
    assert (response.status_code, body["code"]) == (409, "change_blocked")
    assert [p["first_name"] for p in body["details"]["not_certified"]] == ["noa"]
    assert office.get(f"/shifts/{shift['id']}").json()["tool_id"] == TOOL_2C


def test_a_tool_change_with_certified_people_is_saved(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift = create(office)
    assign(session, boss, shift["id"], person(session, "aviv"))

    body = put(session, office, shift["id"], tool_id=TOOL_3B).json()

    assert body["shifts"][0]["tool_id"] == TOOL_3B
    assert body["to_ask"] == []  # the hours did not move


# Making the crew smaller


def fill_operators(
    session: Session, office: TestClient, boss: Employee, names: dict[int, str]
) -> int:
    shift = create(office)
    for position, name in names.items():
        assign(session, boss, shift["id"], person(session, name), position=position)
    return int(shift["id"])


def test_a_smaller_crew_asks_the_manager_to_choose_who_leaves(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = fill_operators(session, office, boss, {1: "aviv", 2: "noa", 3: "dana"})

    response = put(session, office, shift_id, operators=2)

    assert response.json()["code"] == "change_blocked"
    [group] = response.json()["details"]["too_many"]
    assert (group["job_role"], group["remove"]) == ("operator", 1)
    # The lead keeps position 1, so the choice is between the others.
    assert [p["first_name"] for p in group["people"]] == ["noa", "dana"]
    assert on_shift(office, shift_id) == ["aviv", "noa", "dana"]


def test_the_rest_move_down_after_the_manager_removes_one(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = fill_operators(session, office, boss, {1: "aviv", 2: "noa", 3: "dana"})
    shift = office.get(f"/shifts/{shift_id}").json()
    noa = shift["positions"][1]
    office.delete(
        f"/shifts/{shift_id}/positions/{noa['slot_id']}/person",
        params={"employee_id": noa["person"]["employee_id"]},
    )

    response = put(session, office, shift_id, operators=2)

    assert response.status_code == 200, response.json()
    assert on_shift(office, shift_id) == ["aviv", "dana"]


def test_empty_positions_close_without_asking(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = fill_operators(session, office, boss, {1: "aviv", 3: "dana"})

    response = put(session, office, shift_id, operators=2)

    assert response.status_code == 200, response.json()
    assert on_shift(office, shift_id) == ["aviv", "dana"]


def test_nobody_is_moved_into_an_empty_lead_position(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = fill_operators(session, office, boss, {2: "noa", 3: "dana"})

    refused = put(session, office, shift_id, operators=2)

    assert refused.json()["details"]["too_many"][0]["remove"] == 1


def test_all_blockers_are_reported_together(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = fill_operators(session, office, boss, {1: "aviv", 2: "noa"})
    evening = create(office, **hours(REPORT + timedelta(hours=12)))
    aviv = session.scalars(select(Employee).where(Employee.first_name == "aviv")).one()
    assign(session, boss, evening["id"], aviv)

    response = put(session, office, shift_id, operators=1, **hours(REPORT + timedelta(hours=6)))

    details = response.json()["details"]
    assert [p["first_name"] for p in details["overlapping"]] == ["aviv"]
    assert [group["remove"] for group in details["too_many"]] == [1]
    assert details["not_certified"] == []


# Two-tool missions


@dataclass(frozen=True)
class Mission:
    shift_ids: list[int]
    leader: Employee


@pytest.fixture
def mission(session: Session, office: TestClient, boss: Employee) -> Mission:
    """Two linked shifts with one person leading both."""
    first = create(office)
    second = create(office, tool_id=TOOL_3B)
    a = session.get_one(ShiftDemand, first["id"])
    b = session.get_one(ShiftDemand, second["id"])
    missions.link_shifts(session, boss, a, b)
    leader = person(session, "aviv")
    lead = assignments.assign(session, boss, slot_of(a), leader)
    missions.share_lead(session, boss, lead, slot_of(b))
    session.commit()
    return Mission([a.id, b.id], leader)


@pytest.mark.parametrize("which", [0, 1])
def test_new_hours_move_both_shifts_of_a_mission_and_keep_the_shared_lead(
    session: Session, office: TestClient, mission: Mission, which: int
) -> None:
    changed_id, other_id = mission.shift_ids[which], mission.shift_ids[1 - which]
    later = REPORT + timedelta(hours=1)

    response = put(session, office, changed_id, **hours(later))

    body = response.json()
    assert response.status_code == 200, body
    assert [s["id"] for s in body["shifts"]] == [changed_id, other_id]
    assert {s["report_at"] for s in body["shifts"]} == {"2027-01-12T09:00:00+02:00"}
    session.expire_all()
    rows = session.scalars(select(Assignment).order_by(Assignment.id)).all()
    assert len(rows) == 2
    assert {row.start_at for row in rows} == {later}
    original, copy = sorted(rows, key=lambda row: row.is_shared)
    assert (copy.shared_with_id, copy.approved_by_id is not None) == (original.id, True)
    assert on_shift(office, other_id)[0] == "aviv"


def test_a_cancelled_partner_keeps_its_hours(
    session: Session, office: TestClient, mission: Mission
) -> None:
    live_id, cancelled_id = mission.shift_ids
    version = office.get(f"/shifts/{cancelled_id}").json()["version"]
    office.post(f"/shifts/{cancelled_id}/cancel", params={"version": version}, json=CANCEL_BODY)

    response = put(session, office, live_id, **hours(REPORT + timedelta(hours=1)))

    assert response.status_code == 200, response.json()
    assert [s["id"] for s in response.json()["shifts"]] == [live_id]
    kept = office.get(f"/shifts/{cancelled_id}").json()
    assert kept["report_at"] == "2027-01-12T08:00:00+02:00"


def test_changes_to_the_two_shifts_of_a_mission_take_turns(
    session: Session, boss: Employee, mission: Mission
) -> None:
    first, second = (session.get_one(ShiftDemand, i) for i in mission.shift_ids)
    shift_changes.replace_vehicles(session, boss, first, [])  # holds the first shift

    def change_the_second() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            row = other.get_one(ShiftDemand, second.id)
            shift_changes.change_shift(
                other,
                other.get_one(Employee, boss.id),
                row,
                shift_changes.Details(
                    tool=row.tool,
                    location="north",
                    report_at=row.report_at,
                    takeoff_at=row.takeoff_at,
                    landing_at=row.landing_at,
                    end_at=row.end_at,
                    operators=3,
                    technicians=2,
                ),
            )

    # It waits at the first shift (lower id), before holding anything of its own.
    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(change_the_second).result()


def test_a_mission_shift_cannot_take_its_partners_tool(
    session: Session, office: TestClient, mission: Mission
) -> None:
    response = put(session, office, mission.shift_ids[0], tool_id=TOOL_3B)

    assert response.json() == {"code": "same_tool_in_mission"}


def test_hours_that_cut_the_partners_flight_are_refused(
    session: Session, office: TestClient, mission: Mission
) -> None:
    # The other shift lands at 14:00.
    response = put(
        session,
        office,
        mission.shift_ids[0],
        landing_at=(REPORT + timedelta(hours=3)).isoformat(),
        end_at=(REPORT + timedelta(hours=4)).isoformat(),
    )

    assert response.json() == {"code": "partner_flight_outside_hours"}


def test_removing_a_shared_lead_empties_both_shifts(
    session: Session, office: TestClient, mission: Mission
) -> None:
    first_id, second_id = mission.shift_ids
    leader = mission.leader
    slot_id = office.get(f"/shifts/{first_id}").json()["positions"][0]["slot_id"]

    response = office.delete(
        f"/shifts/{first_id}/positions/{slot_id}/person", params={"employee_id": leader.id}
    )

    assert [s["id"] for s in response.json()] == [first_id, second_id]
    assert on_shift(office, first_id)[0] is None
    assert on_shift(office, second_id)[0] is None


# Removing a person


def test_removing_checks_who_is_there(session: Session, office: TestClient, boss: Employee) -> None:
    shift = create(office)
    aviv = person(session, "aviv")
    assign(session, boss, shift["id"], aviv)
    first, second = office.get(f"/shifts/{shift['id']}").json()["positions"][:2]
    url = f"/shifts/{shift['id']}/positions/{first['slot_id']}/person"

    wrong = office.delete(url, params={"employee_id": boss.id})
    empty = office.delete(
        f"/shifts/{shift['id']}/positions/{second['slot_id']}/person",
        params={"employee_id": aviv.id},
    )

    assert (wrong.status_code, wrong.json()) == (409, {"code": "stale_data"})
    assert (empty.status_code, empty.json()) == (404, {"code": "not_found"})
    assert on_shift(office, shift["id"])[0] == "aviv"


# Vehicles


@pytest.fixture
def dmax(session: Session, boss: Employee) -> Vehicle:
    vehicle = vehicles.create_vehicle(
        session,
        boss,
        name="D-Max 334",
        plate_number="12-345-67",
        license_required=VehicleLicense.C1,
        km=1000,
    )
    session.commit()
    return vehicle


def test_replaces_the_vehicles(session: Session, office: TestClient, dmax: Vehicle) -> None:
    shift = create(office)
    url = f"/shifts/{shift['id']}/vehicles"

    first = office.put(url, json={"version": 1, "vehicles": [{"vehicle_id": dmax.id}]}).json()
    # The same vehicle may stay while others are added.
    second = office.put(
        url,
        json={
            "version": first["version"],
            "vehicles": [{"vehicle_id": dmax.id}, {"vehicle_id": SHIFT_CAR_ID, "note": "spare"}],
        },
    ).json()

    assert [v["vehicle_name"] for v in first["vehicles"]] == ["D-Max 334"]
    assert [(v["vehicle_name"], v["note"]) for v in second["vehicles"]] == [
        ("D-Max 334", None),
        ("shift car", "spare"),
    ]
    assert second["version"] > first["version"] > shift["version"]


def test_the_same_vehicle_twice_is_refused(
    session: Session, office: TestClient, dmax: Vehicle
) -> None:
    shift = create(office)
    choice = {"vehicle_id": dmax.id}

    response = office.put(
        f"/shifts/{shift['id']}/vehicles", json={"version": 1, "vehicles": [choice, choice]}
    )

    assert response.json() == {"code": "vehicle_twice"}
    assert len(office.get(f"/shifts/{shift['id']}").json()["vehicles"]) == 1


def test_details_and_vehicles_are_saved_together(
    session: Session, office: TestClient, dmax: Vehicle
) -> None:
    shift = create(office)
    cars = [{"vehicle_id": dmax.id, "note": "operating trailer"}]

    change = put(session, office, shift["id"], project_number="277", notes="n", vehicles=cars)

    assert change.status_code == 200, change.json()
    saved = office.get(f"/shifts/{shift['id']}").json()
    assert (saved["project_number"], saved["notes"]) == ("277", "n")
    assert [(v["vehicle_id"], v["note"]) for v in saved["vehicles"]] == [
        (dmax.id, "operating trailer")
    ]


def test_the_sequence_type_changes_only_when_given(session: Session, office: TestClient) -> None:
    shift = create(office)

    assert put(session, office, shift["id"], sequence_type="ground").status_code == 200
    # A form that does not send it leaves it alone.
    assert put(session, office, shift["id"], notes="n").status_code == 200

    assert office.get(f"/shifts/{shift['id']}").json()["sequence_type"] == "ground"


def test_nothing_is_saved_when_the_vehicles_are_refused(
    session: Session, office: TestClient, dmax: Vehicle
) -> None:
    shift = create(office)
    twice = [{"vehicle_id": dmax.id}, {"vehicle_id": dmax.id}]

    change = put(session, office, shift["id"], notes="not saved", vehicles=twice)

    assert change.json() == {"code": "vehicle_twice"}
    assert office.get(f"/shifts/{shift['id']}").json()["notes"] is None


# Two things at the same time, and permission


def test_nobody_can_be_assigned_while_a_shift_is_being_changed(
    session: Session, office: TestClient, boss: Employee
) -> None:
    shift_id = create(office)["id"]
    aviv = person(session, "aviv")
    shift = session.get_one(ShiftDemand, shift_id)
    session.refresh(shift)
    slot_id = slot_of(shift).id
    details = shift_changes.Details(
        tool=session.get_one(Tool, TOOL_3B),
        location=shift.location,
        report_at=shift.report_at,
        takeoff_at=shift.takeoff_at,
        landing_at=shift.landing_at,
        end_at=shift.end_at,
        operators=3,
        technicians=2,
    )
    shift_changes.change_shift(session, boss, shift, details)  # not committed yet

    def assign_elsewhere() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            assignments.assign(
                other,
                other.get_one(Employee, boss.id),
                other.get_one(RosterSlot, slot_id),
                other.get_one(Employee, aviv.id),
            )

    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(assign_elsewhere).result()


def test_the_service_checks_permission(session: Session, boss: Employee) -> None:
    shift = shifts.create_shift(
        session,
        boss,
        location="base",
        tool=session.get_one(Tool, TOOL_2C),
        operators=1,
        technicians=1,
        report_at=REPORT,
        takeoff_at=REPORT,
        landing_at=REPORT,
        end_at=REPORT + timedelta(hours=1),
    )
    worker = person(session, "dana", permission_role=PermissionRole.EMPLOYEE)

    with pytest.raises(NotAManagerError):
        shift_changes.replace_vehicles(session, worker, shift, [])


@pytest.mark.parametrize(
    ("report", "end", "lasts"),
    [
        # Israel moves to summer time on 26 March 2027: one hour is skipped.
        ("2027-03-25T22:00:00+02:00", "2027-03-26T06:00:00+03:00", 7),
        # And back on 31 October 2027: one hour happens twice.
        ("2027-10-30T22:00:00+03:00", "2027-10-31T06:00:00+02:00", 9),
    ],
)
def test_a_shift_on_a_night_the_clocks_change(
    session: Session, office: TestClient, boss: Employee, report: str, end: str, lasts: int
) -> None:
    times = {"report_at": report, "takeoff_at": report, "landing_at": end, "end_at": end}
    shift = create(office, **times)
    aviv = person(session, "aviv")
    assign(session, boss, shift["id"], aviv)

    shown = office.get(f"/shifts/{shift['id']}").json()
    start, finish = (datetime.fromisoformat(shown[key]) for key in ("report_at", "end_at"))

    assert (shown["report_at"], shown["end_at"]) == (report, end)
    assert finish - start == timedelta(hours=lasts)
    # A shift starting exactly when this one ends is not an overlap.
    following = create(
        office,
        report_at=end,
        takeoff_at=end,
        landing_at=(finish + timedelta(hours=2)).isoformat(),
        end_at=(finish + timedelta(hours=2)).isoformat(),
    )
    assign(session, boss, following["id"], aviv)
