"""A certification as requests and answers carry it."""

from pydantic import BaseModel, ConfigDict

from app.models import JobRole
from app.services.people.certifications import Grant

MAX_CERTIFICATIONS = 100


class CertificationIn(BaseModel):
    """Extra fields are ignored, so that a profile can be sent back as it was read."""

    tool_id: int
    job_role: JobRole


class CertificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tool_id: int
    tool_name: str
    job_role: JobRole


def grants(sent: list[CertificationIn]) -> frozenset[Grant]:
    return frozenset(Grant(entry.tool_id, entry.job_role) for entry in sent)
