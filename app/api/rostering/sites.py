"""Sites and their default times: the manager's sidebar screen. General managers only."""

from typing import Self

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.models import MAX_SITE_MINUTES, Site
from app.services.rostering import sites

router = APIRouter(tags=["managers"])

# The name is copied into a shift's location, so it has the same limit.
NAME_LENGTH = 100


class SiteFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=NAME_LENGTH)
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


class SiteOut(BaseModel):
    id: int
    version: int
    name: str
    to_takeoff_minutes: int
    flight_minutes: int
    to_end_minutes: int
    retired: bool


def _out(site: Site) -> SiteOut:
    return SiteOut(
        id=site.id,
        version=site.version,
        name=site.name,
        to_takeoff_minutes=site.to_takeoff_minutes,
        flight_minutes=site.flight_minutes,
        to_end_minutes=site.to_end_minutes,
        retired=site.retired_at is not None,
    )


def _find(database: Session, site_id: int) -> Site:
    site = database.get(Site, site_id)
    if site is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return site


def _name_taken(error: IntegrityError) -> ApiError:
    if "uq_site_name_lower_in_use" in str(error.orig):
        return ApiError(status.HTTP_409_CONFLICT, "site_name_taken")
    raise error


def _details(body: SiteFields) -> sites.Details:
    return sites.Details(**body.model_dump(exclude={"version"}))


@router.get("/sites")
def list_sites(
    login: ManagerLogin, database: DatabaseSession, retired: bool = False
) -> list[SiteOut]:
    """Sorted by name. Few enough that no paging is needed."""
    return [_out(site) for site in sites.list_sites(database, login.employee, retired=retired)]


@router.post("/sites", status_code=status.HTTP_201_CREATED)
def create_site(body: SiteFields, login: ManagerLogin, database: DatabaseSession) -> SiteOut:
    try:
        site = sites.create_site(database, login.employee, _details(body))
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(site)
    database.commit()
    return result


@router.put("/sites/{site_id}")
def change_site(
    site_id: int, body: ChangedSite, login: ManagerLogin, database: DatabaseSession
) -> SiteOut:
    site = _find(database, site_id)
    try:
        sites.update_site(database, login.employee, site, _details(body), version=body.version)
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(site)
    database.commit()
    return result


@router.post("/sites/{site_id}/retire")
def retire_site(
    site_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> SiteOut:
    site = _find(database, site_id)
    sites.retire(database, login.employee, site, version=version)
    result = _out(site)
    database.commit()
    return result


@router.post("/sites/{site_id}/restore")
def restore_site(
    site_id: int, version: int, login: ManagerLogin, database: DatabaseSession
) -> SiteOut:
    site = _find(database, site_id)
    try:
        sites.restore(database, login.employee, site, version=version)
    except IntegrityError as error:
        raise _name_taken(error) from None
    result = _out(site)
    database.commit()
    return result
