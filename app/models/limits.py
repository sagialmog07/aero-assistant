"""Counters that slow down abuse. Each row is updated under a lock."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LoginAttempt(Base):
    """Wrong passwords in a row for one username, whether or not such a user exists."""

    __tablename__ = "login_attempt"

    username: Mapped[str] = mapped_column(primary_key=True)  # stored in lower case
    failed_attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("username = lower(username)", name="username_lower_case"),
        CheckConstraint("failed_attempts >= 0", name="failed_attempts_not_negative"),
    )


class SignupDay(Base):
    """Sign-ups on one day (Israel time), and the extra places managers opened."""

    __tablename__ = "signup_day"

    day: Mapped[date] = mapped_column(primary_key=True)
    used: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    extra: Mapped[int] = mapped_column(default=0, server_default=text("0"))

    __table_args__ = (
        CheckConstraint("used >= 0", name="used_not_negative"),
        CheckConstraint("extra >= 0", name="extra_not_negative"),
    )


class AddressAttempt(Base):
    """Attempts to log in or sign up from one network address, in the current window."""

    __tablename__ = "address_attempt"

    action: Mapped[str] = mapped_column(String(16), primary_key=True)
    address: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int]
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (CheckConstraint("attempts >= 0", name="attempts_not_negative"),)
