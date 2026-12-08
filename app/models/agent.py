"""Agents people connect to act for them over MCP (D22).

A client is a program that registered itself. A grant is one person's permission for one
client. An action is something the agent asked to do that waits for the person. Requests and
tokens are kept only as SHA-256 hashes, so reading the database does
not let anyone act as a user.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import ApprovalStatus, text_enum

CLIENT_NAME_LENGTH = 100
REDIRECT_LENGTH = 500
MAX_REDIRECTS = 5
# What a client may send along and get back unchanged.
STATE_LENGTH = 1000
ACTION_KIND_LENGTH = 50
# An action's arguments are a few ids and dates.
ACTION_ARGUMENTS_LENGTH = 2000
# A SHA-256 hash is 64 characters, so a raw secret cannot be stored by mistake.
_HASH = "length({0}) = 64"


class AgentClient(Base):
    """A program that registered, by itself, to ask people for permission. Anyone may
    register: a client can do nothing until a logged-in person approves it.
    """

    __tablename__ = "agent_client"

    id: Mapped[str] = mapped_column(primary_key=True)
    # What the client calls itself. Not checked by anyone, so screens show the address too.
    name: Mapped[str]
    redirect_uris: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            f"trim(name) <> '' AND char_length(name) <= {CLIENT_NAME_LENGTH}", name="name_text"
        ),
        CheckConstraint("char_length(id) <= 64", name="id_length"),
    )


class AgentGrant(Base):
    """One person allowed one client to act for them, until either takes it back."""

    __tablename__ = "agent_grant"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(
        ForeignKey("agent_client.id", ondelete="CASCADE"), index=True
    )
    client: Mapped[AgentClient] = relationship()
    account_id: Mapped[int] = mapped_column(
        ForeignKey("user_account.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set once, never cleared.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Requests in the current minute, to slow down a runaway agent.
    window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    calls: Mapped[int] = mapped_column(server_default=text("0"))

    __table_args__ = (CheckConstraint("calls >= 0", name="calls_not_negative"),)


class AgentRequest(Base):
    """A client asked for permission. Waiting for the person's answer, and after a yes,
    holding the one-time code the client trades for tokens.
    """

    __tablename__ = "agent_request"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(
        ForeignKey("agent_client.id", ondelete="CASCADE"), index=True
    )
    client: Mapped[AgentClient] = relationship()
    # Names this request in the address of the approval screen.
    request_hash: Mapped[str] = mapped_column(unique=True)
    redirect_uri: Mapped[str]
    redirect_explicit: Mapped[bool]
    state: Mapped[str | None]
    # PKCE: only whoever made the matching secret can use the code.
    code_challenge: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set on approval.
    grant_id: Mapped[int | None] = mapped_column(
        ForeignKey("agent_grant.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str | None] = mapped_column(unique=True)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(_HASH.format("request_hash"), name="request_hash_length"),
        CheckConstraint(_HASH.format("code_hash"), name="code_hash_length"),
        CheckConstraint(f"char_length(redirect_uri) <= {REDIRECT_LENGTH}", name="redirect_length"),
        CheckConstraint(f"char_length(state) <= {STATE_LENGTH}", name="state_length"),
        CheckConstraint("char_length(code_challenge) <= 128", name="challenge_length"),
        CheckConstraint(
            "(grant_id IS NULL) = (code_hash IS NULL) "
            "AND (code_hash IS NULL) = (code_expires_at IS NULL) "
            "AND (code_used_at IS NULL OR code_hash IS NOT NULL)",
            name="code_comes_with_a_grant",
        ),
    )


class AgentToken(Base):
    """An access token (short-lived) or a refresh token (traded for new ones once)."""

    __tablename__ = "agent_token"

    id: Mapped[int] = mapped_column(primary_key=True)
    grant_id: Mapped[int] = mapped_column(
        ForeignKey("agent_grant.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # A refresh token that was traded. Seeing it again means someone copied it.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("kind IN ('access', 'refresh')", name="kind"),
        CheckConstraint(_HASH.format("token_hash"), name="token_hash_length"),
        CheckConstraint("expires_at > created_at", name="expires_later"),
    )


class AgentAction(Base):
    """Something an agent asked to do that happens only if its person approves it in the
    app (D22). Rejected is the person saying no.

    Only ids and dates are stored, never words from the agent: what the person reads is
    built from the data as it is when they look.
    """

    __tablename__ = "agent_action"

    id: Mapped[int] = mapped_column(primary_key=True)
    grant_id: Mapped[int] = mapped_column(
        ForeignKey("agent_grant.id", ondelete="CASCADE"), index=True
    )
    grant: Mapped[AgentGrant] = relationship()
    kind: Mapped[str]
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[ApprovalStatus] = mapped_column(text_enum(ApprovalStatus, "status"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(
            f"trim(kind) <> '' AND char_length(kind) <= {ACTION_KIND_LENGTH}", name="kind_text"
        ),
        CheckConstraint(
            f"char_length(arguments::text) <= {ACTION_ARGUMENTS_LENGTH}", name="arguments_length"
        ),
        CheckConstraint("expires_at > created_at", name="expires_later"),
        CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)", name="decided_when_not_pending"
        ),
        # An agent that asks again for what already waits adds nothing.
        Index(
            "uq_agent_action_waiting",
            "grant_id",
            "kind",
            "arguments",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
