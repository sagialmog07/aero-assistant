from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, false, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import JobRole, Platform, text_enum
from app.models.tool import Tool


class PermissionRole(StrEnum):
    MANAGER = "manager"
    EMPLOYEE = "employee"


class DriverLicense(StrEnum):
    REGULAR = "regular"
    C1 = "c1"
    NONE = "none"


def _flag() -> Mapped[bool]:
    return mapped_column(default=False, server_default=false())


def _requires(flag: str, role: str) -> CheckConstraint:
    """A row may set `flag` only if it also holds the job role."""
    return CheckConstraint(f"NOT {flag} OR {role}", name=f"{flag}_needs_{role}")


class Certification(Base):
    """That a person may fly one tool in one job role.

    Only for a job role the person holds. Database triggers (see the migration) keep it
    so, since a CHECK cannot look at the employee's row.
    """

    __tablename__ = "certification"

    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employee.id", ondelete="CASCADE"), primary_key=True
    )
    tool_id: Mapped[int] = mapped_column(ForeignKey("tool.id"), primary_key=True)
    job_role: Mapped[JobRole] = mapped_column(text_enum(JobRole, "job_role"), primary_key=True)

    tool: Mapped[Tool] = relationship(lazy="joined")

    @property
    def tool_name(self) -> str:
        return self.tool.name


class Employee(Base):
    """A person in the department, with job roles and certifications.

    A person can be both an operator and a technician, so each role is its own flag.
    Certifications are rows, one per tool and job role, since managers add tools.
    """

    __tablename__ = "employee"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str]
    last_name: Mapped[str]
    work_email: Mapped[str] = mapped_column()
    permission_role: Mapped[PermissionRole] = mapped_column(
        text_enum(PermissionRole, "permission_role")
    )
    driver_license: Mapped[DriverLicense] = mapped_column(
        text_enum(DriverLicense, "driver_license")
    )
    # Contract type: how many shifts per week the employee is expected to work.
    shifts_per_week: Mapped[int]

    # Job roles. A manager may have neither.
    is_operator: Mapped[bool] = _flag()
    is_technician: Mapped[bool] = _flag()

    # Lead roles: מנהל משמרת (operators) and מוביל טכני (technicians).
    is_shift_manager: Mapped[bool] = _flag()
    is_technical_lead: Mapped[bool] = _flag()

    # Set when the person leaves. A deactivated employee cannot log in or be scheduled,
    # and stays in past rosters. Cleared if they come back.
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deactivated_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))

    # Optimistic locking: SQLAlchemy raises the number on each update, and an update
    # based on an older number fails instead of overwriting someone else's change.
    version: Mapped[int] = mapped_column()

    # Loaded with the person: whoever reads one asks what they may fly.
    certifications: Mapped[list[Certification]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by="(Certification.job_role, Certification.tool_id)",
    )

    __mapper_args__ = {"version_id_col": version}

    # Until shifts name a tool instead of a platform, the scheduling rules ask in these
    # terms.

    @property
    def operator_2c(self) -> bool:
        return self._certified(JobRole.OPERATOR, Platform.P2C)

    @property
    def operator_3b(self) -> bool:
        return self._certified(JobRole.OPERATOR, Platform.P3B)

    @property
    def technician_2c(self) -> bool:
        return self._certified(JobRole.TECHNICIAN, Platform.P2C)

    @property
    def technician_3b(self) -> bool:
        return self._certified(JobRole.TECHNICIAN, Platform.P3B)

    def _certified(self, role: JobRole, platform: Platform) -> bool:
        return any(
            c.job_role == role and c.tool.legacy_platform == platform for c in self.certifications
        )

    __table_args__ = (
        # Emails differing only in upper or lower case are the same address.
        Index("uq_employee_work_email_lower", func.lower(work_email), unique=True),
        CheckConstraint("trim(first_name) <> ''", name="first_name_not_blank"),
        CheckConstraint("trim(last_name) <> ''", name="last_name_not_blank"),
        CheckConstraint("trim(work_email) <> ''", name="work_email_not_blank"),
        CheckConstraint("shifts_per_week >= 0", name="shifts_per_week_not_negative"),
        CheckConstraint(
            "permission_role = 'manager' OR is_operator OR is_technician",
            name="employee_has_job_role",
        ),
        _requires("is_shift_manager", "is_operator"),
        _requires("is_technical_lead", "is_technician"),
        CheckConstraint(
            "(deactivated_at IS NULL) = (deactivated_by_id IS NULL)",
            name="deactivation_records_who_and_when",
        ),
        CheckConstraint("deactivated_by_id <> id", name="cannot_deactivate_self"),
    )
