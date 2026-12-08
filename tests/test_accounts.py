from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import cli
from app.db import get_engine
from app.models import DriverLicense, Employee, JobRole, PermissionRole, UserAccount
from app.services.people import accounts
from app.services.people.certifications import Grant
from app.services.people.passwords import WeakPasswordError, verify_password
from app.services.people.permissions import NotAManagerError
from tests.factories import TOOL_2C, flies, make_employee

PASSWORD = "Correct-horse"
NEW_PASSWORD = "Battery-staple"
DETAILS = accounts.EmployeeDetails(
    permission_role=PermissionRole.EMPLOYEE,
    driver_license=DriverLicense.C1,
    shifts_per_week=4,
    is_operator=True,
    certifications=frozenset({Grant(TOOL_2C, JobRole.OPERATOR)}),
)


def sign_up(session: Session, **overrides: Any) -> UserAccount:
    fields: dict[str, str] = {
        "first_name": "Dana",
        "last_name": "Levi",
        "work_email": "dana@example.com",
        "username": "dana",
        "password": PASSWORD,
    }
    return accounts.sign_up(session, **(fields | overrides))


@pytest.fixture
def account(session: Session) -> UserAccount:
    account = sign_up(session)
    session.commit()
    return account


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def manager(session: Session) -> Employee:
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


@pytest.fixture
def shift_manager(session: Session) -> Employee:
    return _saved_employee(session, "shift@example.com", is_shift_manager=True)


def test_sign_up_creates_a_pending_account(session: Session) -> None:
    account = sign_up(session, username=" dana ", work_email=" dana@example.com ")
    session.commit()

    assert (account.username, account.requested_email) == ("dana", "dana@example.com")
    assert account.employee_id is None
    assert session.query(Employee).count() == 0


def test_the_password_is_never_stored_as_text(session: Session, account: UserAccount) -> None:
    row = session.execute(text("SELECT * FROM user_account")).one()

    assert PASSWORD not in str(row)
    assert verify_password(account.password_hash, PASSWORD)


def test_a_weak_password_creates_nothing(session: Session) -> None:
    with pytest.raises(WeakPasswordError):
        sign_up(session, password="password")

    assert session.query(UserAccount).count() == 0


def test_username_is_unique_regardless_of_case(session: Session, account: UserAccount) -> None:
    with pytest.raises(accounts.UsernameTakenError):
        sign_up(session, username="DANA", work_email="other@example.com")


def test_email_of_a_pending_request_is_taken(session: Session, account: UserAccount) -> None:
    with pytest.raises(accounts.EmailTakenError):
        sign_up(session, username="other", work_email="Dana@Example.com")


def test_email_of_an_employee_is_taken(session: Session, manager: Employee) -> None:
    with pytest.raises(accounts.EmailTakenError):
        sign_up(session, work_email="MANAGER@example.com")


