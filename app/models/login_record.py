from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LoginRecord(Base):
    """One attempt to log in that reached the password check, and how it ended.

    Append-only, like the audit log: database triggers (see the migration) refuse every
    change, and refuse deletion until the row is two years old.

    There is no foreign key. An account that is deleted (a rejected sign-up) must not
    change this row, and a trigger would refuse the change anyway.
    """

    __tablename__ = "login_record"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # The database's own clock, so the app cannot choose when something "happened".
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Empty when no such user exists.
    account_id: Mapped[int | None]
    # Copied from the account, so it stays after the account is gone. Empty for an unknown
    # user: people sometimes type their password into the username field.
    username: Mapped[str | None]
    # One of `services.login_records.Outcome`.
    outcome: Mapped[str]
    # What the browser said about itself, cut to a safe length. No network address is kept.
    user_agent: Mapped[str | None]

    __table_args__ = (
        # Listing one user's records, newest first.
        Index("ix_login_record_username_id", "username", "id"),
        CheckConstraint("trim(outcome) <> ''", name="outcome_not_blank"),
        CheckConstraint("length(username) <= 100", name="username_length"),
        CheckConstraint("length(user_agent) <= 300", name="user_agent_length"),
    )
