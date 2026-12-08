from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class UserSession(Base):
    """One logged-in device. It has no expiry and works until it is cancelled."""

    __tablename__ = "user_session"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"), index=True
    )
    # SHA-256 of the token. Someone who reads the database cannot log in with it.
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Shown in "my devices". Updated at most once an hour (see `services.people.sessions`).
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # What the browser said about itself at login, cut to a safe length. Display only.
    user_agent: Mapped[str | None]
    # Set once, on cancellation, and never cleared. So no version column is needed.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # A SHA-256 hash is 64 characters, so a raw token cannot be stored by mistake.
        CheckConstraint("length(token_hash) = 64", name="token_hash_length"),
        CheckConstraint("length(user_agent) <= 300", name="user_agent_length"),
    )
