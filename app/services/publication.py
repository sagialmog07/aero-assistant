"""Roster publication: marking a week's roster as visible to employees."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, RosterPublication
from app.services.permissions import require_manager


def publish_week(session: Session, manager: Employee, week_start: date) -> RosterPublication:
    """Mark a week's roster as published (upsert). Returns the record."""
    require_manager(manager)
    now = local_time.now()
    existing = session.scalar(
        select(RosterPublication).where(RosterPublication.week_start == week_start)
    )
    if existing is not None:
        existing.published_at = now
        existing.published_by_id = manager.id
        return existing
    pub = RosterPublication(
        week_start=week_start,
        published_at=now,
        published_by_id=manager.id,
    )
    session.add(pub)
    return pub


def get_publication(session: Session, week_start: date) -> RosterPublication | None:
    """Return the publication record for a week, or None if not yet published."""
    return session.scalar(
        select(RosterPublication).where(RosterPublication.week_start == week_start)
    )
