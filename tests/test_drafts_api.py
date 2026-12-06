"""The draft requests. Who may call them is also checked in `test_users_api.py`."""

from collections.abc import Callable, Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import PermissionRole
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK = "2027-01-10"  # the week of NEW_SHIFT
DRAFTS = f"/weeks/{WEEK}/drafts"


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def test_save_list_compare_apply_and_delete(office: TestClient) -> None:
    assert office.post("/shifts", json=NEW_SHIFT).status_code == 201

    saved = office.post(DRAFTS, json={"name": "  Plan A ", "note": "   "})
    assert saved.status_code == 201, saved.text
    assert (saved.json()["name"], saved.json()["note"]) == ("Plan A", None)
    assert office.post(DRAFTS, json={"name": "plan a"}).json() == {"code": "draft_name_taken"}
    [listed] = office.get(DRAFTS).json()["drafts"]

    shown = office.post(f"{DRAFTS}/preview", json={"draft_ids": [listed["id"]]})
    [preview] = shown.json()["previews"]
    assert preview["missing"] and preview["placements"] == []
    body = {"fingerprint": preview["fingerprint"]}
    applied = office.post(f"{DRAFTS}/{listed['id']}/apply", json=body)
    assert applied.json() == {"removed": 0, "added": 0}
    stale = office.post(f"{DRAFTS}/{listed['id']}/apply", json={"fingerprint": "0" * 64})
    assert stale.json() == {"code": "draft_outdated"}

    assert office.delete(f"{DRAFTS}/{listed['id']}").status_code == 204
    assert office.get(DRAFTS).json() == {"drafts": []}
    assert office.delete(f"{DRAFTS}/{listed['id']}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 61},
        {"name": "x", "note": "y" * 501},
        {"name": "x", "option": {"seed": 1, "fingerprint": "short"}},
    ],
)
def test_saving_limits_its_input(office: TestClient, body: dict[str, object]) -> None:
    assert office.post(DRAFTS, json=body).status_code == 422


def test_no_more_than_three_are_compared(office: TestClient) -> None:
    response = office.post(f"{DRAFTS}/preview", json={"draft_ids": [1, 2, 3, 4]})
    assert response.status_code == 422


def test_no_note_may_be_sent_as_null(office: TestClient) -> None:
    """The screen sends an empty note as null."""
    saved = office.post(DRAFTS, json={"name": "Plan A", "note": None})

    assert saved.status_code == 201, saved.text
    assert saved.json()["note"] is None
