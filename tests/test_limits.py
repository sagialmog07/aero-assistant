from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.main import app
from app.models import Employee, LoginAttempt, PermissionRole, SignupDay, UserAccount
from app.services.limits import login_limit, signup_limit
from app.services.people import accounts
from app.services.people.permissions import NotAManagerError
from tests.factories import make_employee

PASSWORD = "Correct-horse"
WRONG = "Wrong-password"
NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
MINUTE = timedelta(minutes=1)

SetNow = Callable[[datetime], None]


@pytest.fixture(autouse=True)
def clock(set_now: SetNow) -> SetNow:
    set_now(NOW)
    return set_now


def new_account(session: Session, username: str, **employee: Any) -> Employee:
    """An approved account with this username and the password PASSWORD."""
    person = make_employee(work_email=f"{username}@example.com", **employee)
    session.add(person)
    session.flush()
    account = accounts._new_pending_account(
        session,
        first_name="A",
        last_name="B",
        work_email=f"{username}.request@example.com",
        username=username,
        password=PASSWORD,
    )
    session.add(account)
    accounts._link(account, person, approved_by_id=None)
    session.commit()
    return person


@pytest.fixture
def worker(session: Session) -> Employee:
    # A shift manager, who has no general manager permission.
    return new_account(session, "dana", is_shift_manager=True)


@pytest.fixture
def manager(session: Session) -> Employee:
    return new_account(session, "noa", permission_role=PermissionRole.MANAGER)


def new_client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(migrated_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        yield client


def log_in(client: TestClient, username: str = "dana", password: str = PASSWORD) -> Response:
    body = {"username": username, "password": password}
    response: Response = client.post("/auth/login", json=body)
    return response


def fail(client: TestClient, times: int, username: str = "dana") -> None:
    for _ in range(times):
        assert log_in(client, username, WRONG).status_code == 401


def sign_up(client: TestClient, number: int = 1, changes: dict[str, str] | None = None) -> Response:
    body = {
        "first_name": "New",
        "last_name": "Person",
        "work_email": f"new{number}@example.com",
        "username": f"new{number}",
        "password": PASSWORD,
        "accept_terms": True,
    }
    response: Response = client.post("/auth/signup", json=body | (changes or {}))
    return response


def use_places(session: Session, used: int, extra: int = 0) -> None:
    session.add(SignupDay(day=NOW.date(), used=used, extra=extra))
    session.commit()


# Wrong passwords


def test_four_wrong_passwords_do_not_lock(client: TestClient, worker: Employee) -> None:
    fail(client, 4)

    assert log_in(client).status_code == 200


def test_five_wrong_passwords_lock_even_the_right_one(client: TestClient, worker: Employee) -> None:
    fail(client, 5)

    response = log_in(client)

    assert (response.status_code, response.json()["code"]) == (429, "too_many_attempts")


@pytest.mark.parametrize(("minutes", "code"), [(14, 429), (15, 200)])
def test_the_lock_lasts_fifteen_minutes(
    client: TestClient, worker: Employee, clock: SetNow, minutes: int, code: int
) -> None:
    fail(client, 5)
    # Trying during the lock does not make it longer.
    clock(NOW + 10 * MINUTE)
    log_in(client, password=WRONG)
    clock(NOW + minutes * MINUTE)

    assert log_in(client).status_code == code


def test_the_count_starts_again_after_the_lock(
    client: TestClient, worker: Employee, clock: SetNow
) -> None:
    fail(client, 5)
    clock(NOW + 15 * MINUTE)

    fail(client, 4)

    assert log_in(client).status_code == 200


def test_a_successful_login_resets_the_count(client: TestClient, worker: Employee) -> None:
    fail(client, 4)
    log_in(client)

    fail(client, 4)

    assert log_in(client).status_code == 200


def test_capital_letters_do_not_give_more_attempts(client: TestClient, worker: Employee) -> None:
    fail(client, 3, "dana")
    fail(client, 2, " DANA ")

    assert log_in(client, "Dana").status_code == 429


def test_an_unknown_username_locks_the_same_way(client: TestClient) -> None:
    fail(client, 5, "nobody")

    assert log_in(client, "nobody").status_code == 429


def test_a_lock_affects_only_that_username(
    client: TestClient, worker: Employee, manager: Employee
) -> None:
    fail(client, 5)

    assert log_in(client, "noa").status_code == 200


def test_wrong_current_password_counts_too(
    session: Session, client: TestClient, worker: Employee
) -> None:
    log_in(client)
    body = {"current_password": WRONG, "new_password": "Battery-staple"}
    for _ in range(5):
        assert client.post("/auth/change-password", json=body).status_code == 400

    right = body | {"current_password": PASSWORD}
    assert client.post("/auth/change-password", json=right).status_code == 429
    assert log_in(client).status_code == 429
    # The device that is already logged in stays logged in.
    assert client.get("/auth/me").status_code == 200


def test_attempts_sent_together_cannot_pass_the_limit(session: Session) -> None:
    def attempt(_: int) -> bool:
        with Session(get_engine()) as own_session:
            try:
                login_limit.count_attempt(own_session, "dana")
            except login_limit.LoginLockedError:
                return False
            return True

    with ThreadPoolExecutor(max_workers=10) as pool:
        allowed = list(pool.map(attempt, range(20)))

    assert allowed.count(True) == login_limit.MAX_ATTEMPTS


def test_a_manager_unlocks_a_user(client: TestClient, worker: Employee, manager: Employee) -> None:
    fail(client, 5)
    with new_client() as office:
        log_in(office, "noa")

        assert office.post("/auth/unlock", json={"username": "Dana"}).status_code == 204

    assert log_in(client).status_code == 200


# Sign-up


def test_sign_up_creates_a_pending_account(session: Session, client: TestClient) -> None:
    response = sign_up(client)

    assert (response.status_code, response.json()) == (201, {"status": "pending"})
    assert session.query(UserAccount).one().employee_id is None
    assert log_in(client, "new1").json()["code"] == "pending_approval"
    assert session.query(SignupDay).one().used == 1


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"password": "weak"}, 422),
        ({"username": "DANA"}, 409),
        ({"work_email": "dana@example.com"}, 409),
        ({"first_name": "  "}, 422),
    ],
)
def test_a_refused_sign_up_uses_no_place(
    session: Session,
    client: TestClient,
    worker: Employee,
    overrides: dict[str, str],
    code: int,
) -> None:
    assert sign_up(client, changes=overrides).status_code == code

    assert sum(day.used for day in session.query(SignupDay)) == 0


