"""Sign-ups and users through a general manager's agent. Reading is direct; every change
waits for the person's approval in the app.
"""

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.action_tools import Requested, _ask
from app.agents.tools import as_person
from app.agents.write_tools import Id
from app.models import DriverLicense, Employee, JobRole, PermissionRole, UserAccount
from app.services.agent_people_kinds import SignupDetails, UserChanges
from app.services.people import accounts
from app.services.people.permissions import require_manager


class Signup(BaseModel):
    account_id: int
    username: str
    first_name: str
    last_name: str
    work_email: str


class User(BaseModel):
    account_id: int
    employee_id: int
    name: str
    permission_role: PermissionRole
    blocked: bool
    deactivated: bool


class Certified(BaseModel):
    tool_id: int
    job_role: JobRole


class UserDetails(User):
    work_email: str
    driver_license: DriverLicense
    shifts_per_week: int
    is_operator: bool
    is_technician: bool
    is_shift_manager: bool
    is_technical_lead: bool
    certifications: list[Certified]


def _user(account: UserAccount, employee: Employee) -> User:
    return User(
        account_id=account.id,
        employee_id=employee.id,
        name=f"{employee.first_name} {employee.last_name}",
        permission_role=employee.permission_role,
        blocked=account.blocked_at is not None,
        deactivated=employee.deactivated_at is not None,
    )


def register(server: MCPServer) -> None:
    reads = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    waits = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

    @server.tool(annotations=reads)
    async def list_signups() -> list[Signup]:
        """For general managers: sign-ups waiting for a decision, oldest first."""

        def work(session: Session, me: Employee) -> list[Signup]:
            return [
                Signup(
                    account_id=account.id,
                    username=account.username,
                    first_name=account.requested_first_name or "",
                    last_name=account.requested_last_name or "",
                    work_email=account.requested_email or "",
                )
                for account in accounts.pending_accounts(session, me, limit=100)
            ]

        return await as_person(work)

    @server.tool(annotations=reads)
    async def list_users() -> list[User]:
        """For general managers: everyone approved, by name."""

        def work(session: Session, me: Employee) -> list[User]:
            return [_user(*row) for row in accounts.approved_users(session, me, limit=500)]

        return await as_person(work)

    @server.tool(annotations=reads)
    async def user_details(account_id: Id) -> UserDetails:
        """For general managers: one user's role, license, contract and certifications."""

        def work(session: Session, me: Employee) -> UserDetails:
            require_manager(me)
            account = session.get(UserAccount, account_id)
            if account is None or account.employee_id is None:
                raise ToolError("There is no such user.")
            employee = session.get_one(Employee, account.employee_id)
            return UserDetails(
                **_user(account, employee).model_dump(),
                work_email=employee.work_email,
                driver_license=employee.driver_license,
                shifts_per_week=employee.shifts_per_week,
                is_operator=employee.is_operator,
                is_technician=employee.is_technician,
                is_shift_manager=employee.is_shift_manager,
                is_technical_lead=employee.is_technical_lead,
                certifications=[
                    Certified(tool_id=c.tool_id, job_role=c.job_role)
                    for c in employee.certifications
                ],
            )

        return await as_person(work)

    @server.tool(annotations=waits)
    async def request_approve_signup(account_id: int, details: SignupDetails) -> Requested:
        """For general managers: ask to approve a sign-up (`list_signups`) with these
        details.
        """
        chosen = details.model_dump(mode="json")
        return await _ask("approve_signup", {"account_id": account_id, "details": chosen})

    @server.tool(annotations=waits)
    async def request_reject_signup(account_id: int) -> Requested:
        """For general managers: ask to reject and delete a sign-up."""
        return await _ask("reject_signup", {"account_id": account_id})

    @server.tool(annotations=waits)
    async def request_edit_user(account_id: int, changes: UserChanges) -> Requested:
        """For general managers: ask to change a user's permission, license, contract, job
        roles or certifications. Names and emails are edited in the app.
        """
        chosen = changes.model_dump(mode="json")
        return await _ask("edit_user", {"account_id": account_id, "changes": chosen})

    @server.tool(annotations=waits)
    async def request_block_user(account_id: int) -> Requested:
        """For general managers: ask to stop a user's access to the app."""
        return await _ask("block_user", {"account_id": account_id})

    @server.tool(annotations=waits)
    async def request_unblock_user(account_id: int) -> Requested:
        """For general managers: ask to let a blocked user in again."""
        return await _ask("unblock_user", {"account_id": account_id})

    @server.tool(annotations=waits)
    async def request_deactivate_user(account_id: int) -> Requested:
        """For general managers: ask to deactivate a person who left."""
        return await _ask("deactivate_user", {"account_id": account_id})

    @server.tool(annotations=waits)
    async def request_reactivate_user(account_id: int) -> Requested:
        """For general managers: ask to take back a person who returned."""
        return await _ask("reactivate_user", {"account_id": account_id})
