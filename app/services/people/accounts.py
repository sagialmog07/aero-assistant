"""Sign-up, approval by a general manager, passwords and blocking.

Functions flush but do not commit, except where noted.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, exists, func, select, tuple_
from sqlalchemy.orm import Session

from app import local_time
from app.models import Assignment, DriverLicense, Employee, PermissionRole, UserAccount
from app.services import audit
from app.services.limits.login_limit import clear_attempts, count_attempt, forget_attempts
from app.services.limits.signup_limit import take_place
from app.services.messaging.notifications import manager_ids, notify
from app.services.people import certifications
from app.services.people.certifications import Grant
from app.services.people.passwords import WeakPasswordError, hash_password, verify_password
from app.services.people.permissions import require_manager
from app.services.people.sessions import revoke_all
from app.services.rostering.assignments import remove_future_assignments

# The terms of use shown at sign-up (frontend/src/auth/terms.ts). Change both together.
TERMS_VERSION = "2026-12-03"


class UsernameTakenError(Exception):
    """Another account has this username."""


class EmailTakenError(Exception):
    """The email belongs to an employee or to a pending request."""


class AlreadyApprovedError(Exception):
    """Only a pending request can be approved or rejected."""


class WrongPasswordError(Exception):
    """The current password does not match."""


class NotApprovedError(Exception):
    """Only an approved user can be blocked."""


class CannotBlockSelfError(Exception):
    """Managers cannot block themselves."""


class ManagerBlockedError(Exception):
    """A manager who was just blocked cannot block or deactivate anyone."""


class ManagerDeactivatedError(Exception):
    """A manager who was just deactivated cannot block or deactivate anyone."""


class CannotDeactivateSelfError(Exception):
    """Managers cannot deactivate themselves."""


class ManagerExistsError(Exception):
    """The first-manager command works only while there is no general manager."""


class LastManagerError(Exception):
    """There must always be a general manager who can use the app."""


class UnknownAccountError(Exception):
    """No user has this account id."""


class NotAManagerAccountError(Exception):
    """The server commands work on general managers' accounts only."""


@dataclass(frozen=True)
class EmployeeDetails:
    """What a manager fills in when approving a request."""

    permission_role: PermissionRole
    driver_license: DriverLicense
    shifts_per_week: int
    is_operator: bool = False
    is_technician: bool = False
    is_shift_manager: bool = False
    is_technical_lead: bool = False
    certifications: frozenset[Grant] = frozenset()


def sign_up(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    work_email: str,
    username: str,
    password: str,
    accepted_terms: str | None = None,
) -> UserAccount:
    """Anyone may call this. The account can do nothing until it is approved.

    Takes one of today's places; a refused sign-up takes none.
    """
    account = _new_pending_account(
        session,
        first_name=first_name,
        last_name=last_name,
        work_email=work_email,
        username=username,
        password=password,
    )
    if accepted_terms is not None:
        account.terms_version = accepted_terms
        account.terms_accepted_at = datetime.now(UTC)
    take_place(session)
    session.add(account)
    session.flush()
    notify(
        session,
        manager_ids(session),
        "signup_requested",
        {"name": f"{account.requested_first_name} {account.requested_last_name}"},
    )
    return account


def _new_pending_account(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    work_email: str,
    username: str,
    password: str,
) -> UserAccount:
    """Check the details and build the account, without saving it."""
    username, work_email = username.strip(), work_email.strip()
    if _exists(session, func.lower(UserAccount.username) == func.lower(username)):
        raise UsernameTakenError
    if _exists(
        session, func.lower(UserAccount.requested_email) == func.lower(work_email)
    ) or _exists(session, func.lower(Employee.work_email) == func.lower(work_email)):
        raise EmailTakenError

    return UserAccount(
        username=username,
        password_hash=hash_password(password),
        requested_first_name=first_name.strip(),
        requested_last_name=last_name.strip(),
        requested_email=work_email,
    )


def _exists(session: Session, condition: ColumnElement[bool]) -> bool:
    return session.scalar(select(exists().where(condition))) is True


def _require_pending(account: UserAccount) -> None:
    if account.employee_id is not None:
        raise AlreadyApprovedError


