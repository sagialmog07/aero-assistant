"""What an agent may ask to do that waits for its person's approval (D22): for each kind,
the words the person reads and the service call that runs if they approve.

The words are built here from the data as it is now. Nothing the agent wrote is in them.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models import Employee
from app.services.agent_kind import Description, Kind, WeekArguments, fingerprint
from app.services.agent_people_kinds import PEOPLE_KINDS
from app.services.agent_planning_kinds import PLANNING_KINDS
from app.services.agent_record_kinds import RECORD_KINDS
from app.services.agent_shift_kinds import SHIFT_KINDS
from app.services.people.permissions import require_manager
from app.services.planning import publication, shortfalls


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
            fingerprint=fingerprint([roster, None if published is None else published.version]),
            subject=week.isoformat(),
        )

    def hold(self, session: Session, arguments: WeekArguments) -> None:
        # Also refuses while someone below their contract is not approved.
        shortfalls.require_all_approved(session, arguments.week_start)

    def run(self, session: Session, person: Employee, arguments: WeekArguments) -> None:
        publication.publish_week(session, person, arguments.week_start)


KINDS: dict[str, Kind[Any]] = {
    kind.name: kind
    for kind in (PublishWeek(), *PLANNING_KINDS, *RECORD_KINDS, *PEOPLE_KINDS, *SHIFT_KINDS)
}
