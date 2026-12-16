"""Who is suggested for a missing position, and who may ask."""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import features
from app.api import errors
from app.api.people import auth
from app.api.protection import RequestProtection
from app.api.rostering import shifts
from app.features.staffing_suggestions import install
from app.models import (
    Absence,
    ApprovalStatus,
    Employee,
    EmployeeConstraint,
    PermissionRole,
    UserAccount,
)
from tests.test_users_api import NEW_SHIFT, NOW, log_in, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

REPORT = datetime.fromisoformat(NEW_SHIFT["report_at"])
END = datetime.fromisoformat(NEW_SHIFT["end_at"])


def build() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestProtection)
    errors.install(app)
    app.include_router(auth.router)
    app.include_router(shifts.router)
    install.add_requests(app)
    return app


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


def visitor() -> TestClient:
    return TestClient(build(), base_url="https://testserver", headers={"Origin": ORIGIN})


ORIGIN = "http://localhost:8000"


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("APP_ORIGIN", ORIGIN)
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with visitor() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def operator(session: Session, name: str, **changes: Any) -> UserAccount:
    fields: dict[str, Any] = {"operator_2c": True, "is_shift_manager": True, "shifts_per_week": 3}
    return new_user(session, name, **(fields | changes))


def add_shift(office: TestClient, **changes: Any) -> dict[str, Any]:
    response = office.post("/shifts", json=NEW_SHIFT | changes)
    assert response.status_code == 201, response.json()
    result: dict[str, Any] = response.json()
    return result


def hours_later(hours: int) -> dict[str, str]:
    return {
        name: (datetime.fromisoformat(NEW_SHIFT[name]) + timedelta(hours=hours)).isoformat()
        for name in ("report_at", "takeoff_at", "landing_at", "end_at")
    }


def lead_position(shift: dict[str, Any]) -> str:
    slot = next(p for p in shift["positions"] if p["job_role"] == "operator" and p["position"] == 1)
    return f"/staffing-suggestions/shifts/{shift['id']}/positions/{slot['slot_id']}"


def suggested(office: TestClient, shift: dict[str, Any]) -> list[dict[str, Any]]:
    response = office.get(lead_position(shift))
    assert response.status_code == 200, response.json()
    found: list[dict[str, Any]] = response.json()["candidates"]
    return found


def names(office: TestClient, shift: dict[str, Any]) -> list[str]:
    return [person["first_name"] for person in suggested(office, shift)]


def others(office: TestClient, shift: dict[str, Any]) -> list[tuple[str, list[tuple[str, str]]]]:
    """Who fits but does not look free, each with (kind, text) of their reasons."""
    response = office.get(lead_position(shift))
    assert response.status_code == 200, response.json()
    return [
        (person["first_name"], [(r["kind"], r["text"]) for r in person["reasons"]])
        for person in response.json()["others"]
    ]


def block(
    session: Session, account: UserAccount, start: datetime, end: datetime, *, counts: bool = True
) -> None:
    """A constraint a manager entered counts at once; the person's own, only once sent."""
    assert account.employee_id is not None
    session.add(
        EmployeeConstraint(
            employee_id=account.employee_id,
            start_at=start,
            end_at=end,
            reason="x",
            last_edited_by_id=account.employee_id,
            set_by_manager=counts,
        )
    )
    session.commit()


def test_people_below_their_number_come_first(session: Session, office: TestClient) -> None:
    operator(session, "full", shifts_per_week=0)
    operator(session, "some", shifts_per_week=1)
    operator(session, "many", shifts_per_week=5)

    shift = add_shift(office)
    found = suggested(office, shift)

    assert [p["first_name"] for p in found] == ["many", "some"]
    assert [p["below_wanted"] for p in found] == [True, True]
    # Already at the shifts of the contract (none): listed below, with the reason.
    assert others(office, shift) == [("full", [("over_contract", "")])]


def test_general_managers_are_never_suggested(session: Session, office: TestClient) -> None:
    operator(session, "fits")
    operator(session, "helper", permission_role=PermissionRole.MANAGER)
    shift = add_shift(office)

    assert names(office, shift) == ["fits"]
    assert others(office, shift) == []


@pytest.mark.parametrize(
    "unfit",
    [
        {"is_shift_manager": False},
        {"operator_2c": False, "operator_3b": True},
        {
            "is_operator": False,
            "is_shift_manager": False,
            "operator_2c": False,
            "is_technician": True,
            "technician_2c": True,
        },
    ],
)
def test_people_who_may_not_fill_it_are_never_suggested(
    session: Session, office: TestClient, unfit: dict[str, Any]
) -> None:
    operator(session, "fits")
    operator(session, "unfit", **unfit)
    shift = add_shift(office)

    assert names(office, shift) == ["fits"]
    assert others(office, shift) == []


