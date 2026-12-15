"""Swap requests: who may ask, who is told, who may volunteer, and the manager's approval."""

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    AuditEntry,
    Employee,
    EmployeeConstraint,
    Notification,
    PermissionRole,
    SwapRequest,
    UserAccount,
)
from app.services.planning import publication, shortfalls
from tests.factories import CANCEL_BODY
from tests.test_scramble import add_shift, block, operator, technician, told
from tests.test_users_api import NEW_SHIFT, NOW, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK = date(2027, 1, 10)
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


def client_of(name: str) -> TestClient:
    client = new_client()
    assert log_in(client, name).status_code == 200
    return client


def place(office: TestClient, shift: dict[str, Any], who: UserAccount, role: str, pos: int) -> None:
    slot = next(p for p in shift["positions"] if p["job_role"] == role and p["position"] == pos)
    response = office.post(
        f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
        json={"employee_id": who.employee_id},
    )
    assert response.status_code == 200, response.json()


def publish(session: Session) -> None:
    boss = session.scalars(select(Employee).where(Employee.first_name == "boss")).one()
    for entry in shortfalls.week_shortfalls(session, boss, WEEK):
        shortfalls.approve(
            session,
            boss,
            WEEK,
            entry.employee.id,
            contract=entry.contract,
            assignment_ids=entry.assignment_ids,
        )
    publication.publish_week(session, boss, WEEK)
    session.commit()


class Crew:
    """A published shift with a lead operator on it, and people who could replace them."""

    def __init__(self, session: Session, office: TestClient) -> None:
        self.asker = operator(session, "asker")
        self.shift = add_shift(office, operators=1, technicians=1)
        place(office, self.shift, self.asker, "operator", 1)
        self.shift_id: int = self.shift["id"]
        publish(session)

    def ask(self, **body: Any) -> Any:
        with client_of("asker") as client:
            return client.post("/swaps", json={"shift_id": self.shift_id, **body})


@pytest.fixture
def crew(session: Session, office: TestClient) -> Crew:
    return Crew(session, office)


# Asking


def test_the_person_on_a_position_may_ask_and_everyone_sees_the_badge(
    session: Session, office: TestClient, crew: Crew
) -> None:
    response = crew.ask(note="הצגה משפחתית")

    assert response.status_code == 201, response.json()
    assert response.json()["mine"] is True
    with client_of("asker") as other:
        shifts = other.get(f"/weeks/{WEEK}/public-shifts").json()
    lead = next(p for p in shifts[0]["positions"] if p["job_role"] == "operator")
    assert lead["swap_requested"] is True
    technician_slot = next(p for p in shifts[0]["positions"] if p["job_role"] == "technician")
    assert technician_slot["swap_requested"] is False


def test_somebody_not_on_the_shift_cannot_ask(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "bystander")

    with client_of("bystander") as client:
        response = client.post("/swaps", json={"shift_id": crew.shift_id})

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_an_unpublished_shift_cannot_be_swapped(session: Session, office: TestClient) -> None:
    asker = operator(session, "asker")
    shift = add_shift(office, operators=1, technicians=1)
    place(office, shift, asker, "operator", 1)

    with client_of("asker") as client:
        response = client.post("/swaps", json={"shift_id": shift["id"]})

    assert response.json()["code"] == "swap_not_published"


