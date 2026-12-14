"""Actions an agent asked for, waiting for its person's approval inside the app (D22).

An agent can only add a row here. The action runs in `approve`, which is reached from the
app with the person's own login, never over MCP: as that person, with their permissions at
that moment, and only if what would happen is still what they were shown.

Functions flush but do not commit.
"""

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import Session, contains_eager

from app import local_time
from app.models import (
    AgentAction,
    AgentGrant,
    ApprovalStatus,
    Employee,
    Notification,
    UserAccount,
)
from app.services import agent_access, audit
from app.services.agent_action_kinds import KINDS
from app.services.agent_kind import Description, ImpossibleError, Kind, NoSuchThingError
from app.services.messaging import notifications
from app.services.people.permissions import NotAManagerError

# How long the person has to answer. What they approve is shown as it is when they look.
LIFETIME = timedelta(hours=24)
# How long an expired row stays, so that the agent can still learn what happened.
KEPT = timedelta(days=7)
MAX_WAITING = 20


class InvalidActionError(Exception):
    """Not a known kind of action, or arguments that do not fit it."""


class TooManyWaitingError(Exception):
    """The person has `MAX_WAITING` actions they have not answered."""


class UnknownActionError(Exception):
    """No action of this account waits under that id: it is someone else's, answered,
    expired, or its connection ended.
    """


class ActionChangedError(Exception):
    """What would happen is no longer what the person was shown."""


@dataclass(frozen=True)
class Waiting:
    action: AgentAction
    agent: str
    address: str
    # Empty when the person may not do this any more: it can only be rejected.
    description: Description | None


def _parse(kind: str, arguments: dict[str, Any]) -> tuple[Kind[Any], BaseModel]:
    found = KINDS.get(kind)
    if found is None:
        raise InvalidActionError
    try:
        return found, found.arguments.model_validate(arguments)
    except ValidationError:
        raise InvalidActionError from None


def _lock_account(session: Session, account_id: int) -> None:
    """Before any lock on a connection, the order in which a block and a password change
    take them, so the two cannot deadlock. Also keeps two connections of one account from
    passing `MAX_WAITING` together.
    """
    session.get(UserAccount, account_id, with_for_update={"key_share": True})


def request(session: Session, grant_id: int, kind: str, arguments: dict[str, Any]) -> AgentAction:
    """An agent asks. Nothing is done: the action is kept until the person answers.

    Refused like the action itself would be if the person may not do it. Asking again for
    what already waits returns the same row.
    """
    grant, person = agent_access.owner_of(session, grant_id)
    found, parsed = _parse(kind, arguments)
    description = found.describe(session, person, parsed)
    stored = parsed.model_dump(mode="json")
    now = local_time.now()
    of_account = select(AgentGrant.id).where(AgentGrant.account_id == grant.account_id)
    still_waiting = (
        AgentAction.grant_id.in_(of_account),
        AgentAction.status == ApprovalStatus.PENDING,
    )
    session.execute(delete(AgentAction).where(*still_waiting, AgentAction.expires_at <= now))
    same = session.scalar(
        select(AgentAction).where(
            AgentAction.grant_id == grant.id,
            AgentAction.status == ApprovalStatus.PENDING,
            AgentAction.kind == kind,
            AgentAction.arguments == stored,
        )
    )
    if same is not None:
        return same
    count = session.scalar(select(func.count()).select_from(AgentAction).where(*still_waiting))
    if (count or 0) >= MAX_WAITING:
        raise TooManyWaitingError
    action = AgentAction(
        grant=grant,
        kind=kind,
        arguments=stored,
        status=ApprovalStatus.PENDING,
        created_at=now,
        expires_at=now + LIFETIME,
    )
    session.add(action)
    session.flush()
    _record(session, audit.Action.AGENT_ACTION_REQUESTED, person, action, description.subject)
    _tell(session, person)
    return action


def status_of(session: Session, grant_id: int, action_id: int) -> str:
    """What became of an action this connection asked for. Another connection's action
    is as unknown as a missing one.
    """
    action = session.get(AgentAction, action_id)
    if action is None or action.grant_id != grant_id:
        raise UnknownActionError
    if action.status == ApprovalStatus.PENDING and action.expires_at <= local_time.now():
        return "expired"
    return action.status.value


