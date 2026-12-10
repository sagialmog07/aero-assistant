"""Looking back: which weeks were published, and a person's own shifts in them."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Employee, PermissionRole, ShiftDemand
from app.services.planning import publication
from app.services.rostering import assignments
from tests.approvals import approve_all
from tests.factories import TOOL_2C
from tests.test_missions import make_shift, slot_of
from tests.test_users_api import log_in, new_client, new_user

SUNDAY = datetime(2027, 1, 10, 8, 0, tzinfo=LOCAL_ZONE)
WEEK = SUNDAY.date()
NOW = SUNDAY + timedelta(days=30)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    return session.get_one(Employee, account.employee_id)


def operator(session: Session, name: str) -> Employee:
    account = new_user(session, name, operator_2c=True, is_shift_manager=True)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def dana(session: Session) -> Employee:
    return operator(session, "dana")


@pytest.fixture
def as_dana(dana: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        yield client


def assigned(session: Session, boss: Employee, person: Employee, start: datetime) -> ShiftDemand:
    shift = make_shift(session, boss, TOOL_2C, start)
    assignments.assign(session, boss, slot_of(shift), person)
    session.commit()
    return shift


def publish(session: Session, boss: Employee, week: Any) -> None:
    approve_all(session, boss, week)
    publication.publish_week(session, boss, week)
    session.commit()


def mine(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/me/assignments", params=params)
    assert response.status_code == 200, response.json()
    page: dict[str, Any] = response.json()
    return page


def test_shifts_are_hidden_until_their_week_is_published(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient
) -> None:
    shift = assigned(session, boss, dana, SUNDAY)
    assert mine(as_dana)["shifts"] == []

    publish(session, boss, WEEK)

    [found] = mine(as_dana)["shifts"]
    assert (found["shift_id"], found["job_role"], found["position"]) == (shift.id, "operator", 1)


def test_nobody_sees_another_persons_shifts(
    session: Session, boss: Employee, as_dana: TestClient
) -> None:
    assigned(session, boss, operator(session, "noa"), SUNDAY)
    publish(session, boss, WEEK)

    assert mine(as_dana)["shifts"] == []


def test_publishing_another_week_reveals_nothing(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient
) -> None:
    assigned(session, boss, dana, SUNDAY)
    publish(session, boss, WEEK - timedelta(days=7))
    publish(session, boss, WEEK + timedelta(days=7))

    assert mine(as_dana)["shifts"] == []


@pytest.mark.parametrize("published", [-7, 0])
def test_a_night_shift_shows_when_either_week_it_touches_is_published(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient, published: int
) -> None:
    saturday_night = SUNDAY.replace(hour=22) - timedelta(days=1)
    assigned(session, boss, dana, saturday_night)
    publish(session, boss, WEEK + timedelta(days=published))

    assert len(mine(as_dana)["shifts"]) == 1


def test_shifts_older_than_two_years_are_not_listed(
    session: Session,
    boss: Employee,
    dana: Employee,
    as_dana: TestClient,
    set_now: Callable[[datetime], None],
) -> None:
    assigned(session, boss, dana, SUNDAY)
    publish(session, boss, WEEK)
    set_now(SUNDAY + timedelta(days=2 * 365 + 1))
    assert log_in(as_dana, "dana").status_code == 200

    assert mine(as_dana)["shifts"] == []


def test_own_shifts_come_newest_first_in_pages(
    session: Session, boss: Employee, dana: Employee, as_dana: TestClient
) -> None:
    days = [assigned(session, boss, dana, SUNDAY + timedelta(days=n)).id for n in (0, 2, 4)]
    publish(session, boss, WEEK)

    first = mine(as_dana, limit=2)
    assert [s["shift_id"] for s in first["shifts"]] == [days[2], days[1]]
    rest = mine(as_dana, limit=2, before=first["next_before"])
    assert [s["shift_id"] for s in rest["shifts"]] == [days[0]]
    assert rest["next_before"] is None


@pytest.mark.parametrize("cursor", ["x", "1.2.3", "-1.2", "999999999999999999.1"])
def test_a_made_up_place_is_refused(as_dana: TestClient, cursor: str) -> None:
    assert as_dana.get("/me/assignments", params={"before": cursor}).status_code == 422


def test_published_weeks_come_newest_first_in_pages(
    session: Session, boss: Employee, as_dana: TestClient
) -> None:
    weeks = [WEEK + timedelta(days=7 * n) for n in range(3)]
    for week in weeks:
        publish(session, boss, week)

    first = as_dana.get("/published-weeks", params={"limit": 2}).json()
    assert [w["week_start"] for w in first["weeks"]] == [str(weeks[2]), str(weeks[1])]
    rest = as_dana.get(
        "/published-weeks", params={"limit": 2, "before": first["next_before"]}
    ).json()
    assert [w["week_start"] for w in rest["weeks"]] == [str(weeks[0])]
    assert rest["next_before"] is None
