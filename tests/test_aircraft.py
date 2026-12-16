"""Aircraft: the physical machines of each tool, told apart by tail number (D35)."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Aircraft, AuditEntry, PermissionRole
from app.services import aircraft as service
from app.services.people.permissions import NotAManagerError
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_users_api import TOOL, log_in, new_client, new_user


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.fixture
def worker(session: Session, office: TestClient) -> Iterator[TestClient]:
    new_user(session, "dana")
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        yield client


def made(response: Response) -> dict[str, Any]:
    assert response.status_code in (200, 201), response.json()
    body: dict[str, Any] = response.json()
    return body


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def add(office: TestClient, tail: str = "4X-AAA", tool_id: int = TOOL_2C) -> dict[str, Any]:
    return made(office.post("/aircraft", json={"tool_id": tool_id, "tail_number": tail}))


def tails(client: TestClient, **query: Any) -> list[str]:
    return [a["tail_number"] for a in client.get("/aircraft", params=query).json()]


# Adding, changing, retiring


def test_a_manager_adds_several_aircraft_of_one_type(session: Session, office: TestClient) -> None:
    first = add(office, " 4X-AAA ")
    add(office, "4X-BBB")
    add(office, "4X-CCC", TOOL_3B)

    assert (first["tail_number"], first["tool_name"], first["retired"]) == ("4X-AAA", "2C", False)
    # By type, then by tail number.
    assert tails(office) == ["4X-AAA", "4X-BBB", "4X-CCC"]
    [entry, *_] = session.scalars(select(AuditEntry).where(AuditEntry.action == "aircraft_created"))
    assert entry.after == {"tool_id": TOOL_2C, "tail_number": "4X-AAA"}


def test_a_tail_number_is_one_aircraft_for_good_ignoring_case(office: TestClient) -> None:
    made_one = add(office, "4X-AAA")
    assert code(office.post("/aircraft", json={"tool_id": TOOL_3B, "tail_number": "4x-aaa"})) == (
        409,
        "aircraft_tail_number_taken",
    )

    made(office.post(f"/aircraft/{made_one['id']}/retire", params={"version": 1}))

    # Retired, the number is still its own: its history belongs to it.
    assert code(office.post("/aircraft", json={"tool_id": TOOL_2C, "tail_number": "4X-AAA"})) == (
        409,
        "aircraft_tail_number_taken",
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"tail_number": " "},
        {"tail_number": "x" * 21},
        {"tail_number": None},
        {"tool_id": 0},
        {"tool_id": "2C"},
        {"color": "#123456"},
    ],
)
def test_bad_aircraft_are_refused(office: TestClient, overrides: dict[str, Any]) -> None:
    body = {"tool_id": TOOL_2C, "tail_number": "4X-AAA"} | overrides
    assert code(office.post("/aircraft", json=body)) == (422, "invalid_input")


def test_a_tail_number_of_exactly_20_characters_is_kept(office: TestClient) -> None:
    assert add(office, "x" * 20)["tail_number"] == "x" * 20


def test_an_unknown_or_retired_type_is_refused(office: TestClient) -> None:
    assert code(office.post("/aircraft", json={"tool_id": 999, "tail_number": "4X-AAA"})) == (
        404,
        "not_found",
    )
    tool = made(office.post("/tools", json=TOOL | {"name": "Heron"}))
    made(office.post(f"/tools/{tool['id']}/retire", params={"version": tool["version"]}))

    response = office.post("/aircraft", json={"tool_id": tool["id"], "tail_number": "4X-AAA"})

    assert code(response) == (409, "tool_retired")


def test_a_manager_renames_an_aircraft_and_moves_it_to_another_type(
    session: Session, office: TestClient
) -> None:
    created = add(office)

    changed = made(
        office.put(
            f"/aircraft/{created['id']}",
            json={"tool_id": TOOL_3B, "tail_number": "4X-ZZZ", "version": created["version"]},
        )
    )

    assert (changed["tail_number"], changed["tool_name"]) == ("4X-ZZZ", "3B")
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "aircraft_changed")).one()
    assert entry.before == {"tool_id": TOOL_2C, "tail_number": "4X-AAA"}
    assert entry.after == {"tool_id": TOOL_3B, "tail_number": "4X-ZZZ"}


def test_a_change_that_changes_nothing_writes_no_audit_row(
    session: Session, office: TestClient
) -> None:
    created = add(office)

    office.put(
        f"/aircraft/{created['id']}",
        json={"tool_id": TOOL_2C, "tail_number": "4X-AAA", "version": created["version"]},
    )

    assert not list(
        session.scalars(select(AuditEntry).where(AuditEntry.action == "aircraft_changed"))
    )


def test_a_stale_change_is_refused_and_changes_nothing(office: TestClient) -> None:
    created = add(office)
    made(
        office.put(
            f"/aircraft/{created['id']}",
            json={"tool_id": TOOL_2C, "tail_number": "4X-NEW", "version": created["version"]},
        )
    )

    stale = office.put(
        f"/aircraft/{created['id']}",
        json={"tool_id": TOOL_2C, "tail_number": "4X-OLD", "version": created["version"]},
    )

    assert code(stale) == (409, "stale_data")
    assert tails(office) == ["4X-NEW"]


def test_retiring_and_restoring_are_listed_and_logged(session: Session, office: TestClient) -> None:
    created = add(office)

    retired = made(office.post(f"/aircraft/{created['id']}/retire", params={"version": 1}))

    assert retired["retired"] is True
    assert tails(office) == []
    assert tails(office, retired=True) == ["4X-AAA"]
    made(office.post(f"/aircraft/{created['id']}/restore", params={"version": retired["version"]}))
    assert tails(office) == ["4X-AAA"]
    actions = session.scalars(
        select(AuditEntry.action)
        .where(AuditEntry.action.like("aircraft_%"))
        .order_by(AuditEntry.id)
    ).all()
    assert actions == ["aircraft_created", "aircraft_retired", "aircraft_restored"]


def test_marking_an_aircraft_not_serviceable_is_logged_and_blocks_nothing(
    session: Session, office: TestClient
) -> None:
    created = add(office)
    assert created["serviceable"] is True  # an aircraft starts serviceable

    grounded = made(
        office.post(
            f"/aircraft/{created['id']}/serviceable", json={"serviceable": False, "version": 1}
        )
    )

    assert grounded["serviceable"] is False
    assert grounded["retired"] is False
    assert tails(office) == ["4X-AAA"]  # still in the fleet
    again = made(
        office.post(
            f"/aircraft/{created['id']}/serviceable",
            json={"serviceable": True, "version": grounded["version"]},
        )
    )
    assert again["serviceable"] is True
    actions = session.scalars(
        select(AuditEntry.action)
        .where(AuditEntry.action.like("aircraft_%"))
        .order_by(AuditEntry.id)
    ).all()
    assert actions == ["aircraft_created", "aircraft_serviceable", "aircraft_serviceable"]


def test_setting_the_status_it_already_has_changes_and_logs_nothing(
    session: Session, office: TestClient
) -> None:
    created = add(office)

    same = made(
        office.post(
            f"/aircraft/{created['id']}/serviceable", json={"serviceable": True, "version": 1}
        )
    )

    assert same["version"] == 1
    assert (
        session.scalars(select(AuditEntry).where(AuditEntry.action == "aircraft_serviceable")).all()
        == []
    )


def test_a_stale_serviceable_change_is_refused(office: TestClient) -> None:
    created = add(office)
    made(
        office.post(
            f"/aircraft/{created['id']}/serviceable", json={"serviceable": False, "version": 1}
        )
    )

    stale = office.post(
        f"/aircraft/{created['id']}/serviceable", json={"serviceable": True, "version": 1}
    )

    assert code(stale) == (409, "stale_data")


def test_an_unknown_aircraft_is_not_found(office: TestClient) -> None:
    assert code(office.get("/aircraft/999")) == (404, "not_found")
    assert code(office.post("/aircraft/999/retire", params={"version": 1})) == (404, "not_found")


# Who may do what


def test_everyone_reads_the_list_and_one_aircraft(office: TestClient, worker: TestClient) -> None:
    created = add(office)

    assert tails(worker) == ["4X-AAA"]
    assert made(worker.get(f"/aircraft/{created['id']}"))["tool_name"] == "2C"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/aircraft", {"tool_id": 1, "tail_number": "4X-NEW"}),
        ("PUT", "/aircraft/1", {"tool_id": 1, "tail_number": "4X-NEW", "version": 1}),
        ("POST", "/aircraft/1/serviceable", {"serviceable": False, "version": 1}),
        ("POST", "/aircraft/1/retire?version=1", None),
        ("POST", "/aircraft/1/restore?version=1", None),
    ],
)
def test_a_worker_cannot_change_aircraft(
    office: TestClient, worker: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    add(office)

    response = worker.request(method, path, json=body)

    assert response.status_code == 403
    assert tails(office) == ["4X-AAA"]


def test_nobody_logged_out_reads_aircraft() -> None:
    with new_client() as client:
        assert client.get("/aircraft").status_code == 401
        assert client.get("/aircraft/1").status_code == 401


def test_the_service_checks_permission_too(session: Session, office: TestClient) -> None:
    from app.models import Employee

    new_user(session, "someone")
    person = session.scalars(select(Employee).where(Employee.first_name == "someone")).one()

    with pytest.raises(NotAManagerError):
        service.create_aircraft(session, person, service.Details(TOOL_2C, "4X-AAA"))


# The database's own rules


def test_the_database_refuses_a_blank_tail_number_and_a_duplicate(
    session: Session, office: TestClient
) -> None:
    add(office)

    for statement in [
        f"INSERT INTO aircraft (tool_id, tail_number, version) VALUES ({TOOL_2C}, ' ', 1)",
        f"INSERT INTO aircraft (tool_id, tail_number, version) VALUES ({TOOL_2C}, '{'x' * 21}', 1)",
        f"INSERT INTO aircraft (tool_id, tail_number, version) VALUES ({TOOL_2C}, '4x-aaa', 1)",
        f"INSERT INTO aircraft (tool_id, tail_number, version, retired_at) "
        f"VALUES ({TOOL_2C}, '4X-Q', 1, now())",
    ]:
        with pytest.raises(IntegrityError):
            session.execute(text(statement))
        session.rollback()
    assert session.scalars(select(Aircraft)).all().__len__() == 1


def test_two_managers_adding_the_same_tail_number_at_once_make_one(
    office: TestClient, session: Session
) -> None:
    def attempt(_: int) -> int:
        with new_client() as client:
            assert log_in(client, "boss").status_code == 200
            return client.post(
                "/aircraft", json={"tool_id": TOOL_2C, "tail_number": "4X-RACE"}
            ).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = sorted(pool.map(attempt, range(4)))

    assert statuses == [201, 409, 409, 409]
    assert len(session.scalars(select(Aircraft)).all()) == 1
