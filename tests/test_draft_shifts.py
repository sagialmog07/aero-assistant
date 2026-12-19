"""A shift added after its week was published is a draft (טיוטה): only managers see it and
nobody is told, until a manager adds it to the plan. It has its own scheduler run, and it can
be removed without any notice."""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, Notification, PermissionRole, ShiftDemand
from tests.approvals import approve_all_through_the_api
from tests.test_concurrent_submissions import fire_together
from tests.test_publication_api import WEEK_START
from tests.test_users_api import NEW_SHIFT, NOW, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def people(session: Session) -> dict[str, int]:
    """A manager and two workers who could fill any shift."""
    found = {}
    for name, fields in (
        ("boss", {"permission_role": PermissionRole.MANAGER, "is_operator": False}),
        ("pilot", {"operator_2c": True, "is_shift_manager": True, "shifts_per_week": 3}),
        (
            "mechanic",
            {
                "is_operator": False,
                "is_technician": True,
                "technician_2c": True,
                "is_technical_lead": True,
                "shifts_per_week": 3,
            },
        ),
    ):
        employee_id = new_user(session, name, **fields).employee_id
        assert employee_id is not None
        found[name] = employee_id
    return found


def client_for(name: str) -> TestClient:
    client = new_client()
    assert log_in(client, name).status_code == 200
    return client


@pytest.fixture
def boss(people: dict[str, int]) -> Iterator[TestClient]:
    with client_for("boss") as client:
        yield client


@pytest.fixture
def pilot(people: dict[str, int]) -> Iterator[TestClient]:
    with client_for("pilot") as client:
        yield client


def new_shift(boss: TestClient, **changes: Any) -> dict[str, Any]:
    response = boss.post("/shifts", json=NEW_SHIFT | {"operators": 1, "technicians": 1} | changes)
    assert response.status_code == 201, response.json()
    result: dict[str, Any] = response.json()
    return result


def publish(boss: TestClient) -> None:
    approve_all_through_the_api(boss, WEEK_START)
    assert boss.post(f"/weeks/{WEEK_START}/publish").status_code == 200


def kinds(session: Session, kind: str) -> list[int]:
    session.expire_all()
    return sorted(
        session.scalars(select(Notification.employee_id).where(Notification.kind == kind))
    )


def put_on(boss: TestClient, shift: dict[str, Any], slot: int, person: int) -> None:
    url = f"/shifts/{shift['id']}/positions/{slot}/person"
    response = boss.post(url, json={"employee_id": person})
    assert response.status_code in (200, 201), response.json()


def public_ids(client: TestClient) -> list[int]:
    response = client.get(f"/weeks/{WEEK_START}/public-shifts")
    assert response.status_code == 200, response.json()
    return [shift["id"] for shift in response.json()]


# When a shift is a draft


def test_a_shift_added_to_a_published_week_is_a_draft_and_to_an_unpublished_one_is_not(
    boss: TestClient,
) -> None:
    before = new_shift(boss)
    publish(boss)

    after = new_shift(boss)

    assert (before["is_draft"], after["is_draft"]) == (False, True)


def test_a_scramble_shift_is_never_a_draft(boss: TestClient, people: dict[str, int]) -> None:
    publish(boss)

    shift = new_shift(boss, is_scramble=True)

    assert shift["is_draft"] is False


# Who sees it


def test_a_worker_never_sees_a_draft_but_a_manager_does(
    boss: TestClient, pilot: TestClient
) -> None:
    new_shift(boss)
    publish(boss)
    draft = new_shift(boss)

    assert draft["id"] not in public_ids(pilot)
    listed = boss.get(f"/weeks/{WEEK_START}/shifts").json()
    assert [(row["id"], row["is_draft"]) for row in listed if row["id"] == draft["id"]] == [
        (draft["id"], True)
    ]


def test_a_person_put_on_a_draft_does_not_see_it_in_their_own_shifts(
    boss: TestClient, pilot: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)
    put_on(boss, draft, draft["positions"][0]["slot_id"], people["pilot"])

    mine = pilot.get("/me/assignments").json()

    assert mine["shifts"] == []


def test_workers_cannot_use_the_three_new_requests(boss: TestClient, pilot: TestClient) -> None:
    publish(boss)
    draft = new_shift(boss)
    url = f"/shifts/{draft['id']}"

    assert pilot.post(f"{url}/schedule", json={}).status_code == 403
    assert pilot.post(f"{url}/confirm?version={draft['version']}").status_code == 403
    assert pilot.delete(f"{url}?version={draft['version']}").status_code == 403


# Nobody is told while it is a draft


def test_changing_a_draft_tells_nobody(
    session: Session, boss: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)
    put_on(boss, draft, draft["positions"][0]["slot_id"], people["pilot"])

    assert kinds(session, "roster_changed") == []
    assert kinds(session, "shift_times_changed") == []


