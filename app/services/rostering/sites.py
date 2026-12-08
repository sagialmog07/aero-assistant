"""Rules for sites: the places the department works from. Managers only.

Functions flush but do not commit: the caller decides.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import Employee, ShiftDemand, Site
from app.services import audit
from app.services.people.permissions import require_manager


class RetiredSiteError(Exception):
    """A retired site cannot be chosen for a shift."""


@dataclass(frozen=True)
class Details:
    name: str
    to_takeoff_minutes: int
    flight_minutes: int
    to_end_minutes: int


@dataclass(frozen=True)
class Times:
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime


def default_times(
    site: Site,
    report_at: datetime,
    *,
    takeoff_at: datetime | None = None,
    landing_at: datetime | None = None,
    end_at: datetime | None = None,
) -> Times:
    """A shift's times from the site's durations. A time that is given is kept, and the
    ones after it are counted from it, so a late takeoff moves the landing and the end.
    """

    def after(moment: datetime, minutes: int) -> datetime:
        # Counted in UTC: on the night the clock changes, local arithmetic would be off.
        return moment.astimezone(UTC) + timedelta(minutes=minutes)

    takeoff = takeoff_at or after(report_at, site.to_takeoff_minutes)
    landing = landing_at or after(takeoff, site.flight_minutes)
    return Times(takeoff, landing, end_at or after(landing, site.to_end_minutes))


def list_sites(session: Session, manager: Employee, *, retired: bool = False) -> list[Site]:
    require_manager(manager)
    is_retired = Site.retired_at.is_not(None) if retired else Site.retired_at.is_(None)
    return list(session.scalars(select(Site).where(is_retired).order_by(Site.name, Site.id)))


def create_site(session: Session, manager: Employee, details: Details) -> Site:
    require_manager(manager)
    site = Site(**asdict(details) | {"name": details.name.strip()})
    session.add(site)
    session.flush()
    _record(session, audit.Action.SITE_CREATED, manager, site, after=_values(site))
    return site


def update_site(
    session: Session, manager: Employee, site: Site, details: Details, *, version: int
) -> None:
    """Change a site. A new name follows to coming shifts. New durations do not: shifts
    that exist keep their times.
    """
    require_manager(manager)
    _lock(session, site, version)
    before = _values(site)
    renamed = site.name != details.name.strip()
    for field, value in asdict(details).items():
        setattr(site, field, value)
    site.name = details.name.strip()
    session.flush()
    if renamed:
        for shift in _coming_shifts(session, site):
            shift.location = site.name
        session.flush()
    if _values(site) != before:
        _record(
            session, audit.Action.SITE_CHANGED, manager, site, before=before, after=_values(site)
        )


def retire(session: Session, manager: Employee, site: Site, *, version: int) -> None:
    """For a site no longer used. Shifts that have it keep it."""
    require_manager(manager)
    _lock(session, site, version)
    if site.retired_at is not None:
        return
    site.retired_at = local_time.now()
    site.retired_by_id = manager.id
    session.flush()
    _record(session, audit.Action.SITE_RETIRED, manager, site)


def restore(session: Session, manager: Employee, site: Site, *, version: int) -> None:
    require_manager(manager)
    _lock(session, site, version)
    if site.retired_at is None:
        return
    site.retired_at = None
    site.retired_by_id = None
    session.flush()
    _record(session, audit.Action.SITE_RESTORED, manager, site)


def lock_for_use(session: Session, site: Site) -> None:
    """Read the site again under a shared lock, before putting it on a shift.

    A rename or retirement happening at this moment either finishes first and is seen
    here, or waits and then covers this shift too. Take this lock before any shift lock.
    """
    session.refresh(site, with_for_update={"read": True})


def require_in_use(session: Session, site: Site) -> None:
    lock_for_use(session, site)
    if site.retired_at is not None:
        raise RetiredSiteError


def _lock(session: Session, site: Site, version: int) -> None:
    session.refresh(site, with_for_update={"key_share": True})
    if site.version != version:
        raise StaleDataError("the site was changed since it was read")


def _coming_shifts(session: Session, site: Site) -> list[ShiftDemand]:
    """Locked in id order, like every other change to several shifts."""
    query = (
        select(ShiftDemand)
        .where(
            ShiftDemand.site_id == site.id,
            ShiftDemand.report_at > local_time.now(),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list(session.scalars(query))


def _values(site: Site) -> dict[str, object]:
    return {
        "name": site.name,
        "to_takeoff_minutes": site.to_takeoff_minutes,
        "flight_minutes": site.flight_minutes,
        "to_end_minutes": site.to_end_minutes,
    }


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    site: Site,
    *,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.SITE,
        subject_id=site.id,
        subject_name=site.name,
        before=before,
        after=after,
    )
