"""Reading what a manager needs to name things: the ids and versions other tools take."""

from datetime import datetime

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import local_time
from app.agents.tools import as_person
from app.agents.write_tools import Id
from app.models import Employee, JobRole, ShiftDemand
from app.services import tools as tool_rules
from app.services import vehicles as fleet
from app.services.people.permissions import require_manager
from app.services.rostering import shift_types, sites


class Named(BaseModel):
    id: int
    name: str
    # To change or retire it; null where nothing needs it.
    version: int | None


class ShiftType(Named):
    tool_id: int
    operators_required: int
    technicians_required: int


class Site(Named):
    to_takeoff_minutes: int
    flight_minutes: int
    to_end_minutes: int
    retired: bool


class Tool(Named):
    color: str
    retired: bool


class Vehicle(Named):
    plate_number: str
    license_required: str
    retired: bool


class ShiftVehicleRow(BaseModel):
    vehicle_id: int | None
    note: str | None


class ShiftDetails(BaseModel):
    shift_id: int
    version: int
    tool_id: int
    sequence_type: str
    is_scramble: bool
    site_id: int | None
    location: str
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    operators: int
    technicians: int
    project_number: str | None
    notes: str | None
    vehicles: list[ShiftVehicleRow]
    mission_id: int | None
    cancelled: bool


def register(server: MCPServer) -> None:
    reads = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(annotations=reads)
    async def shift_details(shift_id: Id) -> ShiftDetails:
        """For general managers: everything `change_shift` sends, of one shift."""

        def work(session: Session, person: Employee) -> ShiftDetails:
            require_manager(person)
            shift = session.get(ShiftDemand, shift_id)
            if shift is None:
                raise ToolError("There is no such shift.")
            roles = [slot.job_role for slot in shift.slots]
            local = local_time.LOCAL_ZONE
            return ShiftDetails(
                shift_id=shift.id,
                version=shift.version,
                tool_id=shift.tool_id,
                sequence_type=shift.sequence_type.value,
                is_scramble=shift.is_scramble,
                site_id=shift.site_id,
                location=shift.location,
                report_at=shift.report_at.astimezone(local),
                takeoff_at=shift.takeoff_at.astimezone(local),
                landing_at=shift.landing_at.astimezone(local),
                end_at=shift.end_at.astimezone(local),
                operators=roles.count(JobRole.OPERATOR),
                technicians=roles.count(JobRole.TECHNICIAN),
                project_number=shift.project_number,
                notes=shift.notes,
                vehicles=[
                    ShiftVehicleRow(vehicle_id=row.vehicle_id, note=row.note)
                    for row in shift.vehicles
                ],
                mission_id=shift.joint_mission_id,
                cancelled=shift.cancelled_at is not None,
            )

        return await as_person(work)

    @server.tool(annotations=reads)
    async def list_shift_types() -> list[ShiftType]:
        """For general managers: the named templates for new shifts."""

        def work(session: Session, person: Employee) -> list[ShiftType]:
            return [
                ShiftType(
                    id=row.id,
                    name=row.name,
                    version=row.version,
                    tool_id=row.tool_id,
                    operators_required=row.operators_required,
                    technicians_required=row.technicians_required,
                )
                for row in shift_types.list_types(session, person)
            ]

        return await as_person(work)

    @server.tool(annotations=reads)
    async def list_sites() -> list[Site]:
        """For general managers: the sites, retired ones included."""

        def work(session: Session, person: Employee) -> list[Site]:
            rows = [
                *sites.list_sites(session, person),
                *sites.list_sites(session, person, retired=True),
            ]
            return [
                Site(
                    id=row.id,
                    name=row.name,
                    version=row.version,
                    to_takeoff_minutes=row.to_takeoff_minutes,
                    flight_minutes=row.flight_minutes,
                    to_end_minutes=row.to_end_minutes,
                    retired=row.retired_at is not None,
                )
                for row in {row.id: row for row in rows}.values()
            ]

        return await as_person(work)

    @server.tool(annotations=reads)
    async def list_tools() -> list[Tool]:
        """For general managers: what shifts fly with, retired ones included."""

        def work(session: Session, person: Employee) -> list[Tool]:
            rows = [
                *tool_rules.list_tools(session, person),
                *tool_rules.list_tools(session, person, retired=True),
            ]
            return [
                Tool(
                    id=row.id,
                    name=row.name,
                    version=row.version,
                    color=row.color,
                    retired=row.retired_at is not None,
                )
                for row in {row.id: row for row in rows}.values()
            ]

        return await as_person(work)

    @server.tool(annotations=reads)
    async def list_vehicles() -> list[Vehicle]:
        """For general managers: the vehicles, retired ones included (up to 100 of each)."""

        def work(session: Session, person: Employee) -> list[Vehicle]:
            require_manager(person)
            rows = [
                *fleet.fleet(session, retired=False, limit=100),
                *fleet.fleet(session, retired=True, limit=100),
            ]
            return [
                Vehicle(
                    id=row.id,
                    name=row.name,
                    version=row.version,
                    plate_number=row.plate_number,
                    license_required=row.license_required.value,
                    retired=row.retired_at is not None,
                )
                for row in {row.id: row for row in rows}.values()
            ]

        return await as_person(work)
