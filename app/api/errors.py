"""One error format for every response (D9).

Every error body is `{"code": "..."}`, sometimes with `"details"`. The code is stable and short;
the frontend turns it into Hebrew text. Nothing internal (stack traces, SQL, the values that
were sent) ever reaches the client.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.people.permissions import NotAManagerError
from app.services.rostering.sites import RetiredSiteError
from app.services.vehicles import RetiredVehicleError

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Raise this from a request to answer with an error code."""

    def __init__(self, status_code: int, code: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.details = details


def error_body(code: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"code": code} if details is None else {"code": code, "details": details}


def error_response(
    status_code: int, code: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    return JSONResponse(error_body(code, details), status_code)


# Errors the framework raises itself, such as an unknown address.
_FRAMEWORK_CODES = {
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_413_CONTENT_TOO_LARGE: "request_too_large",
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "json_required",
}


def _api_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ApiError)
    return error_response(error.status_code, error.code, error.details)


def _framework_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, StarletteHTTPException)
    code = _FRAMEWORK_CODES.get(error.status_code, "http_error")
    return JSONResponse(error_body(code), error.status_code, headers=error.headers)


def _invalid_input(request: Request, error: Exception) -> JSONResponse:
    """Which field is wrong and why. The value itself is left out: it may be a password."""
    assert isinstance(error, RequestValidationError)
    fields = [
        {"field": ".".join(str(part) for part in problem["loc"]), "problem": problem["type"]}
        for problem in error.errors()
    ]
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_input", {"fields": fields}
    )


def _unstorable_value(request: Request, error: Exception) -> JSONResponse:
    """The database cannot hold a value that was sent: a number too big, or a zero byte.

    Handled here once, so that every id, version and text field is covered, new ones too.
    Only the kind of error is logged: its message contains the values that were sent.
    """
    assert isinstance(error, DataError)
    logger.warning(
        "unstorable value on %s %s: %s",
        request.method,
        request.url.path,
        type(error.orig).__name__,
    )
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_input")


def _stale_write(request: Request, error: Exception) -> JSONResponse:
    """Someone else saved the record first (optimistic locking)."""
    return error_response(status.HTTP_409_CONFLICT, "stale_data")


def _not_a_manager(request: Request, error: Exception) -> JSONResponse:
    """The permission was taken away while the request was running."""
    return error_response(status.HTTP_403_FORBIDDEN, "not_a_manager")


def _retired_vehicle(request: Request, error: Exception) -> JSONResponse:
    return error_response(status.HTTP_409_CONFLICT, "vehicle_retired")


def _retired_site(request: Request, error: Exception) -> JSONResponse:
    return error_response(status.HTTP_409_CONFLICT, "site_retired")


def _server_error(request: Request, error: Exception) -> JSONResponse:
    # The details go to the server log only, never to the client.
    logger.error("unhandled error on %s %s", request.method, request.url.path, exc_info=error)
    return error_response(status.HTTP_500_INTERNAL_SERVER_ERROR, "server_error")


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(StarletteHTTPException, _framework_error)
    app.add_exception_handler(RequestValidationError, _invalid_input)
    app.add_exception_handler(StaleDataError, _stale_write)
    app.add_exception_handler(DataError, _unstorable_value)
    app.add_exception_handler(NotAManagerError, _not_a_manager)
    app.add_exception_handler(RetiredVehicleError, _retired_vehicle)
    app.add_exception_handler(RetiredSiteError, _retired_site)
    app.add_exception_handler(Exception, _server_error)
