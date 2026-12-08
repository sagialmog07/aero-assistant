"""Shift types, such as "netz": the manager's sidebar screen. General managers only."""

from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.models import ShiftType, Tool
from app.services import tools
from app.services.rostering import shift_types

router = APIRouter(tags=["managers"])

NAME_LENGTH = 50
# Far more than any real shift; stops a typo such as 300 from building 300 positions.
MAX_CREW = 20


class ShiftTypeFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=NAME_LENGTH)
    tool_id: int
    # Both include the lead (shift manager, technical lead), so at least one each.
    operators_required: int = Field(ge=1, le=MAX_CREW)
    technicians_required: int = Field(ge=1, le=MAX_CREW)


class ChangedShiftType(ShiftTypeFields):
    version: int


class ShiftTypeOut(BaseModel):
    id: int
    name: str
    tool_id: int
    tool_name: str
    tool_color: str
    operators_required: int
    technicians_required: int
    version: int


def _out(shift_type: ShiftType) -> ShiftTypeOut:
    return ShiftTypeOut(
        id=shift_type.id,
        name=shift_type.name,
        tool_id=shift_type.tool_id,
        tool_name=shift_type.tool.name,
        tool_color=shift_type.tool.color,
        operators_required=shift_type.operators_required,
        technicians_required=shift_type.technicians_required,
        version=shift_type.version,
    )


def _fields(database: Session, body: ShiftTypeFields) -> dict[str, Any]:
    """The body as the service takes it, with the tool itself."""
    tool = database.get(Tool, body.tool_id)
    if tool is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return body.model_dump(exclude={"tool_id", "version"}) | {"tool": tool}


def _retired() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "tool_retired")


def _find(database: Session, type_id: int, version: int) -> ShiftType:
    shift_type = database.get(ShiftType, type_id)
    if shift_type is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    if shift_type.version != version:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    return shift_type


def _name_taken() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "name_taken")


@router.get("/shift-types")
def list_shift_types(login: ManagerLogin, database: DatabaseSession) -> list[ShiftTypeOut]:
    """Sorted by name. Few enough that no paging is needed."""
    return [_out(row) for row in shift_types.list_types(database, login.employee)]


@router.post("/shift-types", status_code=status.HTTP_201_CREATED)
def create_shift_type(
    body: ShiftTypeFields, login: ManagerLogin, database: DatabaseSession
) -> ShiftTypeOut:
    try:
        created = shift_types.create_type(database, login.employee, **_fields(database, body))
        result = _out(created)
        database.commit()
    except tools.RetiredToolError:
        raise _retired() from None
    except (shift_types.NameTakenError, IntegrityError):
        # IntegrityError: another manager took the name a moment ago.
        raise _name_taken() from None
    return result


@router.put("/shift-types/{type_id}")
def change_shift_type(
    type_id: int, body: ChangedShiftType, login: ManagerLogin, database: DatabaseSession
) -> ShiftTypeOut:
    """Existing shifts keep the values they were made with."""
    shift_type = _find(database, type_id, body.version)
    fields = _fields(database, body)
    try:
        shift_types.update_type(database, login.employee, shift_type, **fields)
        result = _out(shift_type)
        database.commit()
    except tools.RetiredToolError:
        raise _retired() from None
    except (shift_types.NameTakenError, IntegrityError):
        raise _name_taken() from None
    return result


@router.delete("/shift-types/{type_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shift_type(
    type_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Shifts made from it stay as they are."""
    shift_types.delete_type(database, login.employee, _find(database, type_id, version))
    database.commit()