def test_a_cancelled_shift_cannot_be_swapped(
    session: Session, office: TestClient, crew: Crew
) -> None:
    shift = office.get(f"/shifts/{crew.shift_id}").json()
    office.post(
        f"/shifts/{crew.shift_id}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )

    # Cancelling freed the person, so the shift is no longer theirs.
    assert crew.ask().status_code == 404


def test_a_shift_that_has_started_cannot_be_swapped(
    session: Session, office: TestClient, crew: Crew, set_now: Callable[[datetime], None]
) -> None:
    set_now(REPORT + timedelta(minutes=1))

    assert crew.ask().json()["code"] == "swap_shift_over"


def test_a_position_has_one_open_request(session: Session, office: TestClient, crew: Crew) -> None:
    assert crew.ask().status_code == 201

    assert crew.ask().json()["code"] == "swap_already_open"


def test_a_note_is_limited_in_length(session: Session, office: TestClient, crew: Crew) -> None:
    assert crew.ask(note="x" * 201).status_code == 422


def test_the_suggested_person_must_be_able_to_fill_the_position(
    session: Session, office: TestClient, crew: Crew
) -> None:
    mechanic = technician(session, "mechanic")
    pilot = operator(session, "pilot", is_shift_manager=False)

    assert crew.ask(suggested_employee_id=mechanic.employee_id).json()["code"] == "swap_cannot_take"
    assert crew.ask(suggested_employee_id=pilot.employee_id).json()["code"] == "swap_cannot_take"
    assert crew.ask(suggested_employee_id=crew.asker.employee_id).status_code == 409
    assert session.scalar(select(SwapRequest.id)) is None


# Who is told


def test_everyone_qualified_for_the_position_is_told_even_with_a_constraint(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "pilot")
    busy = operator(session, "busy")
    block(session, busy, REPORT - timedelta(hours=1), END)
    operator(session, "not_lead", is_shift_manager=False)
    operator(session, "other_tool", operator_2c=False, operator_3b=True)
    technician(session, "mechanic", is_technical_lead=True)
    operator(session, "helper", permission_role=PermissionRole.MANAGER)

    crew.ask()

    assert told(session, "swap_requested") == {"pilot", "busy"}


def test_the_asker_and_people_on_the_shift_are_not_told(
    session: Session, office: TestClient
) -> None:
    asker = operator(session, "asker")
    crew_mate = operator(session, "crew_mate", is_shift_manager=False)
    shift = add_shift(office, operators=2, technicians=1)
    place(office, shift, asker, "operator", 1)
    place(office, shift, crew_mate, "operator", 2)
    publish(session)

    with client_of("asker") as client:
        assert client.post("/swaps", json={"shift_id": shift["id"]}).status_code == 201

    # A second operator position takes any certified operator, but not the two on the shift.
    assert told(session, "swap_requested") == set()


def test_the_suggested_person_gets_a_message_of_their_own(
    session: Session, office: TestClient, crew: Crew
) -> None:
    pilot = operator(session, "pilot")
    operator(session, "other")

    crew.ask(suggested_employee_id=pilot.employee_id)

    assert told(session, "swap_suggested") == {"pilot"}
    assert told(session, "swap_requested") == {"other"}


def test_a_message_has_no_private_text(session: Session, office: TestClient, crew: Crew) -> None:
    pilot = operator(session, "pilot")
    block(session, pilot, REPORT - timedelta(hours=1), END)

    crew.ask(note="private words")

    [message] = session.scalars(select(Notification).where(Notification.kind == "swap_requested"))
    assert set(message.params) == {
        "shift_id",
        "location",
        "report_at",
        "end_at",
        "tool_name",
        "request_id",
    }
    assert "private" not in str(message.params)


# Volunteering


def request_id(crew: Crew) -> int:
    return int(crew.ask().json()["id"])


def test_a_qualified_free_person_may_volunteer_and_step_back(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "pilot")
    swap = request_id(crew)

    with client_of("pilot") as client:
        assert client.put(f"/swaps/{swap}/volunteer").status_code == 204
        assert client.put(f"/swaps/{swap}/volunteer").status_code == 204  # once only
        [seen] = client.get("/swaps").json()
        assert (seen["i_volunteered"], seen["volunteer_count"], seen["volunteers"]) == (
            True,
            1,
            [],
        )
        assert client.delete(f"/swaps/{swap}/volunteer").status_code == 204
        assert client.get("/swaps").json()[0]["volunteer_count"] == 0
    assert told(session, "swap_volunteer") == {"asker", "boss"}


def test_the_server_refuses_someone_who_cannot_take_the_position(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "not_lead", is_shift_manager=False)
    technician(session, "mechanic")
    operator(session, "busy")
    elsewhere = add_shift(office, operators=1, technicians=1)
    place(
        office,
        elsewhere,
        session.scalars(select(UserAccount).where(UserAccount.username == "busy")).one(),
        "operator",
        1,
    )
    swap = request_id(crew)

    for name in ("not_lead", "mechanic", "busy", "asker"):
        with client_of(name) as client:
            response = client.put(f"/swaps/{swap}/volunteer")
            assert (response.status_code, response.json()["code"]) == (409, "swap_cannot_take")


def test_a_person_who_cannot_take_it_does_not_see_the_request(
    session: Session, office: TestClient, crew: Crew
) -> None:
    technician(session, "mechanic")
    operator(session, "pilot")
    request_id(crew)

    with client_of("mechanic") as client:
        assert client.get("/swaps").json() == []
    with client_of("pilot") as client:
        assert len(client.get("/swaps").json()) == 1
    with client_of("asker") as client:
        assert len(client.get("/swaps").json()) == 1
    assert len(office.get("/swaps").json()) == 1


def test_the_asker_and_the_manager_see_who_volunteered(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "pilot")
    swap = request_id(crew)
    with client_of("pilot") as client:
        client.put(f"/swaps/{swap}/volunteer")

    with client_of("asker") as client:
        [mine] = client.get("/swaps").json()
    [managed] = office.get("/swaps").json()

    assert [v["first_name"] for v in mine["volunteers"]] == ["pilot"]
    assert [v["first_name"] for v in managed["volunteers"]] == ["pilot"]


def test_only_the_asker_may_take_the_request_back(
    session: Session, office: TestClient, crew: Crew
) -> None:
    operator(session, "pilot")
    swap = request_id(crew)

    with client_of("pilot") as client:
        assert client.delete(f"/swaps/{swap}").status_code == 404
    with client_of("asker") as client:
        assert client.delete(f"/swaps/{swap}").status_code == 204
        assert client.get("/swaps").json() == []
    with client_of("pilot") as client:
        assert client.put(f"/swaps/{swap}/volunteer").json()["code"] == "swap_closed"


# Approval


def test_the_manager_swaps_the_two_people(session: Session, office: TestClient, crew: Crew) -> None:
    pilot = operator(session, "pilot")
    other = operator(session, "other")
    swap = request_id(crew)
    for name in ("pilot", "other"):
        with client_of(name) as client:
            client.put(f"/swaps/{swap}/volunteer")

    response = office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})

    assert response.status_code == 204, response.text
    on_lead = session.scalars(
        select(Assignment.employee_id).where(
            Assignment.shift_demand_id == crew.shift_id,
            Assignment.position == 1,
            Assignment.job_role == "operator",
        )
    ).all()
    assert on_lead == [pilot.employee_id]
    session.expire_all()
    done = session.scalars(select(SwapRequest)).one()
    assert (done.status, done.replacement_id) == ("approved", pilot.employee_id)
    assert done.closed_at is not None and done.approved_by_id is not None
    assert told(session, "swap_approved") == {"asker", "pilot"}
    assert told(session, "swap_declined") == {"other"}
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "swap_approved")).one()
    assert entry.after == {
        "requester_id": crew.asker.employee_id,
        "replacement_id": pilot.employee_id,
    }
    assert office.get("/swaps").json() == []
    assert other.employee_id is not None


