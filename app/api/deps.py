"""Who is making a request. Every endpoint that needs a user depends on this file."""

from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Cookie, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.config import get_settings
from app.db import get_session
from app.models import Employee, UserAccount, UserSession
from app.services.people.passwords import is_too_old
from app.services.people.permissions import NotAManagerError, require_manager
from app.services.people.sessions import find_session, record_use

COOKIE_NAME = "aero_session"
# Browsers keep a cookie for at most 400 days. Each request renews it.
COOKIE_MAX_AGE = 400 * 24 * 60 * 60

DatabaseSession = Annotated[Session, Depends(get_session)]


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,  # page scripts cannot read it
        secure=get_settings().cookie_secure,  # sent over HTTPS only
        samesite="lax",  # other sites cannot send it with their POST requests
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE_NAME, httponly=True, secure=get_settings().cookie_secure, samesite="lax"
    )


@dataclass(frozen=True)
class Login:
    user_session: UserSession
    account: UserAccount
    employee: Employee
    # Kept out of printed objects, so that it cannot end up in a log.
    token: str = field(repr=False)


def authenticated(
    database: DatabaseSession,
    token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None,
) -> Login:
    """Whoever the cookie belongs to. Only logging out uses this directly."""
    user_session = None if token is None else find_session(database, token)
    if token is None or user_session is None:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "not_logged_in")
    account = database.get_one(UserAccount, user_session.account_id)
    # Blocking and deactivating cancel sessions; these checks also cover a session
    # created at that same moment.
    if account.employee_id is None or account.blocked_at is not None:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "not_logged_in")
    employee = database.get_one(Employee, account.employee_id)
    if employee.deactivated_at is not None:
        raise ApiError(status.HTTP_401_UNAUTHORIZED, "not_logged_in")
    return Login(user_session=user_session, account=account, employee=employee, token=token)


Authenticated = Annotated[Login, Depends(authenticated)]


def current_login(login: Authenticated, database: DatabaseSession, response: Response) -> Login:
    """A logged-in user, possibly still holding a temporary password. Renews the cookie.

    Use this only for changing the password. Everything else uses `ready_login`.
    """
    if record_use(database, login.user_session):
        database.commit()  # kept even if the request itself changes nothing
    set_session_cookie(response, login.token)
    return login


CurrentLogin = Annotated[Login, Depends(current_login)]


def password_change_due(account: UserAccount) -> bool:
    """A temporary password, or one older than the allowed age."""
    return account.must_change_password or is_too_old(
        account.password_changed_at, get_settings().password_max_age_days
    )


def ready_login(login: CurrentLogin) -> Login:
    """A logged-in user who may use the app."""
    if password_change_due(login.account):
        raise ApiError(status.HTTP_403_FORBIDDEN, "password_change_required")
    return login


ReadyLogin = Annotated[Login, Depends(ready_login)]


def manager_login(login: ReadyLogin) -> Login:
    """A logged-in general manager. Every manager-only request depends on this."""
    try:
        require_manager(login.employee)
    except NotAManagerError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "not_a_manager") from None
    return login


ManagerLogin = Annotated[Login, Depends(manager_login)]
