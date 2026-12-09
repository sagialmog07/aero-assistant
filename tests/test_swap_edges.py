"""Edge cases of swap approval and scramble messages: what changed between a volunteer
and the approval, and a lead shared between the two shifts of a mission.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, SwapRequest, UserAccount
from tests.factories import TOOL_3B
from tests.test_scramble import add_shift, operator, technician, told
from tests.test_swaps import Crew, client_of, clock, crew, office, place, publish, request_id
from tests.test_users_api import NEW_SHIFT

__all__ = ["clock", "crew", "office"]  # the fixtures this file uses

pytestmark = pytest.mark.usefixtures("shift_car")


def volunteered(session: Session, crew: Crew, name: str = "pilot") -> tuple[int, UserAccount]:
    account = operator(session, name)
    swap = request_id(crew)
    with client_of(name) as client:
        assert client.put(f"/swaps/{swap}/volunteer").status_code == 204
    return swap, account


def lead_of(session: Session, shift_id: int) -> int | None:
    session.expire_all()
    return session.scalar(
        select(Assignment.employee_id).where(
            Assignment.shift_demand_id == shift_id,
            Assignment.job_role == "operator",
            Assignment.position == 1,
        )
    )


def refused(session: Session, office: TestClient, crew: Crew, swap: int, who: UserAccount) -> str:
    """Approve, expect a refusal, and check that nothing changed. Returns the code."""
    response = office.post(f"/swaps/{swap}/approve", json={"employee_id": who.employee_id})

    assert response.status_code == 409, response.text
    assert lead_of(session, crew.shift_id) == crew.asker.employee_id
    assert session.scalars(select(SwapRequest.status)).one() == "open"
    assert told(session, "swap_approved") == set()
    code: str = response.json()["code"]
    return code


def test_a_volunteer_who_has_since_left_cannot_be_approved(
    session: Session, office: TestClient, crew: Crew
) -> None:
    swap, pilot = volunteered(session, crew)
    assert office.post(f"/users/{pilot.id}/deactivate").status_code == 200

    assert refused(session, office, crew, swap, pilot) == "employee_deactivated"


def test_a_volunteer_who_has_since_taken_a_clashing_shift_cannot_be_approved(
    session: Session, office: TestClient, crew: Crew
) -> None:
    swap, pilot = volunteered(session, crew)
    place(office, add_shift(office, operators=1, technicians=1), pilot, "operator", 1)

    assert refused(session, office, crew, swap, pilot) == "overlap"


def test_a_swap_never_empties_the_other_shift_of_a_shared_lead(
    session: Session, office: TestClient
) -> None:
    both: dict[str, Any] = {"operator_3b": True}
    asker = operator(session, "asker", **both)
    pilot = operator(session, "pilot", **both)
    first = add_shift(office, operators=1, technicians=1)
    second = add_shift(office, operators=1, technicians=1, tool_id=TOOL_3B)
    linked = office.post("/missions", json={"shift_ids": [first["id"], second["id"]]})
    assert linked.status_code in (200, 201), linked.text
    place(office, first, asker, "operator", 1)
    slot = next(p for p in second["positions"] if p["job_role"] == "operator")
    shared = office.post(
        f"/shifts/{second['id']}/positions/{slot['slot_id']}/shared-lead",
        json={"employee_id": asker.employee_id},
    )
    assert shared.status_code == 200, shared.text
    publish(session)
    with client_of("asker") as client:
        swap = client.post("/swaps", json={"shift_id": first["id"]}).json()["id"]
    with client_of("pilot") as client:
        assert client.put(f"/swaps/{swap}/volunteer").status_code == 204

    response = office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})

    assert lead_of(session, second["id"]) == asker.employee_id
    assert lead_of(session, first["id"]) == asker.employee_id
    assert (response.status_code, response.json()["code"]) == (409, "remove_shared_lead_first")
    # Once the manager has taken the shared lead off, the swap goes through.
    removed = office.delete(
        f"/shifts/{second['id']}/positions/{slot['slot_id']}/person",
        params={"employee_id": asker.employee_id},
    )
    assert removed.status_code == 200, removed.text
    again = office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})
    assert again.status_code == 204, again.text
    assert lead_of(session, first["id"]) == pilot.employee_id


def test_someone_already_on_a_shift_is_not_told_it_became_a_scramble(
    session: Session, office: TestClient
) -> None:
    on_it = operator(session, "on_it")
    operator(session, "other")
    technician(session, "mechanic")  # not a lead, and the only technician position is
    shift = add_shift(office, operators=2, technicians=1)
    place(office, shift, on_it, "operator", 1)
    current = office.get(f"/shifts/{shift['id']}").json()
    body = {k: v for k, v in NEW_SHIFT.items() if k not in ("vehicles", "shift_type_id")}

    changed = office.put(
        f"/shifts/{shift['id']}",
        json=body
        | {"operators": 2, "technicians": 1, "version": current["version"], "is_scramble": True},
    )

    assert changed.status_code == 200, changed.text
    assert told(session) == {"other"}
