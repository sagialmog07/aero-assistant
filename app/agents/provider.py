"""The OAuth 2.1 authorization server, as the `mcp` library asks for it.

The library parses the requests and checks PKCE and redirect addresses. This file turns its
questions into calls to `services.agent_access`, and commits what they change.

Every client is public: no client secret is issued or stored. A secret in a program that
registered itself protects nothing; PKCE is what ties a code to whoever asked for it.
"""

from collections.abc import Callable

import anyio.to_thread
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import AgentClient, AgentGrant, AgentRequest, AgentToken
from app.services import agent_access

# Where the approval screen of the web app is.
CONSENT_PATH = "/connect-agent"


class Client(OAuthClientInformationFull):
    """There are no scopes: an agent may do what its person may, no more and no less.
    A client that asks for scopes anyway is not refused; it just gets none.
    """

    def validate_scope(self, requested_scope: str | None) -> list[str] | None:
        return []


async def in_database[T](work: Callable[[Session], T]) -> T:
    """Run database work in a thread, in its own transaction."""

    def run() -> T:
        with Session(get_engine()) as session:
            try:
                result = work(session)
            except agent_access.ReusedSecretError:
                session.commit()  # the revocation must stay
                raise
            session.commit()
            return result

    return await anyio.to_thread.run_sync(run)


class Provider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self, origin: str, resource: str) -> None:
        self.origin = origin
        self.resource = resource

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        def work(session: Session) -> OAuthClientInformationFull | None:
            found = agent_access.get_client(session, client_id)
            return None if found is None else _described(found)

        return await in_database(work)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        # The library answers with this same object, so these changes reach the client.
        client_info.token_endpoint_auth_method = "none"
        client_info.client_secret = None
        client_info.client_secret_expires_at = None
        assert client_info.client_id is not None
        client_id = client_info.client_id
        uris = [str(uri) for uri in client_info.redirect_uris or []]

        def work(session: Session) -> None:
            agent_access.register_client(session, client_id, client_info.client_name, uris)

        try:
            await in_database(work)
        except agent_access.RegistrationRefusedError as refused:
            if refused.reason == "redirect_uri":
                raise RegistrationError(
                    "invalid_redirect_uri", "Use at most 5 HTTPS or localhost addresses."
                ) from None
            raise RegistrationError(
                "invalid_client_metadata", "No more clients can be registered now."
            ) from None

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        # A token for some other server must not be asked of this one (RFC 8707).
        if params.resource is not None and params.resource.rstrip("/") != self.resource:
            raise AuthorizeError("invalid_target", "Unknown resource.")
        client_id = _id(client)

        def work(session: Session) -> str:
            return agent_access.open_request(
                session,
                client_id,
                redirect_uri=str(params.redirect_uri),
                redirect_explicit=params.redirect_uri_provided_explicitly,
                state=params.state,
                code_challenge=params.code_challenge,
            )

        try:
            secret = await in_database(work)
        except agent_access.RequestRefusedError:
            raise AuthorizeError("invalid_request", "The request cannot be accepted.") from None
        return f"{self.origin}{CONSENT_PATH}?request={secret}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        client_id = _id(client)

        def work(session: Session) -> AuthorizationCode | None:
            found = agent_access.find_code(session, client_id, authorization_code)
            return None if found is None else self._code(session, found, authorization_code)

        return await in_database(work)

    def _code(self, session: Session, request: AgentRequest, code: str) -> AuthorizationCode:
        assert request.code_expires_at is not None and request.grant_id is not None
        return AuthorizationCode(
            code=code,
            scopes=[],
            expires_at=request.code_expires_at.timestamp(),
            client_id=request.client_id,
            code_challenge=request.code_challenge,
            redirect_uri=AnyUrl(request.redirect_uri),
            redirect_uri_provided_explicitly=request.redirect_explicit,
            resource=self.resource,
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        client_id = _id(client)

        def work(session: Session) -> agent_access.Tokens:
            return agent_access.exchange_code(session, client_id, authorization_code.code)

        return await _traded(work)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        client_id = _id(client)

        def work(session: Session) -> RefreshToken | None:
            found = agent_access.find_refresh(session, client_id, refresh_token)
            if found is None:
                return None
            return RefreshToken(
                token=refresh_token,
                client_id=client_id,
                scopes=[],
                expires_at=int(found.expires_at.timestamp()),
                resource=self.resource,
            )

        return await in_database(work)

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        client_id = _id(client)

        def work(session: Session) -> agent_access.Tokens:
            return agent_access.exchange_refresh(session, client_id, refresh_token.token)

        return await _traded(work)

    async def load_access_token(self, token: str) -> AccessToken | None:
        def work(session: Session) -> AccessToken | None:
            found = agent_access.find_access(session, token)
            return None if found is None else self._access(session, found, token)

        return await in_database(work)

    def _access(self, session: Session, found: AgentToken, token: str) -> AccessToken:
        grant = session.get_one(AgentGrant, found.grant_id)
        return AccessToken(
            token=token,
            client_id=grant.client_id,
            scopes=[],
            expires_at=int(found.expires_at.timestamp()),
            resource=self.resource,
            # Which connection this is; tools look the person up through it.
            subject=str(grant.id),
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        def work(session: Session) -> None:
            if isinstance(token, AccessToken):
                found = agent_access.find_access(session, token.token)
            else:
                found = agent_access.find_refresh(session, token.client_id, token.token)
            if found is not None:
                agent_access.revoke_by_token(session, found.grant_id)

        await in_database(work)


def _id(client: OAuthClientInformationFull) -> str:
    assert client.client_id is not None
    return client.client_id


def _described(client: AgentClient) -> OAuthClientInformationFull:
    return Client(
        client_id=client.id,
        client_name=client.name,
        redirect_uris=[AnyUrl(uri) for uri in client.redirect_uris],
        token_endpoint_auth_method="none",
        grant_types=["authorization_code", "refresh_token"],
    )


async def _traded(work: Callable[[Session], agent_access.Tokens]) -> OAuthToken:
    try:
        tokens = await in_database(work)
    except (agent_access.BadGrantError, agent_access.NotAllowedError):
        raise TokenError("invalid_grant", "This cannot be traded for a token.") from None
    return OAuthToken(
        access_token=tokens.access, refresh_token=tokens.refresh, expires_in=tokens.expires_in
    )
