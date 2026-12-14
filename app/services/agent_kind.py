"""The shape of a thing an agent may ask that waits for approval (D22). The kinds are in
`agent_action_kinds.py` and the files it gathers.
"""

import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app.models import Employee
from app.services.planning.weeks import require_week_start


class NoSuchThingError(Exception):
    """What was asked about is not there (any more)."""


class ImpossibleError(Exception):
    """The service refuses it as things are now."""


@dataclass(frozen=True)
class Description:
    """What the person is asked to approve."""

    title: str
    lines: tuple[str, ...]
    # Changes when what would happen changes, so an approval covers only what was shown.
    fingerprint: str
    # A short name for the audit log.
    subject: str


class Kind[Arguments: BaseModel]:
    """One thing that can be asked. `describe` and `hold` change nothing."""

    name: str
    arguments: type[Arguments]

    def describe(self, session: Session, person: Employee, arguments: Arguments) -> Description:
        """Raises like the service would if this person may not do it."""
        raise NotImplementedError

    def hold_first(self, session: Session, person: Employee, arguments: Arguments) -> None:
        """Locks that must come before any other, for what other requests lock in turn."""

    def hold(self, session: Session, arguments: Arguments) -> None:
        """Lock what the description was built from, until the transaction ends."""
        raise NotImplementedError

    def run(self, session: Session, person: Employee, arguments: Arguments) -> None:
        raise NotImplementedError


def fingerprint(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WeekArguments(Arguments):
    week_start: date

    @field_validator("week_start")
    @classmethod
    def _a_week(cls, day: date) -> date:
        # The limits of `services/inputs.py`: dates at the ends of the calendar overflow.
        if not 2000 <= day.year <= 2100:
            raise ValueError("the year must be between 2000 and 2100")
        require_week_start(day)
        return day