def test_the_chosen_person_must_have_volunteered(
    session: Session, office: TestClient, crew: Crew
) -> None:
    pilot = operator(session, "pilot")
    swap = request_id(crew)

    response = office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})

    assert response.json()["code"] == "swap_not_a_volunteer"


def test_a_request_is_approved_once(session: Session, office: TestClient, crew: Crew) -> None:
    pilot = operator(session, "pilot")
    other = operator(session, "other")
    swap = request_id(crew)
    for name in ("pilot", "other"):
        with client_of(name) as client:
            client.put(f"/swaps/{swap}/volunteer")
    assert (
        office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id}).status_code
        == 204
    )

    second = office.post(f"/swaps/{swap}/approve", json={"employee_id": other.employee_id})

    assert (second.status_code, second.json()["code"]) == (409, "swap_closed")
    assert (
        session.scalar(
            select(Assignment.employee_id).where(
                Assignment.shift_demand_id == crew.shift_id,
                Assignment.position == 1,
                Assignment.job_role == "operator",
            )
        )
        == pilot.employee_id
    )


def test_a_constraint_needs_the_managers_confirmation_and_nothing_changes_before_it(
    session: Session, office: TestClient, crew: Crew
) -> None:
    pilot = operator(session, "pilot")
    block(session, pilot, REPORT - timedelta(hours=1), END)
    swap = request_id(crew)
    with client_of("pilot") as client:
        client.put(f"/swaps/{swap}/volunteer")

    first = office.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})

    assert (first.status_code, first.json()["code"]) == (409, "needs_confirmation")
    session.expire_all()
    assert session.scalars(select(SwapRequest.status)).one() == "open"
    assert (
        session.scalar(
            select(Assignment.employee_id).where(
                Assignment.shift_demand_id == crew.shift_id, Assignment.job_role == "operator"
            )
        )
        == crew.asker.employee_id
    )
    again = office.post(
        f"/swaps/{swap}/approve",
        json={"employee_id": pilot.employee_id, "confirm_unavailable": True},
    )
    assert again.status_code == 204, again.text