def test_a_draft_cannot_be_cancelled_it_is_removed(boss: TestClient) -> None:
    publish(boss)
    draft = new_shift(boss)

    refused = boss.post(
        f"/shifts/{draft['id']}/cancel?version={draft['version']}",
        json={"kind": "cancelled", "note": "x"},
    )

    assert (refused.status_code, refused.json()["code"]) == (409, "shift_is_draft")


# The scheduler on one draft


def test_the_run_fills_the_draft_from_the_free_people_and_tells_nobody(
    session: Session, boss: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)

    run = boss.post(f"/shifts/{draft['id']}/schedule", json={})

    assert run.status_code == 201, run.json()
    assert run.json()["filled_count"] == 2
    placed = {
        position["person"]["employee_id"]
        for position in boss.get(f"/shifts/{draft['id']}").json()["positions"]
    }
    assert placed == {people["pilot"], people["mechanic"]}
    assert kinds(session, "roster_changed") == []


def test_the_run_is_refused_for_a_shift_already_in_the_plan(boss: TestClient) -> None:
    normal = new_shift(boss)
    publish(boss)

    refused = boss.post(f"/shifts/{normal['id']}/schedule", json={})

    assert (refused.status_code, refused.json()["code"]) == (409, "shift_not_draft")
    assert boss.post("/shifts/9999/schedule", json={}).status_code == 404


def test_the_run_of_the_week_leaves_a_draft_alone(boss: TestClient) -> None:
    publish(boss)
    draft = new_shift(boss)

    boss.post(f"/weeks/{WEEK_START}/schedule", json={})

    positions = boss.get(f"/shifts/{draft['id']}").json()["positions"]
    assert all(position["person"] is None for position in positions)


# Adding it to the plan


def test_adding_it_to_the_plan_shows_it_to_workers_and_tells_the_people_on_it_once(
    session: Session, boss: TestClient, pilot: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)
    boss.post(f"/shifts/{draft['id']}/schedule", json={})
    draft = boss.get(f"/shifts/{draft['id']}").json()

    confirmed = boss.post(f"/shifts/{draft['id']}/confirm?version={draft['version']}")

    assert confirmed.status_code == 200, confirmed.json()
    assert confirmed.json()["is_draft"] is False
    assert kinds(session, "shift_added") == sorted([people["pilot"], people["mechanic"]])
    assert draft["id"] in public_ids(pilot)
    entries = session.scalars(select(AuditEntry)).all()
    assert [entry.action for entry in entries if "draft" in entry.action] == [
        "shift_draft_confirmed"
    ]


def test_a_shift_already_in_the_plan_cannot_be_added_again_and_a_stale_version_is_refused(
    boss: TestClient,
) -> None:
    normal = new_shift(boss)
    publish(boss)
    draft = new_shift(boss)

    again = boss.post(f"/shifts/{normal['id']}/confirm?version={normal['version']}")
    stale = boss.post(f"/shifts/{draft['id']}/confirm?version={draft['version'] + 5}")

    assert (again.status_code, again.json()["code"]) == (409, "shift_not_draft")
    assert (stale.status_code, stale.json()["code"]) == (409, "stale_data")


# Removing it


def test_removing_a_draft_deletes_it_with_its_people_and_tells_nobody(
    session: Session, boss: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)
    put_on(boss, draft, draft["positions"][0]["slot_id"], people["pilot"])
    draft = boss.get(f"/shifts/{draft['id']}").json()

    removed = boss.delete(f"/shifts/{draft['id']}?version={draft['version']}")

    assert removed.status_code == 204
    session.expire_all()
    assert session.get(ShiftDemand, draft["id"]) is None
    for kind in ("roster_changed", "shift_cancelled", "shift_added"):
        assert kinds(session, kind) == []
    audited = [entry for entry in session.scalars(select(AuditEntry)) if "draft" in entry.action]
    assert [(entry.action, entry.subject_id) for entry in audited] == [
        ("shift_draft_removed", draft["id"])
    ]


def test_a_shift_in_the_plan_with_people_is_still_not_deleted(
    boss: TestClient, people: dict[str, int]
) -> None:
    normal = new_shift(boss)
    put_on(boss, normal, normal["positions"][0]["slot_id"], people["pilot"])
    publish(boss)
    normal = boss.get(f"/shifts/{normal['id']}").json()

    refused = boss.delete(f"/shifts/{normal['id']}?version={normal['version']}")

    assert (refused.status_code, refused.json()["code"]) == (409, "shift_has_people")


# Racing


def test_adding_and_removing_at_the_same_moment_never_fail_and_leave_one_state(
    session: Session, boss: TestClient, people: dict[str, int]
) -> None:
    publish(boss)
    draft = new_shift(boss)
    version = draft["version"]
    with client_for("boss") as other:
        answers = fire_together(
            [
                lambda: boss.post(f"/shifts/{draft['id']}/confirm?version={version}"),
                lambda: other.delete(f"/shifts/{draft['id']}?version={version}"),
            ]
        )

    assert all(answer.status_code < 500 for answer in answers)
    session.expire_all()
    shift = session.get(ShiftDemand, draft["id"])
    assert shift is None or shift.draft_at is None