def approve(
    session: Session, manager: Employee, account: UserAccount, details: EmployeeDetails
) -> Employee:
    """Create the employee from the request and the manager's details."""
    require_manager(manager)
    _require_pending(account)
    fields = asdict(details)
    del fields["certifications"]
    rows = certifications.rows_for(
        session,
        details.certifications,
        is_operator=details.is_operator,
        is_technician=details.is_technician,
    )
    employee = Employee(
        first_name=account.requested_first_name,
        last_name=account.requested_last_name,
        work_email=account.requested_email,
        certifications=rows,
        **fields,
    )
    session.add(employee)
    session.flush()  # assigns employee.id
    _link(account, employee, approved_by_id=manager.id)
    session.flush()
    _record_account(
        session,
        audit.Action.SIGNUP_APPROVED,
        manager,
        account,
        before={"status": "pending"},
        after={
            "status": "approved",
            "employee_id": employee.id,
            **fields,
            "certifications": certifications.described(session, details.certifications),
        },
    )
    return employee


def _link(account: UserAccount, employee: Employee, approved_by_id: int | None) -> None:
    account.employee_id = employee.id
    account.approved_by_id = approved_by_id
    account.approved_at = local_time.now()
    account.requested_first_name = None
    account.requested_last_name = None
    account.requested_email = None


def reject(session: Session, manager: Employee, account: UserAccount) -> None:
    """Delete the request, which frees its username and email."""
    require_manager(manager)
    _require_pending(account)
    # Only the username is kept: no name or email of someone who never joined.
    _record_account(
        session,
        audit.Action.SIGNUP_REJECTED,
        manager,
        account,
        before={"status": "pending"},
        after={"status": "rejected"},
    )
    session.delete(account)
    session.flush()


def change_password(
    session: Session,
    account: UserAccount,
    current_password: str,
    new_password: str,
    *,
    keep_session_id: int | None = None,
) -> None:
    """For the account's own user. Knowing the current password proves who they are.

    Logs out every device except `keep_session_id`, the one making the change.
    A wrong current password counts toward the login lock, and that count is committed.
    """
    username = account.username
    count_attempt(session, username)
    if not verify_password(account.password_hash, current_password):
        raise WrongPasswordError
    clear_attempts(session, username)
    # Otherwise "changing" an old password to itself would restart its clock.
    if new_password == current_password:
        raise WeakPasswordError(["same as current"])
    account.password_hash = hash_password(new_password)
    account.password_changed_at = datetime.now(UTC)
    account.must_change_password = False
    session.flush()
    revoke_all(session, account.id, keep_id=keep_session_id)


def reset_password(
    session: Session, manager: Employee, account: UserAccount, temporary_password: str
) -> None:
    """For a forgotten password. The user must replace it at the next login.

    Logs the user out everywhere.
    """
    require_manager(manager)
    _set_temporary_password(session, manager, account, temporary_password)


def _set_temporary_password(
    session: Session, actor: Employee | None, account: UserAccount, temporary_password: str
) -> None:
    before = {"must_change_password": account.must_change_password}
    account.password_hash = hash_password(temporary_password)
    account.must_change_password = True
    session.flush()
    revoke_all(session, account.id)
    _record_account(
        session,
        audit.Action.PASSWORD_RESET,
        actor,
        account,
        before=before,
        after={"must_change_password": True},
    )


def pending_accounts(
    session: Session, manager: Employee, *, limit: int, after_id: int | None = None
) -> list[UserAccount]:
    """Sign-ups waiting for a decision, oldest first."""
    require_manager(manager)
    query = select(UserAccount).where(UserAccount.employee_id.is_(None))
    if after_id is not None:
        query = query.where(UserAccount.id > after_id)
    return list(session.scalars(query.order_by(UserAccount.id).limit(limit)))


