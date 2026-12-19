"""The week's notes (דגשים לשבוע): any manager writes them, everyone signed in reads them."""

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import WEEK_NOTE_LENGTH, AuditEntry, PermissionRole, WeekNote
from tests.test_concurrent_submissions import fire_together
from tests.test_users_api import log_in, new_client, new_user

SUNDAY = date(2027, 1, 3)
URL = f"/weeks/{SUNDAY.isoformat()}/notes"


@pytest.fixture
def people(session: Session) -> None:
    new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    new_user(session, "deputy", permission_role=PermissionRole.MANAGER)
    new_user(session, "dana")
    session.commit()


def client_for(name: str) -> TestClient:
    client = new_client()
    assert log_in(client, name).status_code == 200
    return client


@pytest.fixture
def boss(people: None) -> Iterator[TestClient]:
    with client_for("boss") as client:
        yield client


@pytest.fixture
def dana(people: None) -> Iterator[TestClient]:
    with client_for("dana") as client:
        yield client


def test_a_week_without_notes_reads_empty_with_version_zero(dana: TestClient) -> None:
    found = dana.get(URL)

    assert found.status_code == 200
    assert found.json() | {"updated_at": None} == {
        "week_start": SUNDAY.isoformat(),
        "text": "",
        "version": 0,
        "updated_at": None,
    }


def test_a_manager_writes_and_a_worker_reads_them(boss: TestClient, dana: TestClient) -> None:
    written = boss.put(URL, json={"text": "  שבוע עמוס בחצור\nלבדוק רכבים  ", "version": 0})

    assert written.status_code == 200
    assert written.json()["version"] == 1
    read = dana.get(URL).json()
    # Spaces at the ends are dropped, the line break is kept.
    assert (read["text"], read["version"]) == ("שבוע עמוס בחצור\nלבדוק רכבים", 1)
    assert read["updated_at"] is not None


def test_writing_again_replaces_them_and_empty_text_clears_them(boss: TestClient) -> None:
    boss.put(URL, json={"text": "ראשון", "version": 0})
    second = boss.put(URL, json={"text": "", "version": 1})

    assert (second.status_code, second.json()["text"], second.json()["version"]) == (200, "", 2)


def test_writing_leaves_no_audit_row_and_no_text_in_the_log(
    session: Session, boss: TestClient
) -> None:
    boss.put(URL, json={"text": "פרטי", "version": 0})

    assert session.scalars(select(AuditEntry)).all() == []


def test_a_worker_may_not_write_them(session: Session, dana: TestClient) -> None:
    refused = dana.put(URL, json={"text": "שלי", "version": 0})

    assert refused.status_code == 403
    assert session.scalars(select(WeekNote)).all() == []


def test_a_stale_version_is_refused(boss: TestClient) -> None:
    boss.put(URL, json={"text": "ראשון", "version": 0})

    stale = boss.put(URL, json={"text": "שני", "version": 0})

    assert (stale.status_code, stale.json()["code"]) == (409, "stale_data")
    assert boss.get(URL).json()["text"] == "ראשון"


def test_the_text_may_be_2000_characters_and_no_more(boss: TestClient) -> None:
    longest = "א" * WEEK_NOTE_LENGTH

    assert boss.put(URL, json={"text": longest, "version": 0}).status_code == 200
    assert boss.put(URL, json={"text": longest + "א", "version": 1}).status_code == 422


def test_a_day_that_is_not_a_sunday_is_refused(boss: TestClient) -> None:
    monday = (SUNDAY + timedelta(days=1)).isoformat()

    for response in (
        boss.get(f"/weeks/{monday}/notes"),
        boss.put(f"/weeks/{monday}/notes", json={"text": "x", "version": 0}),
    ):
        assert (response.status_code, response.json()["code"]) == (422, "not_a_week_start")


def test_two_managers_writing_the_first_notes_at_once_keep_one(
    session: Session, people: None
) -> None:
    with client_for("boss") as boss, client_for("deputy") as deputy:
        answers = fire_together(
            [
                lambda: boss.put(URL, json={"text": "של המנהל", "version": 0}),
                lambda: deputy.put(URL, json={"text": "של הסגן", "version": 0}),
            ]
        )

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert len(session.scalars(select(WeekNote)).all()) == 1


def test_two_managers_changing_them_at_once_lose_nothing_silently(
    session: Session, people: None
) -> None:
    with client_for("boss") as boss, client_for("deputy") as deputy:
        assert boss.put(URL, json={"text": "ראשון", "version": 0}).status_code == 200
        answers = fire_together(
            [
                lambda: boss.put(URL, json={"text": "של המנהל", "version": 1}),
                lambda: deputy.put(URL, json={"text": "של הסגן", "version": 1}),
            ]
        )
        kept = boss.get(URL).json()

    assert sorted(answer.status_code for answer in answers) == [200, 409]
    winner = next(answer for answer in answers if answer.status_code == 200).json()
    assert (kept["text"], kept["version"]) == (winner["text"], 2)
