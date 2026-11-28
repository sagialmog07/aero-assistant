"""Log in, log out, "who am I" and changing the password.

Error details are short codes; the screens show the Hebrew text.
"""

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field, SecretStr

from app.api.deps import (
    Authenticated,
    CurrentLogin,
    DatabaseSession,
    Login,
    ReadyLogin,
    clear_session_cookie,
    set_session_cookie,
)
from app.models import PermissionRole
from app.services import accounts, auth, sessions
from app.services.passwords import WeakPasswordError

router = APIRouter(prefix="/auth", tags=["auth"])

# An upper limit, so that nobody can make the server hash megabytes of text.
_MAX_INPUT = 1024


class LoginRequest(BaseModel):
    username: str = Field(max_length=_MAX_INPUT)
    # SecretStr keeps the value out of logs and printed objects.
    password: SecretStr = Field(max_length=_MAX_INPUT)


class ChangePasswordRequest(BaseModel):
    current_password: SecretStr = Field(max_length=_MAX_INPUT)
    new_password: SecretStr = Field(max_length=_MAX_INPUT)


class LoginResponse(BaseModel):
    must_change_password: bool


class CurrentUser(BaseModel):
    """What the app needs to know about the logged-in user. Never the password hash."""

    username: str
    employee_id: int
    first_name: str
    last_name: str
    permission_role: PermissionRole


def _current_user(login: Login) -> CurrentUser:
    return CurrentUser(
        username=login.account.username,
        employee_id=login.employee.id,
        first_name=login.employee.first_name,
        last_name=login.employee.last_name,
        permission_role=login.employee.permission_role,
    )


@router.post("/login")
def log_in(body: LoginRequest, database: DatabaseSession, response: Response) -> LoginResponse:
    try:
        account, token = auth.login(database, body.username, body.password.get_secret_value())
    except auth.InvalidCredentialsError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials") from None
    except auth.PendingAccountError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "pending_approval") from None
    must_change = account.must_change_password
    database.commit()
    set_session_cookie(response, token)
    return LoginResponse(must_change_password=must_change)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def log_out(login: Authenticated, database: DatabaseSession, response: Response) -> None:
    """Cancels this device's session only."""
    sessions.revoke(database, login.user_session)
    database.commit()
    clear_session_cookie(response)


@router.get("/me")
def who_am_i(login: ReadyLogin) -> CurrentUser:
    return _current_user(login)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest, login: CurrentLogin, database: DatabaseSession
) -> None:
    """Logs out the user's other devices and keeps this one."""
    try:
        accounts.change_password(
            database,
            login.account,
            body.current_password.get_secret_value(),
            body.new_password.get_secret_value(),
            keep_session_id=login.user_session.id,
        )
    except accounts.WrongPasswordError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "wrong_password") from None
    except WeakPasswordError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"code": "weak_password", "problems": error.problems},
        ) from None
    database.commit()