def approved_users(
    session: Session, manager: Employee, *, limit: int, after_id: int | None = None
) -> list[tuple[UserAccount, Employee]]:
    """Every user, by name. `after_id` is the account that ended the previous page."""
    require_manager(manager)
    order = (Employee.first_name, Employee.last_name, Employee.id)
    query = select(UserAccount, Employee).join(Employee, UserAccount.employee_id == Employee.id)
    if after_id is not None:
        last = session.execute(
            select(*order)
            .join(UserAccount, UserAccount.employee_id == Employee.id)
            .where(UserAccount.id == after_id)
        ).first()
        if last is None:
            raise UnknownAccountError
        # Rows that sort after that one. Comparing all three at once handles equal names.
        query = query.where(tuple_(*order) > tuple_(*last))
    query = query.order_by(*order).limit(limit)
    return [(account, employee) for account, employee in session.execute(query)]


def block(session: Session, manager: Employee, account: UserAccount) -> None:
    """Stop a user's access immediately. Blocking twice keeps the first record."""
    require_manager(manager)
    if account.employee_id is None:
        raise NotApprovedError
    if account.employee_id == manager.id:
        raise CannotBlockSelfError

    lock_and_check_actor(session, manager, account.employee_id)

    if account.blocked_at is None:
        account.blocked_at = local_time.now()
        account.blocked_by_id = manager.id
        session.flush()
        _record_account(
            session,
            audit.Action.USER_BLOCKED,
            manager,
            account,
            before={"blocked": False},
            after={"blocked": True},
        )
    revoke_all(session, account.id)


def unblock(session: Session, manager: Employee, account: UserAccount) -> None:
    """Allow logging in again. Earlier sessions stay cancelled."""
    require_manager(manager)
    _unblock(session, manager, account)


def _unblock(session: Session, actor: Employee | None, account: UserAccount) -> None:
    if account.blocked_at is None:
        return
    account.blocked_at = None
    account.blocked_by_id = None
    session.flush()
    _record_account(
        session,
        audit.Action.USER_UNBLOCKED,
        actor,
        account,
        before={"blocked": True},
        after={"blocked": False},
    )


def deactivate(session: Session, manager: Employee, account: UserAccount) -> list[Assignment]:
    """For a person who left. Returns the future assignments that were removed.

    Logs them out everywhere. Deactivating twice keeps the first record.
    """
    require_manager(manager)
    if account.employee_id is None:
        raise NotApprovedError
    if account.employee_id == manager.id:
        raise CannotDeactivateSelfError

    lock_and_check_actor(session, manager, account.employee_id)
    employee = session.get_one(Employee, account.employee_id)
    # Locked until the end of the transaction, so that no new assignment slips in between
    # the removal below and the commit (see `assignments.check_person`).
    session.refresh(employee, with_for_update=True)
    revoke_all(session, account.id)
    if employee.deactivated_at is not None:
        return []
    require_another_active_manager(session, employee)

    employee.deactivated_at = local_time.now()
    employee.deactivated_by_id = manager.id
    session.flush()
    removed = remove_future_assignments(session, employee.id)
    _record_account(
        session,
        audit.Action.USER_DEACTIVATED,
        manager,
        account,
        before={"deactivated": False},
        after={
            "deactivated": True,
            "removed_shift_ids": [assignment.shift_demand_id for assignment in removed],
        },
    )
    return removed


def reactivate(session: Session, manager: Employee, account: UserAccount) -> None:
    """For a person who came back. Removed assignments are not restored.

    Earlier sessions stay cancelled, and a block stays in place.
    """
    require_manager(manager)
    if account.employee_id is None:
        raise NotApprovedError
    lock_and_check_actor(session, manager, account.employee_id)
    employee = session.get_one(Employee, account.employee_id)
    session.refresh(employee, with_for_update=True)
    if employee.deactivated_at is None:
        return
    employee.deactivated_at = None
    employee.deactivated_by_id = None
    session.flush()
    _record_account(
        session,
        audit.Action.USER_REACTIVATED,
        manager,
        account,
        before={"deactivated": True},
        after={"deactivated": False},
    )


