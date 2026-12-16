"""Lodging (לינה): a paid room for a person on a shift. Managers set it; workers see only theirs."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Assignment, AuditEntry, Employee, PermissionRole
from app.services.planning import publication
from tests.approvals import approve_all_through_the_api
from tests.test_shifts_api import WEEK, create
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")


@pytest.fixture
def crew(session: Session) -> dict[str, Employee]:
    names: dict[str, dict[str, Any]] = {
        "boss": {"permission_role": PermissionRole.MANAGER, "is_operator": False},
        "dana": {"operator_2c": True, "is_shift_manager": True},
        "noa": {"operator_2c": True},
    }
    return {
        name: session.get_one(Employee, new_user(session, name, **fields).employee_id)
        for name, fields in names.items()
    }


def client_for(name: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, name).status_code == 200
        yield client


@pytest.fixture
def office(crew: dict[str, Employee]) -> Iterator[TestClient]:
    yield from client_for("boss")


@pytest.fixture
def dana(crew: dict[str, Employee]) -> Iterator[TestClient]:
    yield from client_for("dana")


@pytest.fixture
def noa(crew: dict[str, Employee]) -> Iterator[TestClient]:
    yield from client_for("noa")


def staffed(office: TestClient, crew: dict[str, Employee]) -> dict[str, Any]:
    """A shift with dana as its shift manager and noa as the second operator."""
    shift = create(office)
    for slot, name in [(shift["positions"][0], "dana"), (shift["positions"][1], "noa")]:
        response = office.post(
            f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
            json={"employee_id": crew[name].id},
        )
        assert response.status_code == 200, response.json()
    return {
        "id": shift["id"],
        "slots": {"dana": shift["positions"][0], "noa": shift["positions"][1]},
    }


def publish(office: TestClient) -> None:
    approve_all_through_the_api(office, WEEK)
    assert office.post(f"/weeks/{WEEK}/publish").status_code == 200


def set_lodging(
    office: TestClient, shift: dict[str, Any], crew: dict[str, Employee], name: str, lodging: bool
) -> Any:
    return office.put(
        f"/shifts/{shift['id']}/positions/{shift['slots'][name]['slot_id']}/lodging",
        json={"employee_id": crew[name].id, "lodging": lodging},
    )


def lodging_of(positions: list[dict[str, Any]]) -> dict[int, bool]:
    return {p["position"]: p["lodging"] for p in positions if p["person"] is not None}


def test_nobody_has_lodging_to_begin_with(office: TestClient, crew: dict[str, Employee]) -> None:
    shift = staffed(office, crew)

    listed = office.get(f"/shifts/{shift['id']}").json()

    assert not any(p["lodging"] for p in listed["positions"])


def test_a_manager_gives_and_takes_back_a_room(
    session: Session, office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)

    given = set_lodging(office, shift, crew, "noa", True)

    assert given.status_code == 200, given.json()
    assert lodging_of(given.json()["positions"]) == {1: False, 2: True}
    taken = set_lodging(office, shift, crew, "noa", False)
    assert lodging_of(taken.json()["positions"]) == {1: False, 2: False}
    actions = session.scalars(
        select(AuditEntry)
        .where(AuditEntry.action == "roster_lodging_changed")
        .order_by(AuditEntry.id)
    ).all()
    assert [entry.after["lodging"] for entry in actions if entry.after] == [True, False]


def test_setting_the_same_value_again_writes_no_audit_row(
    session: Session, office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "noa", True)

    assert set_lodging(office, shift, crew, "noa", True).status_code == 200

    rows = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "roster_lodging_changed")
    ).all()
    assert len(rows) == 1


def test_the_audit_row_names_the_place_and_never_free_text(
    session: Session, office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "noa", True)

    entry = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "roster_lodging_changed")
    ).one()

    assert entry.subject_id == shift["id"]
    assert entry.after is not None
    assert set(entry.after) == {"employee_id", "job_role", "position", "lodging"}


def test_a_person_put_there_since_is_not_changed(
    office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)

    stale = office.put(
        f"/shifts/{shift['id']}/positions/{shift['slots']['noa']['slot_id']}/lodging",
        json={"employee_id": crew["dana"].id, "lodging": True},
    )

    assert (stale.status_code, stale.json()["code"]) == (409, "stale_data")


def test_an_empty_position_or_unknown_shift_is_not_found(
    office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = create(office)
    empty = shift["positions"][0]["slot_id"]

    for path in (
        f"/shifts/{shift['id']}/positions/{empty}/lodging",
        "/shifts/9999/positions/1/lodging",
    ):
        response = office.put(path, json={"employee_id": crew["dana"].id, "lodging": True})
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_a_bad_body_is_refused(office: TestClient, crew: dict[str, Employee]) -> None:
    shift = staffed(office, crew)
    url = f"/shifts/{shift['id']}/positions/{shift['slots']['noa']['slot_id']}/lodging"

    for body in ({"employee_id": crew["noa"].id}, {"employee_id": crew["noa"].id, "lodging": "x"}):
        assert office.put(url, json=body).status_code == 422
    extra = {"employee_id": crew["noa"].id, "lodging": True, "price": 5}
    assert office.put(url, json=extra).status_code == 422


def test_a_worker_cannot_set_lodging_even_their_own(
    office: TestClient, dana: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)

    response = set_lodging(dana, shift, crew, "dana", True)

    assert response.status_code == 403
    assert not any(p["lodging"] for p in office.get(f"/shifts/{shift['id']}").json()["positions"])


def test_nobody_logged_out_can_set_lodging() -> None:
    with new_client() as stranger:
        response = stranger.put(
            "/shifts/1/positions/1/lodging", json={"employee_id": 1, "lodging": True}
        )
    assert response.status_code == 401


def test_after_publishing_a_worker_sees_only_their_own_room(
    office: TestClient, dana: TestClient, noa: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "dana", True)
    set_lodging(office, shift, crew, "noa", True)
    publish(office)

    def seen(client: TestClient) -> dict[int, bool]:
        [published] = client.get(f"/weeks/{WEEK}/public-shifts").json()
        return lodging_of(published["positions"])

    assert seen(dana) == {1: True, 2: False}
    assert seen(noa) == {1: False, 2: True}
    # A manager sees every room that is paid for.
    assert seen(office) == {1: True, 2: True}


def test_a_worker_with_no_room_sees_none_on_the_published_roster(
    office: TestClient, dana: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "noa", True)
    publish(office)

    [published] = dana.get(f"/weeks/{WEEK}/public-shifts").json()

    assert not any(p["lodging"] for p in published["positions"])


def test_the_published_copy_of_the_week_keeps_who_had_a_room(
    session: Session, office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "noa", True)
    publish(office)

    [copy] = publication.week_copy(session, WEEK)

    noa = crew["noa"].id
    assert {p["employee_id"]: p["lodging"] for p in copy["positions"] if p["employee_id"]} == {
        crew["dana"].id: False,
        noa: True,
    }


def test_taking_a_person_off_takes_the_room_with_them(
    session: Session, office: TestClient, crew: dict[str, Employee]
) -> None:
    shift = staffed(office, crew)
    set_lodging(office, shift, crew, "noa", True)

    removed = office.delete(
        f"/shifts/{shift['id']}/positions/{shift['slots']['noa']['slot_id']}/person",
        params={"employee_id": crew["noa"].id},
    )

    assert removed.status_code == 200
    assert not session.scalars(select(Assignment).where(Assignment.lodging.is_(True))).all()
