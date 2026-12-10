"""For tests that publish: tick everyone below their contract first."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Employee
from app.services.planning import shortfalls


def approve_all(session: Session, boss: Employee, week_start: date) -> None:
    for entry in shortfalls.week_shortfalls(session, boss, week_start):
        shortfalls.approve(
            session,
            boss,
            week_start,
            entry.employee.id,
            contract=entry.contract,
            assignment_ids=entry.assignment_ids,
        )


def approve_all_through_the_api(office: TestClient, week_start: object) -> None:
    """The same, for a test that works with a logged-in manager."""
    url = f"/weeks/{week_start}/shortfalls"
    for entry in office.get(url).json()["people"]:
        seen = {"contract": entry["contract"], "assignment_ids": entry["assignment_ids"]}
        response = office.put(f"{url}/{entry['person']['employee_id']}/approval", json=seen)
        assert response.status_code == 204, response.json()
