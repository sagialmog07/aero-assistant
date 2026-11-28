"""Sign-up, log in and out, "who am I", passwords and the two sign-in limits.

Error details are short codes; the screens show the Hebrew text.
"""

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    Authenticated,
    CurrentLogin,
    DatabaseSession,
    Login,
    ManagerLogin,
    ReadyLogin,
    clear_session_cookie,
    set_session_cookie,
)
from app.models import PermissionRole
from app.services import accounts, auth, login_limit, sessions, signup_limit
from app.services.passwords import WeakPasswordError

router = APIRouter(prefix="/auth", tags=["auth"])

# An upper limit, so that nobody can make the server hash megabytes of text.
_MAX_INPUT = 1024


class SignupRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    first_name: str = Field(min_length=1, max_length=_MAX_INPUT)
    last_name: str = Field(min_length=1, max_length=_MAX_INPUT)
    work_email: str = Field(min_length=1, max_length=_MAX_INPUT)
    username: str = Field(min_length=1, max_length=_MAX_INPUT)
    # SecretStr is not stripped: spaces are part of a password.
    password: SecretStr = Field(max_length=_MAX_INPUT)


class SignupResponse(BaseModel):
    status: str = "pending"


class UnlockRequest(BaseModel):
    username: str = Field(min_length=1, max_length=_MAX_INPUT)


class SignupPlacesResponse(BaseModel):
    used: int
    limit: int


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


def _weak_password(error: WeakPasswordError) -> HTTPException:
    return HTTPException(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        {"code": "weak_password", "problems": error.problems},
    )


def _locked() -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_attempts")


def _current_user(login: Login) -> CurrentUser:
    return CurrentUser(
        username=login.account.username,
        employee_id=login.employee.id,
        first_name=login.employee.first_name,
        last_name=login.employee.last_name,
        permission_role=login.employee.permission_role,
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def sign_up(body: SignupRequest, database: DatabaseSession) -> SignupResponse:
    """Open to anyone. The account waits for a manager's approval."""
    try:
        accounts.sign_up(
            database,
            first_name=body.first_name,
            last_name=body.last_name,
            work_email=body.work_email,
            username=body.username,
            password=body.password.get_secret_value(),
        )
        database.commit()
    except accounts.UsernameTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "username_taken") from None
    except accounts.EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "email_taken") from None
    except IntegrityError:
        # Someone took the username or email a moment ago.
        raise HTTPException(status.HTTP_409_CONFLICT, "already_taken") from None
    except WeakPasswordError as error:
        raise _weak_password(error) from None
    except signup_limit.SignupLimitError:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "signup_limit_reached") from None
    return SignupResponse()


@router.post("/signup-places")
def open_signup_places(login: ManagerLogin, database: DatabaseSession) -> SignupPlacesResponse:
    """Open 10 more sign-up places for today."""
    places = signup_limit.open_more_places(database, login.employee)
    database.commit()
    return SignupPlacesResponse(used=places.used, limit=places.limit)


@router.post("/unlock", status_code=status.HTTP_204_NO_CONTENT)
def unlock(body: UnlockRequest, login: ManagerLogin, database: DatabaseSession) -> None:
    """Let a locked user try again now. Does not change their password."""
    login_limit.unlock(database, login.employee, body.username)


@router.post("/login")
def log_in(body: LoginRequest, database: DatabaseSession, response: Response) -> LoginResponse:
    try:
        account, token = auth.login(database, body.username, body.password.get_secret_value())
    except auth.InvalidCredentialsError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials") from None
    except login_limit.LoginLockedError:
        raise _locked() from None
    except auth.PendingAccountError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "pending_approval") from None
    except auth.BlockedAccountError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "account_blocked") from None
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
    except login_limit.LoginLockedError:
        raise _locked() from None
    except WeakPasswordError as error:
        raise _weak_password(error) from None
    database.commit()
