"""Phone notifications (web push). Off until both VAPID keys are set.

What reaches the phone says only that there is a new message; the content stays in the app,
so nothing personal passes through the browser maker's servers or shows on a locked screen.
"""

import json
import logging
from typing import Any
from urllib.parse import urlsplit

from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PushSubscription, UserAccount, UserSession
from app.services import jobs

JOB = "push"
# The only servers the app will send to. The address comes from the browser, so without this
# list anyone could make the server call any address, also ones inside the host's network.
PUSH_HOSTS = (
    "fcm.googleapis.com",  # Chrome, Android, Edge
    "updates.push.services.mozilla.com",  # Firefox
    "push.apple.com",  # Safari, iPhone
    "notify.windows.com",  # Windows
)
MAX_PER_LOGIN = 3
TIMEOUT_SECONDS = 10
# A message that could not be delivered for a day is old news.
KEEP_SECONDS = 24 * 60 * 60

logger = logging.getLogger(__name__)


class UnknownPushServiceError(Exception):
    """The address is not one of the known push services."""


def enabled() -> bool:
    settings = get_settings()
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def allowed_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    known = any(host == name or host.endswith("." + name) for name in PUSH_HOSTS)
    # Backslashes and "@" are read differently by different programs: refuse both.
    plain = "\\" not in endpoint and "@" not in parts.netloc
    return parts.scheme == "https" and port in (None, 443) and known and plain


def subscribe(session: Session, login: UserSession, endpoint: str, p256dh: str, auth: str) -> None:
    if not allowed_endpoint(endpoint):
        raise UnknownPushServiceError
    values = {"session_id": login.id, "endpoint": endpoint, "p256dh": p256dh, "auth": auth}
    # The same browser subscribing again, perhaps as someone else: the newest login wins.
    session.execute(
        insert(PushSubscription)
        .values(**values)
        .on_conflict_do_update(index_elements=[PushSubscription.endpoint], set_=values)
    )
    extra = (
        select(PushSubscription.id)
        .where(PushSubscription.session_id == login.id)
        .order_by(PushSubscription.id.desc())
        .offset(MAX_PER_LOGIN)
    )
    session.execute(delete(PushSubscription).where(PushSubscription.id.in_(extra)))


def unsubscribe(session: Session, login: UserSession, endpoint: str) -> None:
    session.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == endpoint, PushSubscription.session_id == login.id
        )
    )


@jobs.handler(JOB)
def deliver(session: Session, payload: dict[str, Any]) -> None:
    """Ping every logged-in, subscribed browser of these people. A failure to reach one is
    logged and not retried: retrying would ping all the others again.
    """
    if not enabled():
        return
    query = (
        select(PushSubscription)
        .join(UserSession, UserSession.id == PushSubscription.session_id)
        .join(UserAccount, UserAccount.id == UserSession.account_id)
        .where(
            UserAccount.employee_id.in_(payload["employee_ids"]),
            UserSession.revoked_at.is_(None),
            UserAccount.blocked_at.is_(None),
        )
    )
    for subscription in session.scalars(query):
        status = send(subscription)
        if status in (404, 410):  # the browser gave the subscription up
            session.delete(subscription)


def send(subscription: PushSubscription) -> int | None:
    """The push service's refusal status, or None if it accepted or could not be reached."""
    settings = get_settings()
    assert settings.vapid_private_key is not None
    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=json.dumps({"kind": "new_message"}),
            vapid_private_key=settings.vapid_private_key.get_secret_value(),
            vapid_claims={"sub": settings.vapid_subject},
            ttl=KEEP_SECONDS,
            timeout=TIMEOUT_SECONDS,
        )
    except WebPushException as error:
        status = None if error.response is None else int(error.response.status_code)
        logger.warning("push refused with status %s", status)
        return status
    except Exception as error:
        # Only the kind: the message may hold the subscription's address.
        logger.warning("push failed: %s", type(error).__name__)
    return None
