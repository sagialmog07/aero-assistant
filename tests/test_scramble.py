"""A scramble shift: who is told at once, and who is free to ring."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Employee,
    EmployeeConstraint,
    Notification,
    PermissionRole,
    UserAccount,
)
from tests.factories import CANCEL_BODY
from tests.test_users_api import NEW_SHIFT, NOW, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

REPORT = datetime.fromisoformat(NEW_SHIFT["report_at"])
END = datetime.fromisoformat(NEW_SHIFT["end_at"])


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def operator(session: Session, name: str, **changes: Any) -> UserAccount:
    fields: dict[str, Any] = {"operator_2c": True, "is_shift_manager": True, "shifts_per_week": 3}
    return new_user(session, name, **(fields | changes))


def technician(session: Session, name: str, **changes: Any) -> UserAccount:
    fields: dict[str, Any] = {
        "is_operator": False,
        "is_technician": True,
        "technician_2c": True,
        "shifts_per_week": 3,
    }
    return new_user(session, name, **(fields | changes))


def add_shift(office: TestClient, **changes: Any) -> dict[str, Any]:
    response = office.post("/shifts", json=NEW_SHIFT | changes)
    assert response.status_code == 201, response.json()
    result: dict[str, Any] = response.json()
    return result


def told(session: Session, kind: str = "scramble_shift") -> set[str]:
    """First names of everyone with this kind of message."""
    query = (
        select(Employee.first_name)
        .join(Notification, Notification.employee_id == Employee.id)
        .where(Notification.kind == kind)
    )
    return set(session.scalars(query))


def block(session: Session, account: UserAccount, start: datetime, end: datetime) -> None:
    assert account.employee_id is not None
    session.add(
        EmployeeConstraint(
            employee_id=account.employee_id,
            start_at=start,
            end_at=end,
            reason="private reason",
            last_edited_by_id=account.employee_id,
            set_by_manager=True,
        )
    )
    session.commit()


# Who is told


def test_everyone_certified_for_the_tool_is_told_even_with_a_constraint(
    session: Session, office: TestClient
) -> None:
    operator(session, "pilot")
    technician(session, "mechanic")
    busy = operator(session, "busy")
    block(session, busy, REPORT - timedelta(hours=1), END)

    add_shift(office, is_scramble=True)

    assert told(session) == {"pilot", "mechanic", "busy"}


def test_the_uncertified_the_departed_managers_and_the_creator_are_not_told(
    session: Session, office: TestClient
) -> None:
    operator(session, "pilot")
    operator(session, "other_tool", operator_2c=False, operator_3b=True)
    operator(session, "helper", permission_role=PermissionRole.MANAGER)
    gone = operator(session, "gone")
    employee = session.get_one(Employee, gone.employee_id)
    employee.deactivated_at, employee.deactivated_by_id = NOW, 1
    session.commit()

    add_shift(office, is_scramble=True)

    assert told(session) == {"pilot"}


def test_a_scramble_shift_is_told_with_only_where_when_and_what(
    session: Session, office: TestClient
) -> None:
    pilot = operator(session, "pilot")
    block(session, pilot, REPORT - timedelta(hours=1), END)

    shift = add_shift(office, is_scramble=True)

    [message] = session.scalars(select(Notification).where(Notification.kind == "scramble_shift"))
    assert message.params == {
        "shift_id": shift["id"],
        "location": "base",
        "report_at": "2027-01-12T08:00:00+02:00",
        "end_at": "2027-01-12T16:00:00+02:00",
        "tool_name": "2C",
    }
    assert "private reason" not in str(message.params)


def test_only_those_who_fit_a_position_nobody_holds_are_told(
    session: Session, office: TestClient
) -> None:
    operator(session, "lead_op")
    operator(session, "plain_op", is_shift_manager=False)
    technician(session, "plain_tech")
    technician(session, "lead_tech", is_technical_lead=True)

    # One operator and one technician needed: the lead positions only.
    add_shift(office, operators=1, technicians=1, is_scramble=True)

    assert told(session) == {"lead_op", "lead_tech"}


def test_a_position_already_held_tells_nobody_for_it(session: Session, office: TestClient) -> None:
    operator(session, "lead_op")
    holder = technician(session, "holder", is_technical_lead=True)
    technician(session, "other_lead", is_technical_lead=True)
    shift = add_shift(office, operators=1, technicians=1)
    slot = next(p for p in shift["positions"] if p["job_role"] == "technician")
    assert (
        office.post(
            f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
            json={"employee_id": holder.employee_id},
        ).status_code
        == 200
    )
    body = {k: v for k, v in NEW_SHIFT.items() if k not in ("vehicles", "shift_type_id")}

    response = office.put(
        f"/shifts/{shift['id']}",
        json=body
        | {"version": shift["version"], "operators": 1, "technicians": 1}
        | {"is_scramble": True},
    )

    assert response.status_code == 200, response.json()
    assert told(session) == {"lead_op"}


def test_an_ordinary_shift_tells_nobody(session: Session, office: TestClient) -> None:
    operator(session, "pilot")

    shift = add_shift(office)

    assert shift["is_scramble"] is False
    assert told(session) == set()


def test_a_shift_that_has_started_tells_nobody(session: Session, office: TestClient) -> None:
    operator(session, "pilot")
    gone = {
        name: (datetime.fromisoformat(NEW_SHIFT[name]) - timedelta(days=30)).isoformat()
        for name in ("report_at", "takeoff_at", "landing_at", "end_at")
    }

    add_shift(office, is_scramble=True, **gone)

    assert told(session) == set()


def test_turning_a_shift_into_a_scramble_tells_once(session: Session, office: TestClient) -> None:
    operator(session, "pilot")
    shift = add_shift(office)
    body = {k: v for k, v in NEW_SHIFT.items() if k not in ("vehicles", "shift_type_id")}

    def change(**more: Any) -> dict[str, Any]:
        current = office.get(f"/shifts/{shift['id']}").json()
        response = office.put(
            f"/shifts/{shift['id']}", json=body | {"version": current["version"]} | more
        )
        assert response.status_code == 200, response.json()
        result: dict[str, Any] = response.json()["shifts"][0]
        return result

    assert change()["is_scramble"] is False
    assert told(session) == set()
    assert change(is_scramble=True)["is_scramble"] is True
    assert told(session) == {"pilot"}
    # Left out it stays a scramble, and saving it again tells nobody twice.
    assert change()["is_scramble"] is True
    assert change(is_scramble=True)["is_scramble"] is True
    assert len(session.scalars(select(Notification)).all()) == 1  # once, not three times


# Who is free to ring


def free(office: TestClient, shift: dict[str, Any]) -> dict[tuple[str, int], list[str]]:
    response = office.get(f"/shifts/{shift['id']}/free")
    assert response.status_code == 200, response.json()
    return {
        (position["job_role"], position["position"]): [p["first_name"] for p in position["people"]]
        for position in response.json()
    }


def test_the_free_people_are_listed_by_position(session: Session, office: TestClient) -> None:
    operator(session, "lead")
    operator(session, "plain", is_shift_manager=False)
    technician(session, "mechanic")
    technician(session, "tech_lead", is_technical_lead=True)

    found = free(office, add_shift(office, is_scramble=True))

    assert found[("operator", 1)] == ["lead"]
    assert found[("operator", 2)] == ["lead", "plain"]
    assert found[("technician", 1)] == ["tech_lead"]
    assert found[("technician", 2)] == ["mechanic", "tech_lead"]


def test_someone_with_a_constraint_or_a_clashing_shift_is_not_free(
    session: Session, office: TestClient
) -> None:
    operator(session, "free")
    busy = operator(session, "busy")
    block(session, busy, REPORT, END)
    taken = operator(session, "taken")
    shift = add_shift(office, is_scramble=True)
    other = add_shift(office, is_scramble=True)
    slot = next(p for p in other["positions"] if (p["job_role"], p["position"]) == ("operator", 1))
    assert (
        office.post(
            f"/shifts/{other['id']}/positions/{slot['slot_id']}/person",
            json={"employee_id": taken.employee_id},
        ).status_code
        == 200
    )

    assert free(office, shift)[("operator", 1)] == ["free"]


def test_a_filled_position_is_not_listed(session: Session, office: TestClient) -> None:
    pilot = operator(session, "pilot")
    shift = add_shift(office, is_scramble=True)
    slot = next(p for p in shift["positions"] if (p["job_role"], p["position"]) == ("operator", 1))
    office.post(
        f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
        json={"employee_id": pilot.employee_id},
    )

    assert ("operator", 1) not in free(office, shift)


def test_a_cancelled_shift_has_nobody_to_ring(session: Session, office: TestClient) -> None:
    operator(session, "pilot")
    shift = add_shift(office, is_scramble=True)
    office.post(
        f"/shifts/{shift['id']}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )

    response = office.get(f"/shifts/{shift['id']}/free")

    assert (response.status_code, response.json()) == (409, {"code": "shift_cancelled"})


def test_a_worker_cannot_create_a_scramble_or_see_who_is_free(
    session: Session, office: TestClient
) -> None:
    shift = add_shift(office, is_scramble=True)
    new_user(session, "worker")

    with new_client() as client:
        assert log_in(client, "worker").status_code == 200
        assert client.post("/shifts", json=NEW_SHIFT | {"is_scramble": True}).status_code == 403
        assert client.get(f"/shifts/{shift['id']}/free").status_code == 403
