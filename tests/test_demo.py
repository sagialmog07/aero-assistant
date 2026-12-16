"""Made-up demonstration data: whole, by the rules, and never on a database with people."""

from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import func, make_url, select
from sqlalchemy.orm import Session

from app import cli, demo
from app.config import get_settings
from app.models import Employee, RosterPublication
from app.services.people import auth
from app.services.planning import recap, scheduling
from tests.test_users_api import new_user

PASSWORD = "Demo-Password-1"
# The set_now fixture's Monday: this week begins on 27 December.
THIS_WEEK, NEXT_WEEK = date(2026, 12, 27), date(2027, 1, 3)


@pytest.fixture(autouse=True)
def clock(set_now: Any) -> None:
    pass


def test_an_empty_database_gets_people_and_two_weeks(session: Session) -> None:
    created = demo.create(session, PASSWORD)
    session.commit()

    assert (created.published_week, created.open_week) == (THIS_WEEK, NEXT_WEEK)
    assert session.scalar(select(func.count()).select_from(Employee)) == len(demo.PEOPLE) + 1
    assert created.finished_weeks == (THIS_WEEK - timedelta(days=14), THIS_WEEK - timedelta(days=7))
    published = {row.week_start for row in session.scalars(select(RosterPublication))}
    assert published == {*created.finished_weeks, THIS_WEEK}
    # Everyone can log in with the one password, and nobody is asked to change it.
    for username in created.usernames:
        account, _ = auth.login(session, username, PASSWORD)
        assert not account.must_change_password
    assert all("@example.com" in person.work_email for person in session.scalars(select(Employee)))


def test_both_finished_weeks_have_a_full_recap(session: Session) -> None:
    created = demo.create(session, PASSWORD)
    session.commit()
    boss = session.scalars(select(Employee).where(Employee.first_name == "רכזת")).one()

    for week in created.finished_weeks:
        week_recap = recap.week_recap(session, boss, week)

        assert week_recap.shifts_out > 0
        assert sum(s.value for s in week_recap.flight_minutes_by_platform) > 0
        assert len(week_recap.cancelled) == 1
        assert len(week_recap.scrambles) == 1
        assert len(week_recap.lodging) == 3
        assert week_recap.top_flight_hours and week_recap.top_takeoffs
        # Office posts, one of them with fewer people than it asks for, and some filled.
        assert len(week_recap.office) == 3
        assert any(len(duty.people) < duty.headcount for duty in week_recap.office)
        assert any(duty.people for duty in week_recap.office)


def test_the_open_week_can_be_planned(session: Session) -> None:
    demo.create(session, PASSWORD)
    session.commit()
    boss = session.scalars(select(Employee).where(Employee.first_name == "רכזת")).one()

    outcome = scheduling.run_week(session, boss, NEXT_WEEK, seed=1)

    assert outcome.run.filled_count > 0
    assert [person.first_name for person in outcome.not_submitted] == ["יובל"]


def test_a_database_with_people_is_left_alone(session: Session) -> None:
    new_user(session, "someone")

    with pytest.raises(demo.NotEmptyError):
        demo.create(session, PASSWORD)


def test_the_command_asks_for_the_database_name(
    session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt: "some-other-database")

    assert cli.main(["demo-data"]) == 1

    assert session.scalar(select(func.count()).select_from(Employee)) == 0


def test_the_command_fills_once_with_the_typed_password(
    session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    database = make_url(get_settings().database_url).database
    monkeypatch.setattr("builtins.input", lambda prompt: database)
    monkeypatch.setattr("app.cli.getpass", lambda prompt: PASSWORD)

    assert cli.main(["demo-data"]) == 0
    assert cli.main(["demo-data"]) == 1  # not twice

    assert PASSWORD not in capsys.readouterr().out
    account, _ = auth.login(session, "worker1", PASSWORD)
    assert account.employee_id is not None


def test_the_command_refuses_a_weak_password(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = make_url(get_settings().database_url).database
    monkeypatch.setattr("builtins.input", lambda prompt: database)
    monkeypatch.setattr("app.cli.getpass", lambda prompt: "short")

    assert cli.main(["demo-data"]) == 1

    assert session.scalar(select(func.count()).select_from(Employee)) == 0
