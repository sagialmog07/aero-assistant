from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class UserAccount(Base):
    """Login details. An account is pending until a general manager approves it.

    Pending: holds the name and email the person asked for, and has no employee.
    Approved: points to an employee, which from then on holds the name and email, so
    the requested ones are cleared and the two can never disagree.
    """

    __tablename__ = "user_account"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column()
    # An Argon2 hash. The password itself is never stored.
    password_hash: Mapped[str]
    # Set when a manager gave a temporary password.
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default=false())
    # When the user last chose their password. It must be replaced after PASSWORD_MAX_AGE_DAYS.
    password_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Which terms of use the user agreed to when signing up, and when. Empty for accounts
    # made without the sign-up screen.
    terms_version: Mapped[str | None]
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    requested_first_name: Mapped[str | None]
    requested_last_name: Mapped[str | None]
    requested_email: Mapped[str | None] = mapped_column()

    employee_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"), unique=True)
    # Empty only for the first manager, who is created by a command.
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A blocked user cannot use the app. They can still be scheduled.
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    blocked_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        Index("uq_user_account_username_lower", func.lower(username), unique=True),
        # Empty values do not count as duplicates, so this covers pending requests.
        Index("uq_user_account_requested_email_lower", func.lower(requested_email), unique=True),
        CheckConstraint("trim(username) <> ''", name="username_not_blank"),
        CheckConstraint(
            "(terms_version IS NULL) = (terms_accepted_at IS NULL)", name="terms_version_and_time"
        ),
        CheckConstraint(
            "trim(requested_first_name) <> '' AND trim(requested_last_name) <> '' "
            "AND trim(requested_email) <> ''",
            name="requested_details_not_blank",
        ),
        CheckConstraint(
            "(employee_id IS NULL AND requested_first_name IS NOT NULL "
            "AND requested_last_name IS NOT NULL AND requested_email IS NOT NULL "
            "AND approved_by_id IS NULL AND approved_at IS NULL) OR "
            "(employee_id IS NOT NULL AND requested_first_name IS NULL "
            "AND requested_last_name IS NULL AND requested_email IS NULL "
            "AND approved_at IS NOT NULL)",
            name="pending_or_approved",
        ),
        CheckConstraint(
            "(blocked_at IS NULL) = (blocked_by_id IS NULL)", name="block_records_who_and_when"
        ),
        CheckConstraint(
            "blocked_at IS NULL OR employee_id IS NOT NULL", name="only_approved_blocked"
        ),
        CheckConstraint("blocked_by_id <> employee_id", name="cannot_block_self"),
    )
