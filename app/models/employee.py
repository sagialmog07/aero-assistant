from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, Index, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PermissionRole(StrEnum):
    MANAGER = "manager"
    EMPLOYEE = "employee"


class DriverLicense(StrEnum):
    REGULAR = "regular"
    C1 = "c1"
    NONE = "none"


def _text_enum(enum_class: type[StrEnum], name: str) -> Enum:
    """Store an enum as text guarded by a CHECK constraint.

    A native Postgres enum type is harder to change in a later migration.
    """
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        # Store the values ("manager"), not the Python member names ("MANAGER").
        values_callable=lambda members: [member.value for member in members],
    )


def _flag() -> Mapped[bool]:
    return mapped_column(default=False, server_default=false())


def _requires(flag: str, role: str) -> CheckConstraint:
    """A row may set `flag` only if it also holds the job role."""
    return CheckConstraint(f"NOT {flag} OR {role}", name=f"{flag}_needs_{role}")


class Employee(Base):
    """A person in the department, with job roles and certifications.

    A person can be both an operator and a technician, so each role is its own flag.
    The certifications are a short fixed list, so they are flags too. This lets plain
    CHECK constraints guarantee that nobody holds a certification for a role they do
    not have. The cost: adding a new platform needs a migration.
    """

    __tablename__ = "employee"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str]
    last_name: Mapped[str]
    work_email: Mapped[str] = mapped_column()
    permission_role: Mapped[PermissionRole] = mapped_column(
        _text_enum(PermissionRole, "permission_role")
    )
    driver_license: Mapped[DriverLicense] = mapped_column(
        _text_enum(DriverLicense, "driver_license")
    )
    # Contract type: how many shifts per week the employee is expected to work.
    shifts_per_week: Mapped[int]

    # Job roles. A manager may have neither.
    is_operator: Mapped[bool] = _flag()
    is_technician: Mapped[bool] = _flag()

    # Platform certifications, separate per job role.
    operator_2c: Mapped[bool] = _flag()
    operator_3b: Mapped[bool] = _flag()
    technician_2c: Mapped[bool] = _flag()
    technician_3b: Mapped[bool] = _flag()

    # Lead roles: מנהל משמרת (operators) and מוביל טכני (technicians).
    is_shift_manager: Mapped[bool] = _flag()
    is_technical_lead: Mapped[bool] = _flag()

    # Optimistic locking: SQLAlchemy raises the number on each update, and an update
    # based on an older number fails instead of overwriting someone else's change.
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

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
        _requires("operator_2c", "is_operator"),
        _requires("operator_3b", "is_operator"),
        _requires("is_shift_manager", "is_operator"),
        _requires("technician_2c", "is_technician"),
        _requires("technician_3b", "is_technician"),
        _requires("is_technical_lead", "is_technician"),
    )