@pytest.mark.parametrize(
    ("start", "end", "listed"),
    [
        (REPORT, END, []),
        (END - timedelta(minutes=1), END + timedelta(hours=2), []),
        # Touching is not overlapping.
        (END, END + timedelta(hours=2), ["dana"]),
    ],
)
def test_a_constraint_at_that_time_moves_the_person_below_with_its_reason(
    session: Session, office: TestClient, start: datetime, end: datetime, listed: list[str]
) -> None:
    shift = add_shift(office)
    block(session, operator(session, "dana"), start, end)

    assert names(office, shift) == listed
    assert others(office, shift) == ([] if listed else [("dana", [("constraint", "x")])])


def test_a_constraint_that_was_not_sent_does_not_count(
    session: Session, office: TestClient
) -> None:
    shift = add_shift(office)
    block(session, operator(session, "dana"), REPORT, END, counts=False)

    assert names(office, shift) == ["dana"]


def test_someone_who_left_is_never_suggested(session: Session, office: TestClient) -> None:
    gone = operator(session, "gone")
    person = session.get_one(Employee, gone.employee_id)
    boss = session.scalars(
        select(Employee).where(Employee.permission_role == PermissionRole.MANAGER)
    ).one()
    person.deactivated_at, person.deactivated_by_id = NOW, boss.id
    session.commit()

    assert names(office, add_shift(office)) == []


def assign(office: TestClient, shift: dict[str, Any], account: UserAccount) -> None:
    slot = lead_position(shift).rsplit("/", 1)[1]
    response = office.post(
        f"/shifts/{shift['id']}/positions/{slot}/person",
        json={"employee_id": account.employee_id},
    )
    assert response.status_code in (200, 201), response.json()


def test_an_overlapping_shift_and_a_short_rest_are_listed_below(
    session: Session, office: TestClient
) -> None:
    dana = operator(session, "dana")
    operator(session, "noa", shifts_per_week=1)
    first = add_shift(office)
    assign(office, first, dana)
    length = int((END - REPORT).total_seconds() // 3600)

    assert names(office, add_shift(office, **hours_later(1))) == ["noa"]

    overlapping = add_shift(office, **hours_later(1))
    assert others(office, overlapping) == [("dana", [("overlap", "")])]

    soon_after = add_shift(office, **hours_later(length + 2))
    # Dana has more shifts left to give, but would not get full rest: listed below.
    assert names(office, soon_after) == ["noa"]
    assert others(office, soon_after) == [("dana", [("short_rest", "")])]


def test_an_absence_and_several_reasons_are_all_given_and_fewest_come_first(
    session: Session, office: TestClient
) -> None:
    dana = operator(session, "dana", shifts_per_week=0)
    noa = operator(session, "noa")
    shift = add_shift(office)
    block(session, dana, REPORT, END)
    assert noa.employee_id is not None
    boss = session.scalars(
        select(Employee).where(Employee.permission_role == PermissionRole.MANAGER)
    ).one()
    session.add(
        Absence(
            employee_id=noa.employee_id,
            start_at=REPORT - timedelta(days=1),
            end_at=END + timedelta(days=1),
            reason="חופשה",
            status=ApprovalStatus.APPROVED,
            decided_by_id=boss.id,
            decided_at=NOW,
        )
    )
    session.commit()

    assert names(office, shift) == []
    assert others(office, shift) == [
        ("noa", [("absence", "חופשה")]),
        ("dana", [("constraint", "x"), ("over_contract", "")]),
    ]


def test_a_filled_position_has_no_suggestions(session: Session, office: TestClient) -> None:
    dana = operator(session, "dana")
    shift = add_shift(office)
    assign(office, shift, dana)

    response = office.get(lead_position(shift))

    assert (response.status_code, response.json()["code"]) == (409, "position_taken")


def test_a_position_of_another_shift_is_not_found(office: TestClient) -> None:
    first, second = add_shift(office), add_shift(office, **hours_later(48))
    slot = lead_position(first).rsplit("/", 1)[1]

    response = office.get(f"/staffing-suggestions/shifts/{second['id']}/positions/{slot}")

    assert response.status_code == 404


def test_only_a_manager_may_ask(session: Session, office: TestClient) -> None:
    operator(session, "dana")
    shift = add_shift(office)

    with visitor() as stranger:
        assert stranger.get(lead_position(shift)).status_code == 401
        assert log_in(stranger, "dana").status_code == 200
        refused = stranger.get(lead_position(shift))

    assert (refused.status_code, refused.json()["code"]) == (403, "not_a_manager")


@pytest.mark.parametrize(("setting", "exists"), [("false", False), ("true", True)])
def test_the_request_exists_only_when_the_feature_is_on(
    monkeypatch: pytest.MonkeyPatch, setting: str, exists: bool
) -> None:
    monkeypatch.setenv("SUGGESTIONS_ENABLED", setting)
    app = FastAPI()

    features.install_enabled(app)

    assert (
        any(path.startswith("/staffing-suggestions") for path in app.openapi()["paths"]) is exists
    )
