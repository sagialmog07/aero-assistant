"""Reading and editing an employee's details (docs/spec.md, "עובד").

Functions flush but do not commit.
"""

from dataclasses import asdict, dataclass
from dataclasses import fields as dataclass_fields

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import (
    Assignment,
    Employee,
    JobRole,
    PermissionRole,
    RosterSlot,
    ShiftDemand,
    Tool,
    UserAccount,
)
from app.services import audit
from app.services.people import accounts, certifications
from app.services.people.certifications import Grant
from app.services.people.permissions import require_manager
from app.services.rostering.assignments import is_qualified

# What decides the positions a person may fill. A change to any of these is logged.
CERTIFICATION_FIELDS = (
    "is_operator",
    "is_technician",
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

    coming = _coming_positions(session, employee.id)
    old_grants = certifications.grants_of(employee)
    rows = certifications.rows_for(
        session,
        profile.certifications,
        is_operator=profile.is_operator,
        is_technician=profile.is_technician,
        current=employee.certifications,
    )
    after = certifications.proposed(
        rows,
        is_operator=profile.is_operator,
        is_technician=profile.is_technician,
        is_shift_manager=profile.is_shift_manager,
        is_technical_lead=profile.is_technical_lead,
    )
    # Only shifts this change makes the person unfit for, so that an unrelated edit,
    # such as an email, is never held up. Checked before anything is changed.
    lost = [
        shift
        for slot, shift in coming
        if is_qualified(employee, slot, shift.tool_id)
        and not is_qualified(after, slot, shift.tool_id)
    ]
    if lost:
        raise StillAssignedError(list(dict.fromkeys(lost)))
    old_permission = employee.permission_role
    old: dict[str, object] = {name: getattr(employee, name) for name in CERTIFICATION_FIELDS}
    fields = asdict(profile)
    del fields["certifications"]
    for name, value in fields.items():
        setattr(employee, name, value)
    if profile.certifications != old_grants:
        employee.certifications = rows
        # Certifications are separate rows, so the version is raised even if only they
        # changed.
        flag_modified(employee, "is_operator")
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
    new: dict[str, object] = {name: getattr(employee, name) for name in CERTIFICATION_FIELDS}
    if profile.certifications != old_grants:
        old["certifications"] = certifications.described(session, old_grants)
        new["certifications"] = certifications.described(session, profile.certifications)
    changed = [name for name in new if new[name] != old[name]]
    if changed:
        _record(
            session,
            audit.Action.CERTIFICATIONS_CHANGED,
            manager,
            account,
            {name: old[name] for name in changed},
            {name: new[name] for name in changed},
        )
    return employee


def set_tool_certification(
    session: Session,
    manager: Employee,
    account: UserAccount,
    tool: Tool,
    *,
    operator: bool,
    technician: bool,
    version: int,
) -> Employee:
    """Mark, from the tool's side, in which roles a person may fly it. Everything else
    stays. Checked and logged like any change to the person (`update`).
    """
    require_manager(manager)
    if account.employee_id is None:
        raise accounts.NotApprovedError
    employee = session.get_one(Employee, account.employee_id)
    # `update` refuses the change if the person is no longer at `version`, so what is
    # read here is what gets replaced.
    grants = {g for g in certifications.grants_of(employee) if g.tool_id != tool.id}
    wanted = ((operator, JobRole.OPERATOR), (technician, JobRole.TECHNICIAN))
    grants |= {Grant(tool.id, role) for chosen, role in wanted if chosen}
    current = {field.name: getattr(employee, field.name) for field in dataclass_fields(Profile)}
    profile = Profile(**current | {"certifications": frozenset(grants)})
    return update(session, manager, account, profile, version=version)


def active_users(session: Session, manager: Employee) -> list[tuple[UserAccount, Employee]]:
    """Everyone with an account who still works here, by name."""
    require_manager(manager)
    query = (
        select(UserAccount, Employee)
        .join(Employee, UserAccount.employee_id == Employee.id)
        .where(Employee.deactivated_at.is_(None))
        .order_by(Employee.first_name, Employee.last_name, Employee.id)
    )
    return [(account, employee) for account, employee in session.execute(query)]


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