def test_an_employee_cannot_approve(session: Session, office: TestClient, crew: Crew) -> None:
    pilot = operator(session, "pilot")
    swap = request_id(crew)
    with client_of("pilot") as client:
        client.put(f"/swaps/{swap}/volunteer")
        response = client.post(f"/swaps/{swap}/approve", json={"employee_id": pilot.employee_id})

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")


# Closing


def test_a_cancelled_shift_closes_the_request(
    session: Session, office: TestClient, crew: Crew
) -> None:
    request_id(crew)
    shift = office.get(f"/shifts/{crew.shift_id}").json()

    office.post(
        f"/shifts/{crew.shift_id}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )

    session.expire_all()
    assert session.scalars(select(SwapRequest.status)).one() == "expired"
    assert office.get("/swaps").json() == []


def test_taking_the_asker_off_by_hand_closes_the_request(
    session: Session, office: TestClient, crew: Crew
) -> None:
    request_id(crew)
    shift = office.get(f"/shifts/{crew.shift_id}").json()
    slot = next(p for p in shift["positions"] if p["job_role"] == "operator")

    response = office.delete(
        f"/shifts/{crew.shift_id}/positions/{slot['slot_id']}/person",
        params={"employee_id": crew.asker.employee_id},
    )

    assert response.status_code == 200
    session.expire_all()
    assert session.scalars(select(SwapRequest.status)).one() == "expired"


def test_a_shift_that_has_started_closes_the_request_and_the_nightly_run_records_it(
    session: Session, office: TestClient, crew: Crew, set_now: Callable[[datetime], None]
) -> None:
    from app.services.rostering import swap_close

    request_id(crew)
    set_now(REPORT + timedelta(minutes=1))

    with client_of("asker") as client:
        assert client.get("/swaps").json() == []
    assert swap_close.expire_started(session) == 1
    session.commit()
    assert session.scalars(select(SwapRequest.status)).one() == "expired"


def test_the_database_allows_one_open_request_per_position(
    session: Session, office: TestClient, crew: Crew
) -> None:
    from sqlalchemy.exc import IntegrityError

    first = session.get_one(SwapRequest, request_id(crew))
    session.add(
        SwapRequest(
            shift_demand_id=first.shift_demand_id,
            roster_slot_id=first.roster_slot_id,
            requester_id=first.requester_id,
            status="open",
            created_at=NOW,
        )
    )

    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    assert session.scalar(select(EmployeeConstraint.id)) is None
