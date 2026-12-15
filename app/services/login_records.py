"""The record of logins (regulation 10 of the data security regulations, D16).

Every attempt that reaches the password check leaves one row: who, when, and how it ended.
Rows are never changed, and are kept two years (the nightly cleanup removes them then).

Not recorded, on purpose:
- A request the limits turn away (`login_limit`, `address_limit`). It never reaches the
  password check, and recording it would let anyone fill the table.
- The network address. The app keeps it only for the limits, and for minutes (D13).
- What was typed as the username when no such user exists. People sometimes type their
  password there.

`add` only adds the row to the caller's transaction, so a successful login and its record
are saved together. `add_and_commit` is for an attempt that fails: the caller is about to
raise, and nothing else would save the row.
"""

from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Employee, LoginRecord, UserAccount
from app.services.people.permissions import require_manager

USER_AGENT_LENGTH = 300
USERNAME_LENGTH = 100


class Outcome(StrEnum):
    SUCCESS = "success"
    WRONG_PASSWORD = "wrong_password"
    UNKNOWN_USER = "unknown_user"
    # The password was right, but the account may not enter. Only its owner learns this
    # at login, and the record says the same.
    PENDING = "pending"
    BLOCKED = "blocked"
    DEACTIVATED = "deactivated"


def add(
    session: Session, outcome: Outcome, account: UserAccount | None, user_agent: str | None
) -> None:
    session.add(
        LoginRecord(
            account_id=None if account is None else account.id,
            username=None if account is None else account.username[:USERNAME_LENGTH],
            outcome=outcome,
            user_agent=None if user_agent is None else user_agent[:USER_AGENT_LENGTH],
        )
    )


def add_and_commit(
    session: Session, outcome: Outcome, account: UserAccount | None, user_agent: str | None
) -> None:
    add(session, outcome, account, user_agent)
    session.commit()


def records(
    session: Session,
    manager: Employee,
    *,
    limit: int,
    older_than_id: int | None = None,
    username: str | None = None,
    outcome: Outcome | None = None,
) -> list[LoginRecord]:
    """Newest first. A general manager only."""
    require_manager(manager)
    query = select(LoginRecord).order_by(LoginRecord.id.desc()).limit(limit)
    if older_than_id is not None:
        query = query.where(LoginRecord.id < older_than_id)
    if username is not None:
        query = query.where(LoginRecord.username == username.strip().lower())
    if outcome is not None:
        query = query.where(LoginRecord.outcome == outcome)
    return list(session.scalars(query))
