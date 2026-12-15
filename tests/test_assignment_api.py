"""Putting people on shifts by hand, short breaks, and two-platform missions."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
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
from app.models import Assignment, AuditEntry, Employee, PermissionRole, RosterSlot
from app.services import audit, calendar
from app.services.planning import constraints
from app.services.rostering import assignments
from tests.factories import CANCEL_BODY, TOOL_3B, make_employee
from tests.test_missions import EVERYTHING
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

# NEW_SHIFT runs on 12 January from 08:00 to 16:00.
REPORT = datetime(2027, 1, 12, 8, 0, tzinfo=LOCAL_ZONE)
END = REPORT + timedelta(hours=8)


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
    employee = make_employee(
        first_name=name, work_email=f"{name}@example.com", **(EVERYTHING | overrides)
    )
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def aviv(session: Session) -> Employee:
    return person(session, "aviv")


def create(office: TestClient, start: datetime = REPORT, **overrides: Any) -> dict[str, Any]:
    """A shift of eight hours starting at `start`."""
    end = start + timedelta(hours=8)
    times = {
        "report_at": start.isoformat(),
        "takeoff_at": start.isoformat(),
        "landing_at": end.isoformat(),
        "end_at": end.isoformat(),
    }
    response = office.post("/shifts", json=NEW_SHIFT | times | overrides)
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def url(shift: dict[str, Any], index: int = 0, what: str = "person") -> str:
    """Positions are ordered: operator 1, operator 2, technician 1, technician 2."""
    return f"/shifts/{shift['id']}/positions/{shift['positions'][index]['slot_id']}/{what}"


def put_on(
    office: TestClient, shift: dict[str, Any], who: Employee, index: int = 0, **flags: bool
) -> Response:
    response: Response = office.post(url(shift, index), json={"employee_id": who.id} | flags)
    return response


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def names(office: TestClient, shift: dict[str, Any]) -> list[str | None]:
    positions = office.get(f"/shifts/{shift['id']}").json()["positions"]
    return [None if p["person"] is None else p["person"]["first_name"] for p in positions]


# Assigning


def test_puts_a_person_on_a_position(office: TestClient, aviv: Employee) -> None:
    shift = create(office)

    response = put_on(office, shift, aviv)

    assert response.status_code == 200, response.json()
    assert response.json()["positions"][0]["person"]["first_name"] == "aviv"
    assert names(office, shift) == ["aviv", None, None, None]


def test_a_taken_position_must_be_emptied_first(
    session: Session, office: TestClient, aviv: Employee
) -> None:
    shift = create(office)
    put_on(office, shift, aviv)

    response = put_on(office, shift, person(session, "noa"))

    assert code(response) == (409, "position_taken")
    assert names(office, shift)[0] == "aviv"


@pytest.mark.parametrize(
    ("overrides", "index"),
    [
        ({"operator_2c": False}, 1),  # not certified for the platform
        ({"is_shift_manager": False}, 0),  # not flagged for the lead position
        (
            {
                "is_technician": False,
                "technician_2c": False,
                "technician_3b": False,
                "is_technical_lead": False,
            },
            3,
        ),  # wrong job role
    ],
)
def test_an_unqualified_person_is_refused_even_when_confirmed(
    session: Session, office: TestClient, overrides: dict[str, Any], index: int
) -> None:
    shift = create(office)

    response = put_on(
        office,
        shift,
        person(session, "noa", **overrides),
        index,
        confirm_unavailable=True,
        confirm_short_break=True,
        worker_agreed=True,
    )

    assert code(response) == (409, "not_qualified")


def test_a_deactivated_person_is_refused(
    session: Session, office: TestClient, aviv: Employee, boss: Employee
) -> None:
    shift = create(office)
    aviv.deactivated_at, aviv.deactivated_by_id = REPORT, boss.id
    session.commit()

    assert code(put_on(office, shift, aviv)) == (409, "employee_deactivated")


def test_two_shifts_at_once_are_refused(office: TestClient, aviv: Employee) -> None:
    first = create(office)
    second = create(office, REPORT + timedelta(hours=4))
    put_on(office, first, aviv)

    response = put_on(
        office,
        second,
        aviv,
        confirm_unavailable=True,
        confirm_short_break=True,
        worker_agreed=True,
    )

    assert code(response) == (409, "overlap")


def test_a_cancelled_shift_is_refused(office: TestClient, aviv: Employee) -> None:
    shift = create(office)
    office.post(
        f"/shifts/{shift['id']}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )

    assert code(put_on(office, shift, aviv)) == (409, "shift_cancelled")


def test_unknown_shift_position_or_person(office: TestClient, aviv: Employee) -> None:
    shift, other = create(office), create(office, REPORT + timedelta(days=3))
    foreign = f"/shifts/{shift['id']}/positions/{other['positions'][0]['slot_id']}/person"

    wrong_slot = office.post(foreign, json={"employee_id": aviv.id})
    nobody = office.post(url(shift), json={"employee_id": 999999})
    no_shift = office.post("/shifts/999999/positions/1/person", json={"employee_id": aviv.id})

    assert [code(r) for r in (wrong_slot, nobody, no_shift)] == [(404, "not_found")] * 3


# Constraints and absences


def test_a_constraint_needs_the_managers_confirmation(
    session: Session, office: TestClient, aviv: Employee, boss: Employee
) -> None:
    shift = create(office)
    constraints.add_constraint(
        session,
        boss,
        employee_id=aviv.id,
        start_at=REPORT,
        end_at=REPORT + timedelta(hours=2),
        reason="doctor",
    )
    calendar.add_absence(
        session,
        boss,
        employee_id=aviv.id,
        start_at=REPORT + timedelta(hours=3),
        end_at=REPORT + timedelta(hours=4),
        reason="course",
    )
    session.commit()

    warned = put_on(office, shift, aviv)

    assert code(warned) == (409, "needs_confirmation")
    details = warned.json()["details"]
    assert [(c["kind"], c["reason"]) for c in details["conflicts"]] == [
        ("constraint", "doctor"),
        ("absence", "course"),
    ]
    assert details["short_breaks"] == []
    assert names(office, shift)[0] is None
    assert put_on(office, shift, aviv, confirm_unavailable=True).status_code == 200


# Short breaks


@pytest.mark.parametrize(
    ("rest_hours", "level"),
    [(0, "red"), (4, "red"), (5.99, "red"), (6, "yellow"), (11.99, "yellow")],
)
@pytest.mark.parametrize("side", ["before", "after"])
def test_a_short_break_is_warned_by_colour(
    office: TestClient, aviv: Employee, rest_hours: float, level: str, side: str
) -> None:
    shift = create(office)
    rest = timedelta(hours=rest_hours)
    start = END + rest if side == "after" else REPORT - rest - timedelta(hours=8)
    neighbour = create(office, start)
    put_on(office, neighbour, aviv)

    response = put_on(office, shift, aviv)

    assert code(response) == (409, "needs_confirmation")
    [found] = response.json()["details"]["short_breaks"]
    assert (found["other_shift_id"], found["level"]) == (neighbour["id"], level)
    assert found["minutes"] == int(rest.total_seconds() // 60)


@pytest.mark.parametrize("rest_hours", [12, 20])
def test_a_long_enough_break_needs_nothing(
    office: TestClient, aviv: Employee, rest_hours: int
) -> None:
    shift = create(office)
    put_on(office, create(office, END + timedelta(hours=rest_hours)), aviv)

    assert put_on(office, shift, aviv).status_code == 200


@pytest.mark.parametrize(
    "flags",
    [
        {"confirm_short_break": True},  # the worker did not agree
        {"worker_agreed": True},  # the manager did not confirm
        {"confirm_unavailable": True},  # confirming a constraint does not cover a break
    ],
)
def test_a_short_break_needs_the_manager_and_the_worker(
    office: TestClient, aviv: Employee, flags: dict[str, bool]
) -> None:
    shift = create(office)
    put_on(office, create(office, END + timedelta(hours=4)), aviv)

    response = put_on(office, shift, aviv, **flags)

    assert code(response) == (409, "needs_confirmation")
    assert names(office, shift)[0] is None


def test_an_approved_short_break_is_recorded(
    session: Session, office: TestClient, aviv: Employee, boss: Employee
) -> None:
    shift = create(office)
    neighbour = create(office, END + timedelta(hours=4))
    put_on(office, neighbour, aviv)
    approvals = select(AuditEntry).where(AuditEntry.action == audit.Action.SHORT_BREAK_APPROVED)
    assert session.scalars(approvals).all() == []

    response = put_on(office, shift, aviv, confirm_short_break=True, worker_agreed=True)

    assert response.status_code == 200
    entry = session.scalars(approvals).one()
    assert (entry.action, entry.actor_id, entry.subject_id) == (
        audit.Action.SHORT_BREAK_APPROVED,
        boss.id,
        shift["id"],
    )
    assert entry.after == {
        "employee_id": aviv.id,
        "worker_agreed": True,
        "breaks": [{"other_shift_id": neighbour["id"], "minutes": 240, "level": "red"}],
    }


def test_all_warnings_come_together(
    session: Session, office: TestClient, aviv: Employee, boss: Employee
) -> None:
    shift = create(office)
    put_on(office, create(office, END + timedelta(hours=8)), aviv)
    constraints.add_constraint(
        session,
        boss,
        employee_id=aviv.id,
        start_at=REPORT,
        end_at=REPORT + timedelta(hours=1),
        reason="doctor",
    )
    session.commit()

    details = put_on(office, shift, aviv).json()["details"]

    assert [c["reason"] for c in details["conflicts"]] == ["doctor"]
    assert [b["level"] for b in details["short_breaks"]] == ["yellow"]
    assert (
        put_on(
            office,
            shift,
            aviv,
            confirm_unavailable=True,
            confirm_short_break=True,
            worker_agreed=True,
        ).status_code
        == 200
    )


def test_new_hours_report_the_short_breaks_they_create(office: TestClient, aviv: Employee) -> None:
    shift = create(office)
    far = create(office, END + timedelta(hours=20))
    put_on(office, shift, aviv)
    put_on(office, far, aviv)
    current = office.get(f"/shifts/{far['id']}").json()
    start = END + timedelta(hours=8)
    end = start + timedelta(hours=8)

    response = office.put(
        f"/shifts/{far['id']}",
        json={
            "version": current["version"],
            "tool_id": 1,
            "location": "base",
            "report_at": start.isoformat(),
            "takeoff_at": start.isoformat(),
            "landing_at": end.isoformat(),
            "end_at": end.isoformat(),
            "operators": 2,
            "technicians": 2,
        },
    )

    [asked] = response.json()["to_ask"]
    assert [(b["other_shift_id"], b["level"]) for b in asked["short_breaks"]] == [
        (shift["id"], "yellow")
    ]


def test_two_assignments_of_one_person_take_turns(
    session: Session, office: TestClient, aviv: Employee, boss: Employee
) -> None:
    first = create(office)
    second = create(office, END + timedelta(hours=4))
    first_slot = session.get_one(RosterSlot, first["positions"][0]["slot_id"])
    second_slot_id = second["positions"][0]["slot_id"]
    assignments.assign(session, boss, first_slot, aviv)  # not committed yet

    def assign_the_other() -> None:
        with Session(get_engine()) as other:
            other.execute(text("SET lock_timeout = '500ms'"))
            assignments.assign(
                other,
                other.get_one(Employee, boss.id),
                other.get_one(RosterSlot, second_slot_id),
                other.get_one(Employee, aviv.id),
            )

    # Without waiting, it would not see the first assignment and its short break.
    with ThreadPoolExecutor() as pool, pytest.raises(DBAPIError, match="lock timeout"):
        pool.submit(assign_the_other).result()


# Missions and the shared lead


def link(office: TestClient, first: dict[str, Any], second: dict[str, Any]) -> Response:
    response: Response = office.post("/missions", json={"shift_ids": [first["id"], second["id"]]})
    return response


def test_links_and_unlinks_two_shifts(office: TestClient) -> None:
    first, second = create(office), create(office, tool_id=TOOL_3B)

    linked = link(office, first, second)

    assert linked.status_code == 201, linked.json()
    [mission_id] = {shift["joint_mission_id"] for shift in linked.json()}
    assert mission_id is not None
    unlinked = office.delete(f"/missions/{mission_id}")
    assert [shift["joint_mission_id"] for shift in unlinked.json()] == [None, None]
    assert code(office.delete(f"/missions/{mission_id}")) == (404, "not_found")


@pytest.mark.parametrize(
    ("overrides", "start", "problem"),
    [
        ({}, REPORT, "same_tool"),
        ({"tool_id": 2}, REPORT + timedelta(hours=1), "hours_differ"),
    ],
)
def test_shifts_that_do_not_match_cannot_be_linked(
    office: TestClient, overrides: dict[str, Any], start: datetime, problem: str
) -> None:
    first = create(office)

    assert code(link(office, first, create(office, start, **overrides))) == (409, problem)


def test_a_linked_or_cancelled_shift_cannot_be_linked(office: TestClient) -> None:
    first, second = create(office), create(office, tool_id=TOOL_3B)
    link(office, first, second)
    third = create(office, tool_id=TOOL_3B)
    cancelled = create(office, tool_id=TOOL_3B)
    office.post(f"/shifts/{cancelled['id']}/cancel", params={"version": 1}, json=CANCEL_BODY)
    fourth = create(office)

    assert code(link(office, first, third)) == (409, "already_linked")
    assert code(link(office, fourth, cancelled)) == (409, "shift_cancelled")


def test_one_shift_cannot_be_linked_to_itself(office: TestClient) -> None:
    shift = create(office)

    assert code(link(office, shift, shift)) == (409, "same_tool")


@pytest.fixture
def pair(office: TestClient, aviv: Employee) -> tuple[dict[str, Any], dict[str, Any]]:
    """A mission in which Aviv is the shift manager of the first shift."""
    first, second = create(office), create(office, tool_id=TOOL_3B)
    link(office, first, second)
    put_on(office, first, aviv)
    return first, second


def share(office: TestClient, shift: dict[str, Any], who: Employee, index: int = 0) -> Response:
    response: Response = office.post(url(shift, index, "shared-lead"), json={"employee_id": who.id})
    return response


def test_a_manager_approves_a_shared_lead(
    session: Session,
    office: TestClient,
    aviv: Employee,
    boss: Employee,
    pair: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    first, second = pair
    # Without approval the second position is simply an overlap.
    assert code(put_on(office, second, aviv)) == (409, "overlap")

    response = share(office, second, aviv)

    assert response.status_code == 200, response.json()
    assert names(office, second)[0] == "aviv"
    copy = session.scalars(select(Assignment).where(Assignment.shared_with_id.is_not(None))).one()
    assert copy.approved_by_id == boss.id
    mission_id = office.get(f"/shifts/{first['id']}").json()["joint_mission_id"]
    assert code(office.delete(f"/missions/{mission_id}")) == (409, "remove_shared_lead_first")


def test_only_the_same_lead_role_may_be_shared(
    office: TestClient, aviv: Employee, pair: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    second = pair[1]

    assert code(share(office, second, aviv, 1)) == (409, "not_a_lead_position")
    assert code(share(office, second, aviv, 2)) == (409, "different_role")


def test_sharing_needs_the_person_on_the_other_shift(
    session: Session, office: TestClient, pair: tuple[dict[str, Any], dict[str, Any]]
) -> None:
    noa = person(session, "noa")
    alone = create(office, REPORT + timedelta(days=3))

    assert code(share(office, pair[1], noa)) == (409, "not_the_same_mission")
    assert code(share(office, alone, noa)) == (409, "not_the_same_mission")


def test_a_taken_lead_position_cannot_be_shared_into(
    session: Session,
    office: TestClient,
    aviv: Employee,
    pair: tuple[dict[str, Any], dict[str, Any]],
) -> None:
    put_on(office, pair[1], person(session, "noa"))

    assert code(share(office, pair[1], aviv)) == (409, "position_taken")