def _tell(session: Session, person: Employee) -> None:
    """One unread message at a time, however much the agent asks."""
    unread = exists().where(
        Notification.employee_id == person.id,
        Notification.kind == "agent_action_waiting",
        Notification.read_at.is_(None),
    )
    if not session.scalar(select(unread)):
        notifications.notify(session, [person.id], "agent_action_waiting", {})


def _of_account(account_id: int) -> tuple[Any, ...]:
    return (
        AgentGrant.account_id == account_id,
        AgentGrant.revoked_at.is_(None),
        AgentAction.status == ApprovalStatus.PENDING,
        AgentAction.expires_at > local_time.now(),
    )


def waiting(session: Session, account_id: int, person: Employee) -> list[Waiting]:
    """What waits for this account's answer, oldest first. Changes nothing."""
    query = (
        select(AgentAction)
        .join(AgentAction.grant)
        .options(contains_eager(AgentAction.grant))
        .where(*_of_account(account_id))
        .order_by(AgentAction.created_at, AgentAction.id)
        .limit(MAX_WAITING)
    )
    listed = []
    for action in session.scalars(query):
        try:
            found, arguments = _parse(action.kind, action.arguments)
            description = found.describe(session, person, arguments)
        except (InvalidActionError, NotAManagerError, NoSuchThingError, ImpossibleError):
            description = None
        listed.append(
            Waiting(
                action=action,
                agent=action.grant.client.name,
                address=agent_access.address_of(session, action.grant),
                description=description,
            )
        )
    return listed


def _locked(session: Session, account_id: int, action_id: int) -> AgentAction:
    """The action and its connection, locked: it is answered once, and a disconnection
    waits until then.
    """
    _lock_account(session, account_id)
    query = (
        select(AgentAction)
        .join(AgentAction.grant)
        .options(contains_eager(AgentAction.grant))
        .where(AgentAction.id == action_id, *_of_account(account_id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    action = session.scalar(query)
    if action is None:
        raise UnknownActionError
    return action


def _hold_first(session: Session, account_id: int, person: Employee, action_id: int) -> None:
    """`Kind.hold_first`, read without a lock: these locks come before the account's own."""
    query = (
        select(AgentAction.kind, AgentAction.arguments)
        .join(AgentAction.grant)
        .where(AgentAction.id == action_id, *_of_account(account_id))
    )
    asked = session.execute(query).first()
    if asked is None:
        return  # `_locked` refuses it
    found, arguments = _parse(asked.kind, asked.arguments)
    try:
        found.describe(session, person, arguments)  # permission first
        found.hold_first(session, person, arguments)
    except (NoSuchThingError, ImpossibleError):
        raise InvalidActionError from None


def approve(
    session: Session, account_id: int, person: Employee, action_id: int, fingerprint: str
) -> None:
    """The person said yes to what `fingerprint` names: do it, as them.

    The caller has checked that the person is logged in to the app and may use it. A
    refusal by the service leaves the action waiting; the caller then commits nothing.
    """
    _hold_first(session, account_id, person, action_id)
    action = _locked(session, account_id, action_id)
    found, arguments = _parse(action.kind, action.arguments)
    try:
        found.describe(session, person, arguments)  # permission first, before locking more
        found.hold(session, arguments)
        description = found.describe(session, person, arguments)
        if description.fingerprint != fingerprint:
            raise ActionChangedError
        found.run(session, person, arguments)
    except (NoSuchThingError, ImpossibleError):
        raise InvalidActionError from None
    action.status = ApprovalStatus.APPROVED
    action.decided_at = local_time.now()
    _record(session, audit.Action.AGENT_ACTION_APPROVED, person, action, description.subject)
    session.flush()


def reject(session: Session, account_id: int, person: Employee, action_id: int) -> None:
    """The person said no. Nothing is done."""
    action = _locked(session, account_id, action_id)
    action.status = ApprovalStatus.REJECTED
    action.decided_at = local_time.now()
    _record(session, audit.Action.AGENT_ACTION_REJECTED, person, action, None)
    session.flush()


def _record(
    session: Session,
    what: audit.Action,
    person: Employee,
    action: AgentAction,
    subject: str | None,
) -> None:
    audit.record(
        session,
        what,
        person,
        audit.Subject.AGENT_ACTION,
        subject_id=action.id,
        subject_name=subject,
        after={
            "agent": action.grant.client.name,
            "action": action.kind,
            "arguments": action.arguments,
        },
    )
