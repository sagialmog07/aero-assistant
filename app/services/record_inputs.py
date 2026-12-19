"""What may be entered for sites, tools, vehicles, shift types, the calendar and swaps.
The screens' requests and the agent tools use these, so each limit is written once.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import (
    MAX_SITE_MINUTES,
    SWAP_NOTE_LENGTH,
    TAIL_NUMBER_LENGTH,
    TOOL_NAME_LENGTH,
    WEEK_NOTE_LENGTH,
    VehicleLicense,
)
from app.services.inputs import EmptyIsNone, Moment


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# From the screens' requests in `api/rostering/shift_types.py`.

SHIFT_TYPE_NAME_LENGTH = 50


# Far more than any real shift; stops a typo such as 300 from building 300 positions.
MAX_TYPE_CREW = 20


class ShiftTypeFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=SHIFT_TYPE_NAME_LENGTH)
    tool_id: int
    # Both include the lead (shift manager, technical lead), so at least one each.
    operators_required: int = Field(ge=1, le=MAX_TYPE_CREW)
    technicians_required: int = Field(ge=1, le=MAX_TYPE_CREW)


class ChangedShiftType(ShiftTypeFields):
    version: int


# From the screens' requests in `api/rostering/sites.py`.

# The name is copied into a shift's location, so it has the same limit.
SITE_NAME_LENGTH = 100


class SiteFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=SITE_NAME_LENGTH)
    to_takeoff_minutes: int = Field(ge=0, le=MAX_SITE_MINUTES)
    flight_minutes: int = Field(ge=0, le=MAX_SITE_MINUTES)
    to_end_minutes: int = Field(ge=0, le=MAX_SITE_MINUTES)

    @model_validator(mode="after")
    def _takes_some_time(self) -> Self:
        if self.to_takeoff_minutes + self.flight_minutes + self.to_end_minutes == 0:
            raise ValueError("a shift there must take some time")
        return self


class ChangedSite(SiteFields):
    version: int


# From the screens' requests in `api/tools.py`.


class ToolFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=TOOL_NAME_LENGTH)
    color: str = Field(pattern="^#[0-9a-fA-F]{6}$")


class ChangedTool(ToolFields):
    version: int


# From the screens' requests in `api/aircraft.py`.


class AircraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tool_id: Annotated[int, Field(ge=1)]
    tail_number: str = Field(min_length=1, max_length=TAIL_NUMBER_LENGTH)


class ChangedAircraft(AircraftFields):
    version: int


class WeekNotesIn(_Strict):
    """A manager's notes for a week (דגשים לשבוע). Empty text clears them."""

    text: Annotated[str, Field(max_length=WEEK_NOTE_LENGTH)]
    # The version the screen showed: 0 when the week had no notes.
    version: Annotated[int, Field(ge=0)]


class AircraftServiceable(BaseModel):
    serviceable: bool
    version: int


# From the screens' requests in `api/vehicles.py`.

VEHICLE_NAME_LENGTH = 100


PLATE_LENGTH = 20


MAX_KM = 10_000_000


Km = Annotated[int, Field(ge=0, le=MAX_KM)]


class VehicleDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=VEHICLE_NAME_LENGTH)
    plate_number: str = Field(min_length=1, max_length=PLATE_LENGTH)
    license_required: VehicleLicense


class NewVehicle(VehicleDetails):
    km: Km


class ChangedVehicle(VehicleDetails):
    version: int


# From the screens' requests in `api/calendar.py`.

TITLE_LENGTH = 100


DESCRIPTION_LENGTH = 1000


# The same lengths as a weekly constraint's reason and details.
ABSENCE_REASON_LENGTH = 100


ABSENCE_DETAILS_LENGTH = 500


class _Period(_Strict):
    start_at: Moment
    end_at: Moment

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class EventFields(_Period):
    title: str = Field(min_length=1, max_length=TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=DESCRIPTION_LENGTH)


class ChangedEvent(EventFields):
    version: int


class NewAbsence(_Period):
    reason: str = Field(min_length=1, max_length=ABSENCE_REASON_LENGTH)
    details: str | None = Field(default=None, max_length=ABSENCE_DETAILS_LENGTH)
    # Empty means "for me". A manager names the employee, and the absence is approved at once.
    employee_id: int | None = None


# From the screens' requests in `api/rostering/swaps.py`.

SwapNote = Annotated[str, Field(max_length=SWAP_NOTE_LENGTH), EmptyIsNone]


class NewSwap(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    shift_id: int
    suggested_employee_id: int | None = None
    note: SwapNote | None = None
