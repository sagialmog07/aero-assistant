"""Checks that run on requests before any endpoint sees them (D9).

1. **Forged requests (CSRF).** A bad website can make the user's browser send a request to
   this app, and the browser attaches the login cookie. Browsers label each request with the
   site that sent it (`Origin`, and the newer `Sec-Fetch-Site`). A request that changes data is
   refused unless that label is this app. `SameSite=Lax` on the cookie is not enough alone,
   because it treats sibling subdomains (evil.example.com, app.example.com) as the same site.
   A request with neither label does not come from a browser, so it carries no hijacked cookie.
2. **JSON only.** An HTML form can be sent from any website without the browser asking first,
   but it cannot send JSON. Refusing every other body format closes that path, also for
   requests that take no body.

3. **Size limit**, on every request. A body that declares a size over the limit is refused
   before it is read. A body sent in chunks declares no size, so its bytes are counted as
   they arrive.

This is plain ASGI middleware, not a FastAPI dependency, so that no endpoint can forget it.
"""

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_response
from app.config import get_settings

# About 600 times a normal request. Raise it here if a real request ever needs more.
MAX_BODY_BYTES = 64 * 1024

# Methods that change data. GET and HEAD must never change anything.
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# "none" means the user typed the address or used a bookmark.
_TRUSTED_FETCH_SITES = {"same-origin", "none"}


def _from_another_site(headers: Headers, app_origin: str) -> bool:
    origin = headers.get("origin")
    if origin is not None:
        # Also refuses "null", which sandboxed frames and some redirects send.
        return origin.rstrip("/").lower() != app_origin
    fetch_site = headers.get("sec-fetch-site")
    if fetch_site is not None:
        return fetch_site.lower() not in _TRUSTED_FETCH_SITES
    return False


def _has_body(headers: Headers) -> bool:
    return headers.get("content-length", "0") != "0" or "transfer-encoding" in headers


def _is_json(headers: Headers) -> bool:
    media_type = headers.get("content-type", "").split(";")[0].strip().lower()
    return media_type == "application/json"


def refusal(method: str, headers: Headers) -> tuple[int, str] | None:
    """Why this request is refused, or None if it may go on."""
    declared_size = headers.get("content-length", "0")
    if declared_size.isdigit() and int(declared_size) > MAX_BODY_BYTES:
        return 413, "request_too_large"
    if method not in _UNSAFE_METHODS:
        return None
    app_origin = get_settings().app_origin.rstrip("/").lower()
    if _from_another_site(headers, app_origin):
        return 403, "cross_site_request"
    if _has_body(headers) and not _is_json(headers):
        return 415, "json_required"
    return None


class RequestProtection:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            refused = refusal(scope["method"], Headers(scope=scope))
            if refused is not None:
                await error_response(*refused)(scope, receive, send)
                return
            receive = _counting(receive)
        await self.app(scope, receive, send)


def _counting(receive: Receive) -> Receive:
    """Refuse a body once more than the limit has arrived.

    The error is an HTTP error on purpose: FastAPI passes those on while it reads a body (other
    errors become a 400), and the handlers in `app/api/errors.py` answer in the usual format.
    """
    received = 0

    async def counting_receive() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(413)
        return message

    return counting_receive
