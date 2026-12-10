"""Requests for general managers about sign-ups and users."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import AfterId, Limit
from app.api.people.certifications import MAX_CERTIFICATIONS, CertificationIn, grants
from app.models import DriverLicense, PermissionRole, UserAccount
from app.services import tools
from app.services.people import accounts, certifications
from app.services.people.passwords import WeakPasswordError
from app.services.rostering import assignments

router = APIRouter(tags=["managers"])


class PendingSignup(BaseModel):
    account_id: int
    username: str
    first_name: str
    last_name: str
    work_email: str


class ApprovalRequest(BaseModel):
    """What the manager fills in. The fields of `accounts.EmployeeDetails`."""

    permission_role: PermissionRole
    driver_license: DriverLicense
    shifts_per_week: int = Field(ge=0, le=100)
    is_operator: bool = False
    is_technician: bool = False
    certifications: list[CertificationIn] = Field(default=[], max_length=MAX_CERTIFICATIONS)
    is_shift_manager: bool = False
    is_technical_lead: bool = False


class ApprovalResponse(BaseModel):
    employee_id: int


class User(BaseModel):
    account_id: int
    employee_id: int
    username: str
    first_name: str
    last_name: str
    permission_role: PermissionRole
    blocked: bool
    deactivated: bool


class SignupPage(BaseModel):
    signups: list[PendingSignup]
    # Pass as `after_id` to get the next page. Empty on the last page.
    next_after_id: int | None


class UserPage(BaseModel):
    users: list[User]
    next_after_id: int | None


class PasswordResetRequest(BaseModel):
    temporary_password: SecretStr = Field(max_length=1024)


class UpcomingShift(BaseModel):
    shift_id: int
    start_at: datetime
    end_at: datetime


class DeactivationResponse(BaseModel):
    # These positions are now missing, and the manager has to fill them.
    removed_shifts: list[UpcomingShift]


class BlockResponse(BaseModel):
    # Blocking does not remove anyone from the roster, so the manager is warned.
    upcoming_shifts: list[UpcomingShift]


def _account(database: Session, account_id: int) -> UserAccount:
    account = database.get(UserAccount, account_id)
    if account is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return account


def _user_account(database: Session, account_id: int) -> UserAccount:
    """An approved account. A pending one is not a user yet."""
    account = _account(database, account_id)
    if account.employee_id is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return account


def _already_approved() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "already_approved")


@router.get("/signups")
def list_signups(
    login: ManagerLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> SignupPage:
    """Waiting for a decision, oldest first."""
    # One more than asked for shows whether another page exists.
    found = accounts.pending_accounts(database, login.employee, limit=limit + 1, after_id=after_id)
    page = found[:limit]
    signups = [
        PendingSignup.model_validate(
            {
                "account_id": account.id,
                "username": account.username,
                "first_name": account.requested_first_name,
                "last_name": account.requested_last_name,
                "work_email": account.requested_email,
            }
        )
        for account in page
    ]
    return SignupPage(signups=signups, next_after_id=page[-1].id if len(found) > limit else None)


@router.post("/signups/{account_id}/approve")
def approve_signup(
    account_id: int, body: ApprovalRequest, login: ManagerLogin, database: DatabaseSession
) -> ApprovalResponse:
    account = _account(database, account_id)
    details = accounts.EmployeeDetails(
        **body.model_dump(exclude={"certifications"}),
        certifications=grants(body.certifications),
    )
    try:
        employee = accounts.approve(database, login.employee, account, details)
        employee_id = employee.id
        database.commit()
    except accounts.AlreadyApprovedError:
        raise _already_approved() from None
    except certifications.InvalidCertificationError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_employee_details") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except IntegrityError as error:
        if "uq_employee_work_email_lower" in str(error.orig):
            raise ApiError(status.HTTP_409_CONFLICT, "email_taken") from None
        # For example, a certification without the matching job role.
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_employee_details") from None
    return ApprovalResponse(employee_id=employee_id)


@router.post("/signups/{account_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_signup(account_id: int, login: ManagerLogin, database: DatabaseSession) -> None:
    try:
        accounts.reject(database, login.employee, _account(database, account_id))
    except accounts.AlreadyApprovedError:
        raise _already_approved() from None
    database.commit()


@router.get("/users")
def list_users(
    login: ManagerLogin, database: DatabaseSession, limit: Limit = 50, after_id: AfterId = None
) -> UserPage:
    """Everyone approved, by name."""
    try:
        found = accounts.approved_users(
            database, login.employee, limit=limit + 1, after_id=after_id
        )
    except accounts.UnknownAccountError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_cursor") from None
    page = found[:limit]
    users = [
        User(
            account_id=account.id,
            employee_id=employee.id,
            username=account.username,
            first_name=employee.first_name,
            last_name=employee.last_name,
            permission_role=employee.permission_role,
            blocked=account.blocked_at is not None,
            deactivated=employee.deactivated_at is not None,
        )
        for account, employee in page
    ]
    return UserPage(users=users, next_after_id=page[-1][0].id if len(found) > limit else None)


@router.post("/users/{account_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    account_id: int,
    body: PasswordResetRequest,
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Set a temporary password, which logs the user out everywhere."""
    account = _user_account(database, account_id)
    try:
        accounts.reset_password(
            database, login.employee, account, body.temporary_password.get_secret_value()
        )
    except WeakPasswordError as error:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "weak_password",
            {"problems": error.problems},
        ) from None
    database.commit()