def test_the_fiftieth_sign_up_is_the_last(session: Session, client: TestClient) -> None:
    use_places(session, used=49)

    assert sign_up(client, 1).status_code == 201
    refused = sign_up(client, 2)

    assert (refused.status_code, refused.json()["code"]) == (429, "signup_limit_reached")
    assert session.query(UserAccount).count() == 1


def test_a_new_day_has_new_places(session: Session, client: TestClient, clock: SetNow) -> None:
    use_places(session, used=50)

    clock(datetime(2027, 1, 5, 0, 0, tzinfo=LOCAL_ZONE))  # Israel midnight

    assert sign_up(client).status_code == 201


def test_a_rejected_request_still_counts(
    session: Session, client: TestClient, manager: Employee
) -> None:
    sign_up(client)
    account = session.query(UserAccount).filter_by(username="new1").one()

    accounts.reject(session, manager, account)
    session.commit()

    assert session.query(SignupDay).one().used == 1


def test_a_manager_opens_ten_more_places_repeatedly(
    session: Session, client: TestClient, manager: Employee
) -> None:
    use_places(session, used=50)
    log_in(client, "noa")

    first = client.post("/auth/signup-places")
    second = client.post("/auth/signup-places")

    assert first.json() == {"used": 50, "limit": 60}
    assert second.json() == {"used": 50, "limit": 70}
    assert sign_up(client).status_code == 201


def test_extra_places_are_for_that_day_only(
    session: Session, manager: Employee, clock: SetNow
) -> None:
    signup_limit.open_more_places(session, manager)
    clock(NOW + timedelta(days=1))

    places = signup_limit.open_more_places(session, manager)

    assert (places.used, places.limit) == (0, 60)


def test_two_sign_ups_cannot_both_take_the_last_place(session: Session) -> None:
    use_places(session, used=49)

    def take(_: int) -> bool:
        with Session(get_engine()) as own_session:
            try:
                signup_limit.take_place(own_session)
            except signup_limit.SignupLimitError:
                return False
            own_session.commit()
            return True

    with ThreadPoolExecutor(max_workers=5) as pool:
        taken = list(pool.map(take, range(10)))

    assert taken.count(True) == 1


def test_the_first_manager_uses_no_place(session: Session) -> None:
    accounts.create_first_manager(
        session,
        first_name="Noa",
        last_name="Cohen",
        work_email="noa@example.com",
        username="noa",
        password=PASSWORD,
    )

    assert session.query(SignupDay).count() == 0


# Permissions and the database


@pytest.mark.parametrize(
    ("path", "body"),
    [("/auth/signup-places", None), ("/auth/unlock", {"username": "dana"})],
)
def test_only_a_general_manager_may_use_manager_requests(
    session: Session,
    client: TestClient,
    worker: Employee,
    path: str,
    body: dict[str, str] | None,
) -> None:
    assert client.post(path, json=body).status_code == 401

    log_in(client)  # a shift manager
    response = client.post(path, json=body)

    assert (response.status_code, response.json()["code"]) == (403, "not_a_manager")
    assert session.query(SignupDay).count() == 0


def test_the_services_check_permission_too(session: Session, worker: Employee) -> None:
    with pytest.raises(NotAManagerError):
        signup_limit.open_more_places(session, worker)
    with pytest.raises(NotAManagerError):
        login_limit.unlock(session, worker, "dana")


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("login_attempt SET username = 'Dana'", "username_lower_case"),
        ("login_attempt SET failed_attempts = -1", "failed_attempts_not_negative"),
        ("signup_day SET used = -1", "used_not_negative"),
        ("signup_day SET extra = -1", "extra_not_negative"),
    ],
)
def test_database_rejects_bad_counters(session: Session, change: str, rule: str) -> None:
    session.add_all([LoginAttempt(username="dana"), SignupDay(day=NOW.date())])
    session.commit()

    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE {change}"))
