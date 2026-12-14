"""The MCP server and its OAuth endpoints, as one ASGI app that answers at the root of the
site (the protocols fix these addresses, so they cannot live under /api).

A new one is made for every app: the library's session manager can be started only once.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlsplit

import anyio.to_thread
from mcp.server.auth.routes import build_metadata
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.agents import (
    action_tools,
    lookup_tools,
    people_tools,
    planning_tools,
    record_tools,
    request_tools,
    shift_tools,
    tools,
    write_tools,
)
from app.agents.provider import Provider
from app.api.client_address import client_address
from app.db import get_engine
from app.services.limits import address_limit

MCP_PATH = "/mcp"
_METADATA_PATH = "/.well-known/oauth-authorization-server"
_RESOURCE_PATH = "/.well-known/oauth-protected-resource"
# Every address the app answers at. All other paths belong to the web app and the API.
PATHS = (
    MCP_PATH,
    "/authorize",
    "/token",
    "/register",
    "/revoke",
    _METADATA_PATH,
    _RESOURCE_PATH,
    f"{_RESOURCE_PATH}{MCP_PATH}",
)
# Far more than any of these requests needs.
MAX_BODY = 64 * 1024
# What anyone can do without logging in, limited by network address.
_LIMITS = {
    "/register": address_limit.Limit("agent_register", 20, timedelta(hours=1)),
    "/authorize": address_limit.Limit("agent_authorize", 60, timedelta(hours=1)),
}


class AgentApp:
    def __init__(self, origin: str) -> None:
        origin = origin.rstrip("/")
        resource = origin + MCP_PATH
        registration = ClientRegistrationOptions(enabled=True)
        revocation = RevocationOptions(enabled=True)
        server = MCPServer(
            "Aero-Assistant",
            auth_server_provider=Provider(origin, resource),
            # Given as text: an address made into a URL object first would gain a final
            # slash, and clients compare the issuer letter by letter.
            auth=AuthSettings.model_validate(
                {
                    "issuer_url": origin,
                    "resource_server_url": resource,
                    "client_registration_options": registration,
                    "revocation_options": revocation,
                    "validate_token_resource": True,
                }
            ),
            log_level="WARNING",
        )
        tools.register(server)
        write_tools.register(server)
        planning_tools.register(server)
        shift_tools.register(server)
        lookup_tools.register(server)
        record_tools.register(server)
        request_tools.register(server)
        people_tools.register(server)
        action_tools.register(server)
        inner = server.streamable_http_app(
            streamable_http_path=MCP_PATH,
            # No conversation is kept on the server: any process can answer any request,
            # and a restart loses nothing.
            stateless_http=True,
            json_response=True,
            max_request_body_size=MAX_BODY,
            # Refuses requests made to another host name, or from another site's page.
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=[urlsplit(origin).netloc],
                allowed_origins=[origin],
            ),
        )
        self.sessions = server.session_manager

        # The library does not say that public clients are welcome; they are the only kind.
        metadata = build_metadata(AnyHttpUrl(origin), None, registration, revocation)
        metadata.token_endpoint_auth_methods_supported = ["none"]
        metadata.revocation_endpoint_auth_methods_supported = ["none"]
        described = metadata.model_dump(mode="json", exclude_none=True)
        described["issuer"] = origin  # compared letter by letter: no added slash

        async def authorization_server(request: Request) -> JSONResponse:
            return JSONResponse(described, headers={"Access-Control-Allow-Origin": "*"})

        async def protected_resource(request: Request) -> JSONResponse:
            # Some clients ask without the path of the server at the end.
            return JSONResponse(
                {"resource": resource, "authorization_servers": [origin]},
                headers={"Access-Control-Allow-Origin": "*"},
            )

        inner.router.routes.insert(0, Route(_METADATA_PATH, authorization_server))
        inner.router.routes.append(Route(_RESOURCE_PATH, protected_resource))
        self.app: ASGIApp = _Guard(inner)

    def routes(self) -> list[Route]:
        return [Route(path, endpoint=self.app) for path in PATHS]

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        async with self.sessions.run():
            yield


class _Guard:
    """Before the library sees a request: its size, and how often its address asks."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = _LIMITS.get(scope["path"])
        if limit is not None and scope["method"] != "OPTIONS":
            address = client_address(Request(scope))
            try:
                await anyio.to_thread.run_sync(_count, limit, address)
            except address_limit.AddressLimitError:
                await _refuse(429, "temporarily_unavailable", scope, receive, send)
                return

        # The whole body is read first, never more than the limit, then handed on.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return
            body += message.get("body", b"")
            if len(body) > MAX_BODY:
                await _refuse(413, "invalid_request", scope, receive, send)
                return
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


def _count(limit: address_limit.Limit, address: str) -> None:
    with Session(get_engine()) as session:
        address_limit.count(session, limit, address)


async def _refuse(status: int, error: str, scope: Scope, receive: Receive, send: Send) -> None:
    await JSONResponse({"error": error}, status_code=status)(scope, receive, send)
