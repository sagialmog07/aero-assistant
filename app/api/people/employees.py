"""Requests about employees' details: managers edit anyone's, everyone reads their own."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.api.people.certifications import (
    MAX_CERTIFICATIONS,
    CertificationIn,
    CertificationOut,
    grants,
)
from app.models import DriverLicense, Employee, PermissionRole, UserAccount
from app.services import tools
from app.services.people import accounts, certifications, employees

router = APIRouter(tags=["profile"])
managers_router = APIRouter(tags=["managers"])

_MAX_TEXT = 1024  # the same limit as signing up


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    first_name: str
    last_name: str
    work_email: str
    permission_role: PermissionRole
    driver_license: DriverLicense
    shifts_per_week: int
    is_operator: bool
    is_technician: bool
    certifications: list[CertificationOut]
    is_shift_manager: bool
    is_technical_lead: bool


class UserProfile(ProfileOut):
    # Sent back with a change, which is refused if the number is no longer current.
    version: int


class ProfileUpdate(BaseModel):
    """The whole profile. No field has a default, so leaving one out cannot erase it."""

    model_config = ConfigDict(str_strip_whitespace=True)

    first_name: str = Field(min_length=1, max_length=_MAX_TEXT)
    last_name: str = Field(min_length=1, max_length=_MAX_TEXT)
    work_email: str = Field(min_length=1, max_length=_MAX_TEXT)
    permission_role: PermissionRole
    driver_license: DriverLicense
    shifts_per_week: int = Field(ge=0, le=100)
    is_operator: bool
    is_technician: bool
    certifications: list[CertificationIn] = Field(max_length=MAX_CERTIFICATIONS)
    is_shift_manager: bool
    is_technical_lead: bool
    version: int


class AssignedShift(BaseModel):
    shift_id: int
    start_at: datetime
    end_at: datetime


def still_assigned(error: employees.StillAssignedError) -> ApiError:
    """The change would leave the person unfit for coming shifts they are on."""
    shifts = [
        AssignedShift(shift_id=s.id, start_at=s.report_at, end_at=s.end_at) for s in error.shifts
    ]
    return ApiError(
        status.HTTP_409_CONFLICT,
        "assigned_to_shifts",
        {"shifts": [shift.model_dump(mode="json") for shift in shifts]},
    )


def _user(database: DatabaseSession, account_id: int) -> tuple[UserAccount, Employee]:
    """An approved account and its employee. A pending one is not a user yet."""
    account = database.get(UserAccount, account_id)
    if account is None or account.employee_id is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return account, database.get_one(Employee, account.employee_id)


@router.get("/me/profile")
def my_profile(login: ReadyLogin) -> ProfileOut:
    return ProfileOut.model_validate(login.employee)


@managers_router.get("/users/{account_id}")
def read_user(account_id: int, login: ManagerLogin, database: DatabaseSession) -> UserProfile:
    _, employee = _user(database, account_id)
    return UserProfile.model_validate(employee)


@managers_router.put("/users/{account_id}")
def edit_user(
    account_id: int, body: ProfileUpdate, login: ManagerLogin, database: DatabaseSession
) -> UserProfile:
    account, _ = _user(database, account_id)
    profile = employees.Profile(
        **body.model_dump(exclude={"version", "certifications"}),
        certifications=grants(body.certifications),
    )
    try:
        employee = employees.update(
            database, login.employee, account, profile, version=body.version
        )
        # Built before committing, which forgets the loaded values.
        result = UserProfile.model_validate(employee)
        database.commit()
    except employees.StillAssignedError as error:
        raise still_assigned(error) from None
    except certifications.InvalidCertificationError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_employee_details") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except accounts.LastManagerError:
        raise ApiError(status.HTTP_409_CONFLICT, "last_manager") from None
    except accounts.EmailTakenError:
        raise ApiError(status.HTTP_409_CONFLICT, "email_taken") from None
    except accounts.ManagerBlockedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_blocked") from None
    except accounts.ManagerDeactivatedError:
        raise ApiError(status.HTTP_403_FORBIDDEN, "account_deactivated") from None
    except IntegrityError as error:
        if "uq_employee_work_email_lower" in str(error.orig):
            raise ApiError(status.HTTP_409_CONFLICT, "email_taken") from None
        # For example, a certification without the matching job role.
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_employee_details") from None
    return result
