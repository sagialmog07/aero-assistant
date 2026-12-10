"""What an agent may ask to do that waits for its person's approval (D22): for each kind,
the words the person reads and the service call that runs if they approve.

The words are built here from the data as it is now. Nothing the agent wrote is in them.
"""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app.models import Employee
from app.services.people.permissions import require_manager
from app.services.planning import publication, shortfalls
from app.services.planning.weeks import require_week_start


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

    def hold(self, session: Session, arguments: Arguments) -> None:
        """Lock what the description was built from, until the transaction ends."""
        raise NotImplementedError

    def run(self, session: Session, person: Employee, arguments: Arguments) -> None:
        raise NotImplementedError


def _fingerprint(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class WeekArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    week_start: date

    @field_validator("week_start")
    @classmethod
    def _a_week(cls, day: date) -> date:
        # The limits of `api.inputs`: dates at the ends of the calendar overflow.
        if not 2000 <= day.year <= 2100:
            raise ValueError("the year must be between 2000 and 2100")
        require_week_start(day)
        return day


class PublishWeek(Kind[WeekArguments]):
    name = "publish_week"
    arguments = WeekArguments

    def describe(self, session: Session, person: Employee, arguments: WeekArguments) -> Description:
        require_manager(person)
        week = arguments.week_start
        roster = publication.week_copy(session, week)
        published = publication.get_publication(session, week)
        shifts = [shift for shift in roster if not shift["cancelled"]]
        positions = [position for shift in shifts for position in shift["positions"]]
        empty = sum(position["employee_id"] is None for position in positions)
        people = {position["employee_id"] for position in positions} - {None}
        waiting = sum(
            found.approval is None for found in shortfalls.week_shortfalls(session, person, week)
        )
        lines = [
            f"משמרות: {len(shifts)}. עמדות חסרות: {empty}. עובדים משובצים: {len(people)}.",
            "הסידור יוצג לעובדים לראשונה."
            if published is None
            else "השבוע כבר פורסם. פרסום נוסף ישמור גרסה חדשה.",
        ]
        if waiting:
            lines.append(f"עובדים מתחת לחוזה שעוד לא אושרו: {waiting}. עד שיאושרו הפרסום ייחסם.")
        dates = f"{week:%d.%m.%Y} – {week + timedelta(days=6):%d.%m.%Y}"
        return Description(
            title=f"פרסום סידור העבודה לשבוע {dates}",
            lines=tuple(lines),
            fingerprint=_fingerprint([roster, None if published is None else published.version]),
            subject=week.isoformat(),
        )

    def hold(self, session: Session, arguments: WeekArguments) -> None:
        # Also refuses while someone below their contract is not approved.
        shortfalls.require_all_approved(session, arguments.week_start)

    def run(self, session: Session, person: Employee, arguments: WeekArguments) -> None:
        publication.publish_week(session, person, arguments.week_start)


KINDS: dict[str, Kind[Any]] = {kind.name: kind for kind in (PublishWeek(),)}
