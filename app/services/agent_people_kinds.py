"""Sign-ups, access and permissions through a manager's agent. All wait for approval (D22).

Every kind says in Hebrew, from the data as it is now, what would happen. Arguments are
ids, choices and numbers only: a name or an email is edited on screen.
"""

from dataclasses import fields
from typing import Annotated, Any, Self

from pydantic import Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.models import DriverLicense, Employee, JobRole, PermissionRole, Tool, UserAccount
from app.services import tools as tool_rules
from app.services.agent_kind import Arguments, Description, ImpossibleError, Kind, NoSuchThingError
from app.services.agent_planning_kinds import Id, _described, _get, _name
from app.services.people import accounts, certifications, employees
from app.services.people.certifications import Grant
from app.services.people.permissions import require_manager
from app.services.rostering import assignments

MAX_CERTIFICATIONS = 100

_PERMISSIONS = {PermissionRole.MANAGER: "מנהל כללי", PermissionRole.EMPLOYEE: "עובד"}
_LICENSES = {DriverLicense.NONE: "אין", DriverLicense.REGULAR: "רגיל", DriverLicense.C1: "C1"}
_ROLES = {JobRole.OPERATOR: "מפעיל", JobRole.TECHNICIAN: "טכנאי"}
_FLAGS = {
    "is_operator": "מפעיל",
    "is_technician": "טכנאי",
    "is_shift_manager": "מנהל משמרת",
    "is_technical_lead": "מוביל טכני",
}
_LABELS = {
    "permission_role": "תפקיד מערכת",
    "driver_license": "רישיון נהיגה",
    "shifts_per_week": "משמרות בשבוע",
    "certifications": "הסמכות",
    **_FLAGS,
}


class Certification(Arguments):
    tool_id: Id
    job_role: JobRole


Certifications = Annotated[list[Certification], Field(max_length=MAX_CERTIFICATIONS)]
ShiftsPerWeek = Annotated[int, Field(ge=0, le=100)]


class SignupDetails(Arguments):
    """What a manager fills in when approving a request."""

    permission_role: PermissionRole
    driver_license: DriverLicense
    shifts_per_week: ShiftsPerWeek
    is_operator: bool = False
    is_technician: bool = False
    is_shift_manager: bool = False
    is_technical_lead: bool = False
    certifications: Certifications = []


class UserChanges(Arguments):
    """Only what is given changes. `certifications`, if given, replaces them all."""

    permission_role: PermissionRole | None = None
    driver_license: DriverLicense | None = None
    shifts_per_week: ShiftsPerWeek | None = None
    is_operator: bool | None = None
    is_technician: bool | None = None
    is_shift_manager: bool | None = None
    is_technical_lead: bool | None = None
    certifications: Certifications | None = None

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if all(getattr(self, name) is None for name in type(self).model_fields):
            raise ValueError("nothing to change")
        return self


class AccountArguments(Arguments):
    account_id: Id


class ApproveArguments(AccountArguments):
    details: SignupDetails


class EditArguments(AccountArguments):
    changes: UserChanges


def _grants(sent: list[Certification]) -> frozenset[Grant]:
    return frozenset(Grant(entry.tool_id, entry.job_role) for entry in sent)


def _shown(session: Session, name: str, value: Any) -> str:
    if name == "permission_role":
        return _PERMISSIONS[value]
    if name == "driver_license":
        return _LICENSES[value]
    if name == "certifications":
        found = sorted(
            f"{_get(session, Tool, grant.tool_id).name} {_ROLES[grant.job_role]}" for grant in value
        )
        return ", ".join(found) or "אין"
    if isinstance(value, bool):
        return "כן" if value else "לא"
    return str(value)


def _pending(session: Session, account_id: int) -> UserAccount:
    account = _get(session, UserAccount, account_id)
    if account.employee_id is not None:
        raise ImpossibleError
    return account


def _user(session: Session, account_id: int) -> tuple[UserAccount, Employee]:
    account = session.get(UserAccount, account_id)
    if account is None or account.employee_id is None:
        raise NoSuchThingError
    return account, session.get_one(Employee, account.employee_id)


