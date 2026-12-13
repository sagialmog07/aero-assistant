"""What may be entered into a week, and how long it may be. The screens' requests and the
agent tools check their input with these same models.
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.inputs import Day, Moment

# A reason is a word or two ("wedding"); details are a sentence or two.
REASON_LENGTH = 100
DETAILS_LENGTH = 500
NOTE_LENGTH = 200


class Strict(BaseModel):
    # Unknown fields are refused, so a typo is not silently ignored.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConstraintFields(Strict):
    start_at: Moment
    end_at: Moment
    reason: str = Field(min_length=1, max_length=REASON_LENGTH)
    details: str | None = Field(default=None, max_length=DETAILS_LENGTH)

    @model_validator(mode="after")
    def _ends_after_start(self) -> Self:
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class PreferenceFields(Strict):
    day: Day
    note: str | None = Field(default=None, max_length=NOTE_LENGTH)


class DesiredShifts(Strict):
    # The service applies the real limit: 7 for the employee, the contract for a manager.
    count: int = Field(ge=0, le=100)
    # `submission_version` from the week the screen showed; null if it had none.
    version: int | None
