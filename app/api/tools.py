"""Tools and their colors: the manager's sidebar screen. General managers only."""

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.models import TOOL_NAME_LENGTH, Tool
from app.services import tools

router = APIRouter(tags=["managers"])


class ToolFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=TOOL_NAME_LENGTH)
    color: str = Field(pattern="^#[0-9a-fA-F]{6}$")


class ChangedTool(ToolFields):
    version: int


class ToolOut(BaseModel):
    id: int
    version: int
    name: str
    color: str
    built_in: bool  # 2C and 3B, which cannot be retired yet
    retired: bool


def _out(tool: Tool) -> ToolOut:
    return ToolOut(
        id=tool.id,
        version=tool.version,
        name=tool.name,
        color=tool.color,
        built_in=tool.legacy_platform is not None,
        retired=tool.retired_at is not None,
    )


def _find(database: Session, tool_id: int) -> Tool:
    tool = database.get(Tool, tool_id)
    if tool is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return tool


def _name_taken(error: IntegrityError) -> ApiError:
    if "uq_tool_name_lower_in_use" in str(error.orig):
        return ApiError(status.HTTP_409_CONFLICT, "tool_name_taken")
    raise error


def _details(body: ToolFields) -> tools.Details:
    return tools.Details(name=body.name, color=body.color)


@router.get("/tools")
def list_tools(
    login: ManagerLogin, database: DatabaseSession, retired: bool = False
) -> list[ToolOut]:
    """Sorted by name. Few enough that no paging is needed."""
    return [_out(tool) for tool in tools.list_tools(database, login.employee, retired=retired)]


@router.post("/tools", status_code=status.HTTP_201_CREATED)
def create_tool(body: ToolFields, login: ManagerLogin, database: DatabaseSession) -> ToolOut:
    try:
        tool = tools.create_tool(database, login.employee, _details(body))
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(tool)
    database.commit()
    return result


@router.put("/tools/{tool_id}")
def change_tool(
    tool_id: int, body: ChangedTool, login: ManagerLogin, database: DatabaseSession
) -> ToolOut:
    tool = _find(database, tool_id)
    try:
        tools.update_tool(database, login.employee, tool, _details(body), version=body.version)
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(tool)
    database.commit()
    return result


@router.post("/tools/{tool_id}/retire")
def retire_tool(
    tool_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> ToolOut:
    tool = _find(database, tool_id)
    try:
        tools.retire(database, login.employee, tool, version=version)
    except tools.BuiltInToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_built_in") from None
    result = _out(tool)
    database.commit()
    return result


@router.post("/tools/{tool_id}/restore")
def restore_tool(
    tool_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> ToolOut:
    tool = _find(database, tool_id)
    try:
        tools.restore(database, login.employee, tool, version=version)
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(tool)
    database.commit()
    return result