_REFUSED: tuple[type[Exception], ...] = (
    accounts.AlreadyApprovedError,
    accounts.CannotBlockSelfError,
    accounts.CannotDeactivateSelfError,
    accounts.LastManagerError,
    accounts.ManagerBlockedError,
    accounts.ManagerDeactivatedError,
    certifications.InvalidCertificationError,
    employees.StillAssignedError,
    tool_rules.RetiredToolError,
    StaleDataError,
    # An email that was taken meanwhile, or a flag without its job role.
    IntegrityError,
)


class _SignupKind[A: AccountArguments](Kind[A]):
    def hold(self, session: Session, arguments: A) -> None:
        session.get(UserAccount, arguments.account_id, with_for_update=True)


class ApproveSignup(_SignupKind[ApproveArguments]):
    name = "approve_signup"
    arguments = ApproveArguments

    def describe(
        self, session: Session, person: Employee, arguments: ApproveArguments
    ) -> Description:
        require_manager(person)
        account = _pending(session, arguments.account_id)
        details = arguments.details
        lines = [
            f"{account.requested_first_name} {account.requested_last_name} "
            f"({account.username}, {account.requested_email}) יתווסף כעובד."
        ]
        for name in ("permission_role", "driver_license", "shifts_per_week", *_FLAGS):
            lines.append(f"{_LABELS[name]}: {_shown(session, name, getattr(details, name))}.")
        grants = _grants(details.certifications)
        lines.append(f"הסמכות: {_shown(session, 'certifications', grants)}.")
        return _described("אישור בקשת הרשמה", lines, f"{account.id}", account.username)

    def run(self, session: Session, person: Employee, arguments: ApproveArguments) -> None:
        details = arguments.details
        chosen = accounts.EmployeeDetails(
            **details.model_dump(exclude={"certifications"}),
            certifications=_grants(details.certifications),
        )
        account = _pending(session, arguments.account_id)
        try:
            accounts.approve(session, person, account, chosen)
        except _REFUSED:
            raise ImpossibleError from None


class RejectSignup(_SignupKind[AccountArguments]):
    name = "reject_signup"
    arguments = AccountArguments

    def describe(
        self, session: Session, person: Employee, arguments: AccountArguments
    ) -> Description:
        require_manager(person)
        account = _pending(session, arguments.account_id)
        lines = [
            f"בקשת ההרשמה של {account.requested_first_name} {account.requested_last_name} "
            f"({account.username}) תידחה ותימחק."
        ]
        return _described("דחיית בקשת הרשמה", lines, f"{account.id}")

    def run(self, session: Session, person: Employee, arguments: AccountArguments) -> None:
        accounts.reject(session, person, _pending(session, arguments.account_id))


class _AccessKind[A: AccountArguments](Kind[A]):
    """A change to what a person may do. It locks as the screens do, before anything."""

    def hold_first(self, session: Session, person: Employee, arguments: A) -> None:
        _, employee = _user(session, arguments.account_id)
        try:
            accounts.lock_and_check_actor(session, person, employee.id)
        except _REFUSED:
            raise ImpossibleError from None

    def hold(self, session: Session, arguments: A) -> None:
        _, employee = _user(session, arguments.account_id)
        session.refresh(employee, with_for_update={"key_share": True})


class Block(_AccessKind[AccountArguments]):
    name = "block_user"
    arguments = AccountArguments

    def describe(
        self, session: Session, person: Employee, arguments: AccountArguments
    ) -> Description:
        require_manager(person)
        account, employee = _user(session, arguments.account_id)
        if account.blocked_at is not None or employee.id == person.id:
            raise ImpossibleError
        coming = len(assignments.upcoming_assignments(session, employee.id))
        lines = [
            f"{_name(employee)} ייחסם מהכניסה לאפליקציה וינותק מכל מקום.",
            f"שיבוצים עתידיים שנשארים בסידור: {coming}.",
        ]
        return _described("חסימת משתמש", lines, f"{account.id}")

    def run(self, session: Session, person: Employee, arguments: AccountArguments) -> None:
        account, _ = _user(session, arguments.account_id)
        try:
            accounts.block(session, person, account)
        except _REFUSED:
            raise ImpossibleError from None


