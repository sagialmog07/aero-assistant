from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PushSubscription(Base):
    """A browser that agreed to receive notifications, tied to the login it agreed in.

    A login that was cancelled (logout, block, password reset) gets nothing more.
    """

    __tablename__ = "push_subscription"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("user_session.id", ondelete="CASCADE"), index=True
    )
    # The push service's address for this browser, and the keys that encrypt for it.
    endpoint: Mapped[str] = mapped_column(unique=True)
    p256dh: Mapped[str]
    auth: Mapped[str]

    __table_args__ = (
        CheckConstraint("endpoint LIKE 'https://%'", name="endpoint_https"),
        CheckConstraint("length(endpoint) <= 1000", name="endpoint_length"),
    )