def require_another_active_manager(session: Session, leaving: Employee) -> None:
    """Refuse to take away the last general manager who can use the app.

    Anything that removes a manager's access or permission must call this first. It locks
    the managers' accounts until the transaction ends, so that two such changes made at
    the same moment take turns, and the second one sees what the first did.
    """
    _lock_accounts(session, leaving.id)
    # A separate statement, so that it sees what was committed while waiting for the lock.
    query = (
        select(UserAccount.id)
        .join(Employee, UserAccount.employee_id == Employee.id)
        .where(
            Employee.permission_role == PermissionRole.MANAGER,
            Employee.deactivated_at.is_(None),
            UserAccount.blocked_at.is_(None),
            Employee.id != leaving.id,
        )
    )
    if session.scalars(query).first() is None:
        raise LastManagerError


def _lock_accounts(session: Session, target_employee_id: int) -> list[UserAccount]:
    """Lock every manager's account and the target's, and read them again.

    Every change to someone's access locks through here, always in the same order, so two
    changes cannot deadlock or act on what the other is changing.
    """
    managers = select(Employee.id).where(Employee.permission_role == PermissionRole.MANAGER)
    query = (
        select(UserAccount)
        .where(
            UserAccount.employee_id.in_(managers) | (UserAccount.employee_id == target_employee_id)
        )
        .order_by(UserAccount.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query))


def lock_and_check_actor(session: Session, manager: Employee, target_employee_id: int) -> None:
    """Lock the accounts, and refuse a manager who lost access or permission a moment ago.

    Without this, two managers could block, deactivate or demote each other at the same
    moment.
    """
    locked = _lock_accounts(session, target_employee_id)
    if any(row.employee_id == manager.id and row.blocked_at is not None for row in locked):
        raise ManagerBlockedError
    session.refresh(manager)
    if manager.deactivated_at is not None:
        raise ManagerDeactivatedError
    require_manager(manager)


def server_reset_password(session: Session, username: str, temporary_password: str) -> None:
    """For a server command, when no manager can log in. Active manager accounts only.

    Also ends the login lock. It does not unblock.
    """
    account = _manager_account(session, username)
    _set_temporary_password(session, None, account, temporary_password)
    forget_attempts(session, account.username)


def server_unblock(session: Session, username: str) -> None:
    """For a server command, when no manager can log in. Manager accounts only."""
    _unblock(session, None, _manager_account(session, username))


def _manager_account(session: Session, username: str) -> UserAccount:
    account = session.scalars(
        select(UserAccount)
        .join(Employee, UserAccount.employee_id == Employee.id)
        .where(
            func.lower(UserAccount.username) == func.lower(username.strip()),
            Employee.permission_role == PermissionRole.MANAGER,
            Employee.deactivated_at.is_(None),
        )
    ).one_or_none()
    if account is None:
        raise NotAManagerAccountError
    return account


def _record_account(
    session: Session,
    action: audit.Action,
    actor: Employee | None,
    account: UserAccount,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    audit.record(
        session,
        action,
        actor,
        audit.Subject.ACCOUNT,
        subject_id=account.id,
        subject_name=account.username,
        before=before,
        after=after,
    )


def create_first_manager(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    work_email: str,
    username: str,
    password: str,
) -> Employee:
    """Create an approved general manager, when there is nobody who could approve one.

    No job role, license "none" and zero shifts: these can be filled in later.
    """
    has_manager = _exists(
        session,
        (Employee.permission_role == PermissionRole.MANAGER)
        & (UserAccount.employee_id == Employee.id),
    )
    if has_manager:
        raise ManagerExistsError
    # Not a public sign-up, so it does not use one of the daily places.
    account = _new_pending_account(
        session,
        first_name=first_name,
        last_name=last_name,
        work_email=work_email,
        username=username,
        password=password,
    )
    session.add(account)
    employee = Employee(
        first_name=account.requested_first_name,
        last_name=account.requested_last_name,
        work_email=account.requested_email,
        permission_role=PermissionRole.MANAGER,
        driver_license=DriverLicense.NONE,
        shifts_per_week=0,
    )
    session.add(employee)
    session.flush()
    _link(account, employee, approved_by_id=None)
    session.flush()
    _record_account(
        session,
        audit.Action.FIRST_MANAGER_CREATED,
        None,
        account,
        after={"employee_id": employee.id, "permission_role": PermissionRole.MANAGER},
    )
    return employee