class Unblock(_AccessKind[AccountArguments]):
    name = "unblock_user"
    arguments = AccountArguments

    def describe(
        self, session: Session, person: Employee, arguments: AccountArguments
    ) -> Description:
        require_manager(person)
        account, employee = _user(session, arguments.account_id)
        if account.blocked_at is None:
            raise ImpossibleError
        lines = [f"החסימה של {_name(employee)} תבוטל, והכניסה תתאפשר שוב."]
        return _described("ביטול חסימה", lines, f"{account.id}")

    def run(self, session: Session, person: Employee, arguments: AccountArguments) -> None:
        account, _ = _user(session, arguments.account_id)
        accounts.unblock(session, person, account)


class Deactivate(_AccessKind[AccountArguments]):
    name = "deactivate_user"
    arguments = AccountArguments

    def describe(
        self, session: Session, person: Employee, arguments: AccountArguments
    ) -> Description:
        require_manager(person)
        account, employee = _user(session, arguments.account_id)
        if employee.deactivated_at is not None or employee.id == person.id:
            raise ImpossibleError
        coming = len(assignments.upcoming_assignments(session, employee.id))
        lines = [
            f"{_name(employee)} יושבת: לא יוכל להיכנס ולא ישובץ.",
            f"שיבוצים עתידיים שיוסרו: {coming}.",
        ]
        return _described("השבתת משתמש", lines, f"{account.id}")

    def run(self, session: Session, person: Employee, arguments: AccountArguments) -> None:
        account, _ = _user(session, arguments.account_id)
        try:
            accounts.deactivate(session, person, account)
        except _REFUSED:
            raise ImpossibleError from None


class Reactivate(_AccessKind[AccountArguments]):
    name = "reactivate_user"
    arguments = AccountArguments

    def describe(
        self, session: Session, person: Employee, arguments: AccountArguments
    ) -> Description:
        require_manager(person)
        account, employee = _user(session, arguments.account_id)
        if employee.deactivated_at is None:
            raise ImpossibleError
        lines = [f"{_name(employee)} יחזור לפעילות. שיבוצים שהוסרו לא ישוחזרו."]
        return _described("החזרה לפעילות", lines, f"{account.id}")

    def run(self, session: Session, person: Employee, arguments: AccountArguments) -> None:
        account, _ = _user(session, arguments.account_id)
        try:
            accounts.reactivate(session, person, account)
        except _REFUSED:
            raise ImpossibleError from None


class EditUser(_AccessKind[EditArguments]):
    name = "edit_user"
    arguments = EditArguments

    def describe(self, session: Session, person: Employee, arguments: EditArguments) -> Description:
        require_manager(person)
        account, employee = _user(session, arguments.account_id)
        lines = [f"עדכון הפרטים של {_name(employee)}:"]
        for name in arguments.changes.model_dump(exclude_none=True):
            new = getattr(arguments.changes, name)
            if name == "certifications":
                old, new = certifications.grants_of(employee), _grants(new)
            else:
                old = getattr(employee, name)
            if old != new:
                before, after = _shown(session, name, old), _shown(session, name, new)
                lines.append(f"{_LABELS[name]}: מ-{before} ל-{after}.")
        if len(lines) == 1:
            raise ImpossibleError
        return _described("עדכון משתמש", lines, f"{account.id}", employee.version)

    def run(self, session: Session, person: Employee, arguments: EditArguments) -> None:
        account, employee = _user(session, arguments.account_id)
        current: dict[str, Any] = {
            field.name: getattr(employee, field.name)
            for field in fields(employees.Profile)
            if field.name != "certifications"
        }
        changes = arguments.changes.model_dump(exclude_none=True, exclude={"certifications"})
        sent = arguments.changes.certifications
        grants = certifications.grants_of(employee) if sent is None else _grants(sent)
        profile = employees.Profile(**current | changes, certifications=frozenset(grants))
        try:
            employees.update(session, person, account, profile, version=employee.version)
        except _REFUSED:
            raise ImpossibleError from None


PEOPLE_KINDS: tuple[Kind[Any], ...] = (
    ApproveSignup(),
    RejectSignup(),
    Block(),
    Unblock(),
    Deactivate(),
    Reactivate(),
    EditUser(),
)
