"""Logging in."""

from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Employee, UserAccount
from app.services import login_records
from app.services.limits.login_limit import clear_attempts, count_attempt
from app.services.login_records import Outcome
from app.services.people.passwords import hash_password, verify_password
from app.services.people.sessions import create_session


class InvalidCredentialsError(Exception):
    """Wrong username or wrong password. Deliberately does not say which."""


class PendingAccountError(Exception):
    """The account is waiting for a manager's approval."""


class BlockedAccountError(Exception):
    """A manager blocked this user."""


class DeactivatedAccountError(Exception):
    """The person left the department."""


@lru_cache
def _decoy_hash() -> str:
    return hash_password("Decoy-password!")


def login(
    session: Session, username: str, password: str, user_agent: str | None = None
) -> tuple[UserAccount, str]:
    """Return the account and a new session token.

    Commits the attempt count (see `login_limit`). The new session is only flushed.
    """
    count_attempt(session, username)
    query = select(UserAccount).where(
        func.lower(UserAccount.username) == func.lower(username.strip())
    )
    account = session.scalars(query).first()
    if account is None:
        # Spend the same time as a real check, so that response times do not reveal
        # which usernames exist.
        verify_password(_decoy_hash(), password)
        login_records.add_and_commit(session, Outcome.UNKNOWN_USER, None, user_agent)
        raise InvalidCredentialsError
    if not verify_password(account.password_hash, password):
        login_records.add_and_commit(session, Outcome.WRONG_PASSWORD, account, user_agent)
        raise InvalidCredentialsError
    clear_attempts(session, username)
    # Checked after the password, so only its owner learns the account's state.
    if account.employee_id is None:
        login_records.add_and_commit(session, Outcome.PENDING, account, user_agent)
        raise PendingAccountError
    if session.get_one(Employee, account.employee_id).deactivated_at is not None:
        login_records.add_and_commit(session, Outcome.DEACTIVATED, account, user_agent)
        raise DeactivatedAccountError
    if account.blocked_at is not None:
        login_records.add_and_commit(session, Outcome.BLOCKED, account, user_agent)
        raise BlockedAccountError
    # Saved with the session by the caller's commit.
    login_records.add(session, Outcome.SUCCESS, account, user_agent)
    return account, create_session(session, account.id, user_agent)
