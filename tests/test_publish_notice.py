"""The week's first publication tells everyone that the roster is out ("יצאה שבועית")."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, Notification, PermissionRole
from tests.approvals import approve_all_through_the_api
from tests.test_concurrent_submissions import fire_together
from tests.test_publication_api import WEEK_START
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")


@pytest.fixture(autouse=True)
def https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_SECURE", "true")


@pytest.fixture
def people(session: Session) -> dict[str, int]:
    found = {}
    for name, role in (
        ("boss", PermissionRole.MANAGER),
        ("deputy", PermissionRole.MANAGER),
        ("dana", PermissionRole.EMPLOYEE),
        ("noa", PermissionRole.EMPLOYEE),
        ("gone", PermissionRole.EMPLOYEE),
    ):
        employee_id = new_user(session, name, permission_role=role).employee_id
        assert employee_id is not None
        found[name] = employee_id
    # One person has left: they are never told.
    gone = session.get_one(Employee, found["gone"])
    gone.deactivated_at = local_time.now()
    gone.deactivated_by_id = found["boss"]
    session.commit()
    return found


def manager_client(name: str = "boss") -> TestClient:
    client = new_client()
    assert log_in(client, name).status_code == 200
    return client


@pytest.fixture
def office(people: dict[str, int]) -> Iterator[TestClient]:
    with manager_client() as client:
        # Nobody has shifts: everyone is below their contract, which must be ticked first.
        approve_all_through_the_api(client, WEEK_START)
        yield client


def notices(session: Session) -> list[tuple[int, dict[str, object]]]:
    session.expire_all()
    rows = session.scalars(
        select(Notification)
        .where(Notification.kind == "week_published")
        .order_by(Notification.employee_id)
    )
    return [(row.employee_id, row.params) for row in rows]


def test_the_first_publication_tells_everyone_but_the_publisher(
    session: Session, office: TestClient, people: dict[str, int]
) -> None:
    assert office.post(f"/weeks/{WEEK_START}/publish").status_code == 200

    told = notices(session)
    assert [employee for employee, _ in told] == sorted(
        [people["deputy"], people["dana"], people["noa"]]
    )
    assert all(params == {"week_start": WEEK_START} for _, params in told)


def test_publishing_again_sends_no_second_notice(
    session: Session, office: TestClient, people: dict[str, int]
) -> None:
    office.post(f"/weeks/{WEEK_START}/publish")
    office.post(f"/weeks/{WEEK_START}/publish")

    assert len(notices(session)) == 3  # deputy, dana, noa: once each


def test_two_managers_publishing_at_once_send_one_notice_each(
    session: Session, office: TestClient, people: dict[str, int]
) -> None:
    with manager_client("boss") as boss, manager_client("deputy") as deputy:
        answers = fire_together(
            [
                lambda: boss.post(f"/weeks/{WEEK_START}/publish"),
                lambda: deputy.post(f"/weeks/{WEEK_START}/publish"),
            ]
        )

    assert [answer.status_code for answer in answers] == [200, 200]
    # Whoever came first told the others; the second press told nobody again.
    told = [employee for employee, _ in notices(session)]
    assert len(told) == len(set(told)) == 3  # everyone but the first publisher, once