@router.post("/users/{account_id}/block")
def block_user(account_id: int, login: ManagerLogin, database: DatabaseSession) -> BlockResponse:
    account = _user_account(database, account_id)
    try:
        accounts.block(database, login.employee, account)
    except accounts.CannotBlockSelfError:
        raise ApiError(status.HTTP_400_BAD_REQUEST, "cannot_block_self") from None
    except accounts.ManagerBlockedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_blocked") from None
    except accounts.ManagerDeactivatedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_deactivated") from None
    assert account.employee_id is not None  # `_user_account` checked it
    shifts = [
        UpcomingShift(shift_id=a.shift_demand_id, start_at=a.start_at, end_at=a.end_at)
        for a in assignments.upcoming_assignments(database, account.employee_id)
    ]
    database.commit()
    return BlockResponse(upcoming_shifts=shifts)


@router.post("/users/{account_id}/unblock", status_code=status.HTTP_204_NO_CONTENT)
def unblock_user(account_id: int, login: ManagerLogin, database: DatabaseSession) -> None:
    accounts.unblock(database, login.employee, _user_account(database, account_id))
    database.commit()


@router.post("/users/{account_id}/deactivate")
def deactivate_user(
    account_id: int, login: ManagerLogin, database: DatabaseSession
) -> DeactivationResponse:
    """For a person who left: logs them out and empties their future shifts."""
    account = _user_account(database, account_id)
    try:
        removed = accounts.deactivate(database, login.employee, account)
    except accounts.CannotDeactivateSelfError:
        raise ApiError(status.HTTP_400_BAD_REQUEST, "cannot_deactivate_self") from None
    except accounts.LastManagerError:
        raise ApiError(status.HTTP_409_CONFLICT, "last_manager") from None
    except accounts.ManagerBlockedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_blocked") from None
    except accounts.ManagerDeactivatedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_deactivated") from None
    # Built before committing, which forgets the removed rows' values.
    shifts = [
        UpcomingShift(shift_id=a.shift_demand_id, start_at=a.start_at, end_at=a.end_at)
        for a in removed
    ]
    database.commit()
    return DeactivationResponse(removed_shifts=shifts)


@router.post("/users/{account_id}/reactivate", status_code=status.HTTP_204_NO_CONTENT)
def reactivate_user(account_id: int, login: ManagerLogin, database: DatabaseSession) -> None:
    account = _user_account(database, account_id)
    try:
        accounts.reactivate(database, login.employee, account)
    except accounts.ManagerBlockedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_blocked") from None
    except accounts.ManagerDeactivatedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_deactivated") from None
    database.commit()
