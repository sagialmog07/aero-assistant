"""Permission for an agent to act for a person (D22): the data and rules behind OAuth.

A client registers itself, asks for permission, and a logged-in person approves. The client
gets a one-time code, trades it for tokens, and every later request is checked against the
person's account as it is at that moment. Only hashes of secrets are stored.

Functions flush but do not commit.
"""

import secrets
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from urllib.parse import urlsplit

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session

from app import local_time
from app.config import get_settings
from app.models import (
    CLIENT_NAME_LENGTH,
    MAX_REDIRECTS,
    REDIRECT_LENGTH,
    STATE_LENGTH,
    AgentClient,
    AgentGrant,
    AgentRequest,
    AgentToken,
    Employee,
    UserAccount,
)
from app.services import audit
from app.services.people.passwords import is_too_old

# How long the person has to answer the approval screen.
REQUEST_LIFETIME = timedelta(minutes=10)
CODE_LIFETIME = timedelta(seconds=60)
ACCESS_LIFETIME = timedelta(hours=1)
# Counted from the last use: every refresh gives a new one.
REFRESH_LIFETIME = timedelta(days=30)
# Anyone can register a client, so what registering can fill is limited.
MAX_CLIENTS = 1000
UNUSED_CLIENT = timedelta(days=1)
MAX_PENDING_REQUESTS = 20
CALLS_PER_MINUTE = 120
MAX_LISTED = 50

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class RegistrationRefusedError(Exception):
    """The client cannot be registered. `reason` is "redirect_uri" or "full"."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RequestRefusedError(Exception):
    """A request for permission that cannot be opened."""


class UnknownRequestError(Exception):
    """No request is waiting under that name: it is wrong, answered or too old."""


class BadGrantError(Exception):
    """The code or token cannot be traded."""


class ReusedSecretError(BadGrantError):
    """A one-time secret came back, so someone copied it. The grant is now revoked,
    and the caller must still commit that.
    """


class UnknownGrantError(Exception):
    """No connected agent of this account has that id."""


class NotAllowedError(Exception):
    """The connection is gone, or its owner may not use the app now."""


class TooManyCallsError(Exception):
    """More requests in a minute than any person's agent needs."""


@dataclass(frozen=True)
class Tokens:
    access: str
    refresh: str
    expires_in: int


def _hash(secret: str) -> str:
    # A fast hash is enough: the secret is long and random.
    return sha256(secret.encode()).hexdigest()


def _new_secret() -> str:
    return secrets.token_urlsafe(32)


def allowed_redirect(uri: str) -> bool:
    """HTTPS, or a program on the person's own computer. Never anything else, so that a
    code cannot travel unencrypted or into a script address.
    """
    if len(uri) > REDIRECT_LENGTH:
        return False
    parts = urlsplit(uri)
    if parts.fragment or parts.username is not None or not parts.hostname:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK)


def host_of(uri: str) -> str:
    """The server a redirect address goes to, as shown to the person."""
    return urlsplit(uri).netloc


def _clean_name(name: str | None) -> str:
    # Control and direction characters could make the approval screen read differently.
    printable = "".join(c for c in name or "" if not unicodedata.category(c).startswith("C"))
    return printable.strip()[:CLIENT_NAME_LENGTH].strip()


def register_client(
    session: Session, client_id: str, name: str | None, redirect_uris: list[str]
) -> AgentClient:
    if not 1 <= len(redirect_uris) <= MAX_REDIRECTS or not all(
        map(allowed_redirect, redirect_uris)
    ):
        raise RegistrationRefusedError("redirect_uri")
    now = local_time.now()
    if _client_count(session) >= MAX_CLIENTS:
        remove_unused_clients(session)
        if _client_count(session) >= MAX_CLIENTS:
            raise RegistrationRefusedError("full")
    host = urlsplit(redirect_uris[0]).hostname or ""
    client = AgentClient(
        id=client_id,
        name=_clean_name(name) or host[:CLIENT_NAME_LENGTH],
        redirect_uris=redirect_uris,
        created_at=now,
    )
    session.add(client)
    session.flush()
    return client