def test_approval_creates_the_employee(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    employee = accounts.approve(session, manager, account, DETAILS)
    session.commit()

    assert (employee.first_name, employee.work_email) == ("Dana", "dana@example.com")
    assert (employee.driver_license, employee.flies) == (DriverLicense.C1, flies("operator_2c"))
    assert (account.employee_id, account.approved_by_id) == (employee.id, manager.id)
    assert account.approved_at is not None
    assert (account.requested_first_name, account.requested_email) == (None, None)


def test_rejection_frees_the_username_and_email(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    accounts.reject(session, manager, account)

    assert session.query(UserAccount).count() == 0
    sign_up(session)


def test_an_approved_account_cannot_be_approved_or_rejected(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    accounts.approve(session, manager, account, DETAILS)

    with pytest.raises(accounts.AlreadyApprovedError):
        accounts.approve(session, manager, account, DETAILS)
    with pytest.raises(accounts.AlreadyApprovedError):
        accounts.reject(session, manager, account)


def test_only_a_general_manager_decides_or_resets(
    session: Session, shift_manager: Employee, account: UserAccount
) -> None:
    with pytest.raises(NotAManagerError):
        accounts.approve(session, shift_manager, account, DETAILS)
    with pytest.raises(NotAManagerError):
        accounts.reject(session, shift_manager, account)
    with pytest.raises(NotAManagerError):
        accounts.reset_password(session, shift_manager, account, NEW_PASSWORD)

    assert account.employee_id is None
    assert verify_password(account.password_hash, PASSWORD)


def test_user_changes_their_password(session: Session, account: UserAccount) -> None:
    accounts.change_password(session, account, PASSWORD, NEW_PASSWORD)

    assert verify_password(account.password_hash, NEW_PASSWORD)


@pytest.mark.parametrize(
    ("current", "new", "error"),
    [
        ("Wrong-password", NEW_PASSWORD, accounts.WrongPasswordError),
        (PASSWORD, "weak", WeakPasswordError),
    ],
)
def test_a_refused_change_keeps_the_old_password(
    session: Session,
    account: UserAccount,
    current: str,
    new: str,
    error: type[Exception],
) -> None:
    with pytest.raises(error):
        accounts.change_password(session, account, current, new)

    assert verify_password(account.password_hash, PASSWORD)


def test_temporary_password_must_be_replaced(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    accounts.reset_password(session, manager, account, NEW_PASSWORD)
    assert account.must_change_password
    assert not verify_password(account.password_hash, PASSWORD)

    accounts.change_password(session, account, NEW_PASSWORD, "Another-one!")
    assert not account.must_change_password


def test_temporary_password_follows_the_rules(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    with pytest.raises(WeakPasswordError):
        accounts.reset_password(session, manager, account, "1234")


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ("username = ' '", "username_not_blank"),
        ("requested_first_name = ' '", "requested_details_not_blank"),
        ("requested_email = NULL", "pending_or_approved"),
        ("approved_at = now()", "pending_or_approved"),
        # Linked to an employee while still looking pending.
        ("employee_id = (SELECT id FROM employee)", "pending_or_approved"),
        ("employee_id = 999", "ck_user_account_|fk_user_account_employee_id"),
    ],
)
def test_database_rejects_bad_accounts(
    session: Session, manager: Employee, account: UserAccount, change: str, rule: str
) -> None:
    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE user_account SET {change}"))


@pytest.mark.parametrize(
    ("overrides", "rule"),
    [
        ({"username": "Dana"}, "uq_user_account_username_lower"),
        ({"requested_email": "DANA@example.com"}, "uq_user_account_requested_email_lower"),
    ],
)
def test_database_rejects_duplicates(
    session: Session, account: UserAccount, overrides: dict[str, str], rule: str
) -> None:
    fields = {
        "username": "other",
        "password_hash": "x",
        "requested_first_name": "A",
        "requested_last_name": "B",
        "requested_email": "other@example.com",
    }
    session.add(UserAccount(**(fields | overrides)))

    with pytest.raises(IntegrityError, match=rule):
        session.commit()


def test_one_account_per_employee(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    employee = accounts.approve(session, manager, account, DETAILS)
    second = sign_up(session, username="second", work_email="second@example.com")
    accounts._link(second, employee, approved_by_id=manager.id)

    with pytest.raises(IntegrityError, match="uq_user_account_employee_id"):
        session.commit()


def test_two_managers_cannot_decide_at_once(
    session: Session, manager: Employee, account: UserAccount
) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(UserAccount, account.id)
        second_copy = second.get_one(UserAccount, account.id)

        accounts.approve(first, manager, first_copy, DETAILS)
        first.commit()

        with pytest.raises(StaleDataError):
            accounts.reject(second, manager, second_copy)


def run_command(monkeypatch: pytest.MonkeyPatch, first_password: str, second_password: str) -> int:
    answers = iter(["Noa", "Cohen", "noa@example.com", "noa"])
    typed = iter([first_password, second_password])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr("app.cli.getpass", lambda prompt: next(typed))
    return cli.main(["create-manager"])


def test_command_creates_the_first_manager(
    session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_command(monkeypatch, PASSWORD, PASSWORD) == 0

    account = session.query(UserAccount).one()
    employee = session.get_one(Employee, account.employee_id)
    assert employee.permission_role == PermissionRole.MANAGER
    assert account.approved_by_id is None
    printed = capsys.readouterr()
    assert PASSWORD not in printed.out + printed.err


def test_command_refuses_a_second_first_manager(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_command(monkeypatch, PASSWORD, PASSWORD)

    assert run_command(monkeypatch, PASSWORD, PASSWORD) == 1
    assert session.query(UserAccount).count() == 1


@pytest.mark.parametrize(("first", "second"), [(PASSWORD, NEW_PASSWORD), ("weak", "weak")])
def test_command_creates_nothing_for_a_bad_password(
    session: Session, monkeypatch: pytest.MonkeyPatch, first: str, second: str
) -> None:
    assert run_command(monkeypatch, first, second) == 1

    assert session.query(UserAccount).count() == 0
    assert session.query(Employee).count() == 0


def test_unknown_command_shows_usage() -> None:
    assert cli.main([]) == 2
