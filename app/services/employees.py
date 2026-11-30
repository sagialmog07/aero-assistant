"""Reading and editing an employee's details (docs/spec.md, "עובד").

Functions flush but do not commit.
"""

from dataclasses import asdict, dataclass

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import (
    Assignment,
    Employee,
    PermissionRole,
    RosterSlot,
    ShiftDemand,
    UserAccount,
)
from app.services import accounts, audit
from app.services.assignments import is_qualified
from app.services.permissions import require_manager

# What decides the positions a person may fill. A change to any of these is logged.
CERTIFICATION_FIELDS = (
    "is_operator",
    "is_technician",
    "operator_2c",
    "operator_3b",
    "technician_2c",
    "technician_3b",
    "is_shift_manager",
    "is_technical_lead",
)


@dataclass(frozen=True, kw_only=True)
class Profile(accounts.EmployeeDetails):
    """Everything a manager can edit about an employee."""

    first_name: str
    last_name: str
    work_email: str


class StillAssignedError(Exception):
    """The person is on coming shifts that the new certifications do not allow."""

    def __init__(self, shifts: list[ShiftDemand]) -> None:
        super().__init__("assigned to shifts they would no longer be certified for")
        self.shifts = shifts


def update(
    session: Session,
    manager: Employee,
    account: UserAccount,
    profile: Profile,
    *,
    version: int,
) -> Employee:
    """Replace an employee's details. `version` is the one the change was based on."""
    require_manager(manager)
    if account.employee_id is None:
        raise accounts.NotApprovedError
    # Also refuses a manager whose access or permission was taken away a moment ago.
    accounts.lock_and_check_actor(session, manager, account.employee_id)
    employee = session.get_one(Employee, account.employee_id)
    # The lock assigning also takes (`assignments.check_person`), so nobody can be put on
    # a shift between the check below and the commit.
    session.refresh(employee, with_for_update={"key_share": True})
    if employee.version != version:
        raise StaleDataError("the employee was changed since it was read")

    if (
        employee.permission_role == PermissionRole.MANAGER
        and profile.permission_role != PermissionRole.MANAGER
    ):
        accounts.require_another_active_manager(session, employee)
    if profile.work_email.lower() != employee.work_email.lower():
        _require_email_not_requested(session, profile.work_email)

    # Read before changing anything: a query would save a half-checked change first.
    coming = _coming_positions(session, employee.id)
    qualified = [shift for slot, shift in coming if is_qualified(employee, slot, shift.platform)]
    old_permission = employee.permission_role
    old = {name: getattr(employee, name) for name in CERTIFICATION_FIELDS}
    for name, value in asdict(profile).items():
        setattr(employee, name, value)
    # Only shifts this change makes the person unfit for, so that an unrelated edit,
    # such as an email, is never held up.
    lost = [
        shift
        for slot, shift in coming
        if shift in qualified and not is_qualified(employee, slot, shift.platform)
    ]
    if lost:
        session.expire(employee)  # throws the unsaved change away
        raise StillAssignedError(list(dict.fromkeys(lost)))
    session.flush()

    if employee.permission_role != old_permission:
        _record(
            session,
            audit.Action.PERMISSION_CHANGED,
            manager,
            account,
            {"permission_role": old_permission},
            {"permission_role": employee.permission_role},
        )
    changed = [name for name in CERTIFICATION_FIELDS if getattr(employee, name) != old[name]]
    if changed:
        _record(
            session,
            audit.Action.CERTIFICATIONS_CHANGED,
            manager,
            account,
            {name: old[name] for name in changed},
            {name: getattr(employee, name) for name in changed},
        )
    return employee


def _coming_positions(session: Session, employee_id: int) -> list[tuple[RosterSlot, ShiftDemand]]:
    """The positions the person holds on shifts that have not started."""
    query = (
        select(RosterSlot, ShiftDemand)
        .join(Assignment, Assignment.roster_slot_id == RosterSlot.id)
        .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
        .where(Assignment.employee_id == employee_id, Assignment.start_at > local_time.now())
        .order_by(Assignment.start_at, Assignment.id)
        .execution_options(populate_existing=True)
    )
    return [(slot, shift) for slot, shift in session.execute(query)]


def _require_email_not_requested(session: Session, email: str) -> None:
    """A waiting sign-up holds its email. Other employees' emails the database refuses."""
    requested = exists().where(func.lower(UserAccount.requested_email) == func.lower(email))
    if session.scalar(select(requested)):
        raise accounts.EmailTakenError


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    account: UserAccount,
    before: dict[str, object],
    after: dict[str, object],
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.ACCOUNT,
        subject_id=account.id,
        subject_name=account.username,
        before=before,
        after=after,
    )