def _client_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(AgentClient)) or 0


def remove_unused_clients(session: Session) -> int:
    """Clients that nobody approved, a day after registering."""
    statement = delete(AgentClient).where(
        AgentClient.created_at < local_time.now() - UNUSED_CLIENT,
        ~exists().where(AgentGrant.client_id == AgentClient.id),
    )
    return len(session.scalars(statement.returning(AgentClient.id)).all())


def get_client(session: Session, client_id: str) -> AgentClient | None:
    return session.get(AgentClient, client_id) if len(client_id) <= 64 else None


def open_request(
    session: Session,
    client_id: str,
    *,
    redirect_uri: str,
    redirect_explicit: bool,
    state: str | None,
    code_challenge: str,
) -> str:
    """Keep what the client asked for, until the person answers. Returns the secret that
    names it in the approval screen's address.
    """
    client = get_client(session, client_id)
    if client is None or redirect_uri not in client.redirect_uris:
        raise RequestRefusedError
    if (state is not None and len(state) > STATE_LENGTH) or not 43 <= len(code_challenge) <= 128:
        raise RequestRefusedError
    now = local_time.now()
    unanswered = (AgentRequest.client_id == client_id, AgentRequest.grant_id.is_(None))
    session.execute(delete(AgentRequest).where(*unanswered, AgentRequest.expires_at <= now))
    waiting = session.scalar(select(func.count()).select_from(AgentRequest).where(*unanswered))
    if (waiting or 0) >= MAX_PENDING_REQUESTS:
        raise RequestRefusedError
    secret = _new_secret()
    session.add(
        AgentRequest(
            client_id=client_id,
            request_hash=_hash(secret),
            redirect_uri=redirect_uri,
            redirect_explicit=redirect_explicit,
            state=state,
            code_challenge=code_challenge,
            created_at=now,
            expires_at=now + REQUEST_LIFETIME,
        )
    )
    session.flush()
    return secret


def pending_request(session: Session, secret: str, *, lock: bool = False) -> AgentRequest:
    query = select(AgentRequest).where(
        AgentRequest.request_hash == _hash(secret),
        AgentRequest.grant_id.is_(None),
        AgentRequest.expires_at > local_time.now(),
    )
    found = session.scalar(query.with_for_update() if lock else query)
    if found is None:
        raise UnknownRequestError
    return found


def approve(
    session: Session, account: UserAccount, employee: Employee, secret: str
) -> tuple[AgentRequest, str]:
    """The person said yes. Returns the request and a one-time code for the client.

    The caller has checked that the person may use the app.
    """
    request = pending_request(session, secret, lock=True)
    now = local_time.now()
    # Connecting the same client again replaces the earlier connection.
    session.execute(
        update(AgentGrant)
        .where(
            AgentGrant.account_id == account.id,
            AgentGrant.client_id == request.client_id,
            AgentGrant.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    grant = AgentGrant(client_id=request.client_id, account_id=account.id, created_at=now)
    session.add(grant)
    session.flush()
    code = _new_secret()
    request.grant_id = grant.id
    request.code_hash = _hash(code)
    request.code_expires_at = now + CODE_LIFETIME
    audit.record(
        session,
        audit.Action.AGENT_CONNECTED,
        employee,
        audit.Subject.ACCOUNT,
        subject_id=account.id,
        subject_name=account.username,
        after={"agent": request.client.name, "address": host_of(request.redirect_uri)},
    )
    session.flush()
    return request, code


def deny(session: Session, secret: str) -> AgentRequest:
    """The person said no. The request is gone; what it held is returned."""
    request = pending_request(session, secret, lock=True)
    _ = request.client  # loaded before the row goes
    session.delete(request)
    session.flush()
    return request


def find_code(session: Session, client_id: str, code: str) -> AgentRequest | None:
    """The approved request behind a code, used or not: a used one must reach
    `exchange_code`, which treats it as stolen.
    """
    return session.scalar(
        select(AgentRequest).where(
            AgentRequest.code_hash == _hash(code), AgentRequest.client_id == client_id
        )
    )


def exchange_code(session: Session, client_id: str, code: str) -> Tokens:
    """Trade a code for tokens, once. The caller has checked the PKCE secret."""
    request = session.scalar(
        select(AgentRequest)
        .where(AgentRequest.code_hash == _hash(code), AgentRequest.client_id == client_id)
        .with_for_update()
    )
    if request is None or request.grant_id is None or request.code_expires_at is None:
        raise BadGrantError
    grant = session.get_one(AgentGrant, request.grant_id)
    if request.code_used_at is not None:
        _revoke_stolen(session, grant, "code_used_twice")
        raise ReusedSecretError
    now = local_time.now()
    if request.code_expires_at <= now:
        raise BadGrantError
    _require_usable(session, grant)
    request.code_used_at = now
    return _issue(session, grant)


def find_refresh(session: Session, client_id: str, token: str) -> AgentToken | None:
    """A refresh token of a live connection, traded or not (see `find_code`)."""
    return session.scalar(
        select(AgentToken)
        .join(AgentGrant, AgentGrant.id == AgentToken.grant_id)
        .where(
            AgentToken.token_hash == _hash(token),
            AgentToken.kind == "refresh",
            AgentGrant.client_id == client_id,
            AgentGrant.revoked_at.is_(None),
        )
    )


def exchange_refresh(session: Session, client_id: str, token: str) -> Tokens:
    """Trade a refresh token for new tokens, once."""
    found = find_refresh(session, client_id, token)
    if found is None:
        raise BadGrantError
    # Locked, so the same token sent twice at once is traded once.
    session.refresh(found, with_for_update=True)
    grant = session.get_one(AgentGrant, found.grant_id)
    if found.used_at is not None:
        _revoke_stolen(session, grant, "refresh_token_used_twice")
        raise ReusedSecretError
    if found.expires_at <= local_time.now():
        raise BadGrantError
    _require_usable(session, grant)
    found.used_at = local_time.now()
    return _issue(session, grant)


def _issue(session: Session, grant: AgentGrant) -> Tokens:
    now = local_time.now()
    access, refresh = _new_secret(), _new_secret()
    for kind, secret, lifetime in (
        ("access", access, ACCESS_LIFETIME),
        ("refresh", refresh, REFRESH_LIFETIME),
    ):
        session.add(
            AgentToken(
                grant_id=grant.id,
                kind=kind,
                token_hash=_hash(secret),
                created_at=now,
                expires_at=now + lifetime,
            )
        )
    session.flush()
    return Tokens(access, refresh, int(ACCESS_LIFETIME.total_seconds()))


def find_access(session: Session, token: str) -> AgentToken | None:
    """A valid access token whose owner may use the app right now."""
    found = session.scalar(
        select(AgentToken).where(
            AgentToken.token_hash == _hash(token),
            AgentToken.kind == "access",
            AgentToken.expires_at > local_time.now(),
        )
    )
    if found is None:
        return None
    try:
        _require_usable(session, session.get_one(AgentGrant, found.grant_id))
    except NotAllowedError:
        return None
    return found


def _require_usable(session: Session, grant: AgentGrant) -> Employee:
    """The same conditions as using the app in a browser (`api.deps.ready_login`)."""
    account = session.get_one(UserAccount, grant.account_id)
    if (
        grant.revoked_at is not None
        or account.employee_id is None
        or account.blocked_at is not None
        or account.must_change_password
        or is_too_old(account.password_changed_at, get_settings().password_max_age_days)
    ):
        raise NotAllowedError
    employee = session.get_one(Employee, account.employee_id)
    if employee.deactivated_at is not None:
        raise NotAllowedError
    return employee


def person_of(session: Session, grant: AgentGrant) -> Employee:
    """Who a connection acts for, if it may be used now. Locks nothing."""
    return _require_usable(session, grant)


def owner_of(session: Session, grant_id: int) -> tuple[AgentGrant, Employee]:
    """A live connection and the person it acts for, locked until the transaction ends, so
    that it cannot be disconnected while something is done in its name.
    """
    # The account first: a block and a password change lock it before the connection, so
    # taking them in the same order means the two cannot deadlock.
    account_id = session.scalar(select(AgentGrant.account_id).where(AgentGrant.id == grant_id))
    if account_id is not None:
        session.get(UserAccount, account_id, with_for_update={"key_share": True})
    grant = session.get(AgentGrant, grant_id, with_for_update=True)
    if grant is None:
        raise NotAllowedError
    return grant, _require_usable(session, grant)


def address_of(session: Session, grant: AgentGrant) -> str:
    """Where the connection's answers went when the person approved it."""
    query = select(AgentRequest.redirect_uri).where(AgentRequest.grant_id == grant.id)
    return host_of(session.scalar(query) or grant.client.redirect_uris[0])


def use(session: Session, grant_id: int) -> Employee:
    """Count one request of an agent and return the person it acts for."""
    grant = session.get(AgentGrant, grant_id, with_for_update=True)
    if grant is None:
        raise NotAllowedError
    employee = _require_usable(session, grant)
    now = local_time.now()
    if grant.window_started_at is None or now - grant.window_started_at >= timedelta(minutes=1):
        grant.window_started_at, grant.calls = now, 0
    if grant.calls >= CALLS_PER_MINUTE:
        raise TooManyCallsError
    grant.calls += 1
    grant.last_used_at = now
    session.flush()
    return employee


def own_grants(session: Session, account_id: int) -> list[tuple[AgentGrant, str]]:
    """The account's connected agents, newest first, each with the address it answers at."""
    still_holds_a_token = exists().where(
        AgentToken.grant_id == AgentGrant.id,
        AgentToken.used_at.is_(None),
        AgentToken.expires_at > local_time.now(),
    )
    query = (
        select(AgentGrant, AgentRequest.redirect_uri)
        .outerjoin(AgentRequest, AgentRequest.grant_id == AgentGrant.id)
        .where(
            AgentGrant.account_id == account_id,
            AgentGrant.revoked_at.is_(None),
            still_holds_a_token,
        )
        .order_by(AgentGrant.created_at.desc(), AgentGrant.id.desc())
        .limit(MAX_LISTED)
    )
    return [
        (grant, host_of(uri or grant.client.redirect_uris[0]))
        for grant, uri in session.execute(query)
    ]


def disconnect(session: Session, employee: Employee, account_id: int, grant_id: int) -> None:
    """Take back one of the account's own connections. Someone else's, a revoked one and
    a missing one all raise the same error.
    """
    grant = session.get(AgentGrant, grant_id)
    if grant is None or grant.account_id != account_id or grant.revoked_at is not None:
        raise UnknownGrantError
    _revoke(session, grant, actor=employee, reason=None)


def revoke_by_token(session: Session, grant_id: int) -> None:
    """The client itself gave up a token: the whole connection ends."""
    grant = session.get(AgentGrant, grant_id)
    if grant is not None and grant.revoked_at is None:
        _revoke(session, grant, actor=None, reason="client_asked")


def _revoke_stolen(session: Session, grant: AgentGrant, reason: str) -> None:
    if grant.revoked_at is None:
        _revoke(session, grant, actor=None, reason=reason)


def _revoke(
    session: Session, grant: AgentGrant, *, actor: Employee | None, reason: str | None
) -> None:
    grant.revoked_at = local_time.now()
    account = session.get_one(UserAccount, grant.account_id)
    after = {"agent": grant.client.name}
    if reason is not None:
        after["reason"] = reason
    audit.record(
        session,
        audit.Action.AGENT_DISCONNECTED,
        actor,
        audit.Subject.ACCOUNT,
        subject_id=account.id,
        subject_name=account.username,
        after=after,
    )
    session.flush()


def revoke_all(session: Session, account_id: int) -> None:
    """Every connection of an account, for a password change or reset, a block or a
    deactivation. Those write their own audit row.
    """
    session.execute(
        update(AgentGrant)
        .where(AgentGrant.account_id == account_id, AgentGrant.revoked_at.is_(None))
        .values(revoked_at=local_time.now())
    )
