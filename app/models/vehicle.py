from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import ApprovalStatus, text_enum


class VehicleLicense(StrEnum):
    """The license needed to drive a vehicle. Unlike a person's license, never "none"."""

    REGULAR = "regular"
    C1 = "c1"


class Vehicle(Base):
    """A department vehicle. Its kilometers live in `VehicleKmUpdate`, not here."""

    __tablename__ = "vehicle"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    plate_number: Mapped[str] = mapped_column()
    license_required: Mapped[VehicleLicense] = mapped_column(
        text_enum(VehicleLicense, "license_required")
    )
    # Set when the vehicle leaves the department. A retired vehicle cannot be put on a
    # shift, and stays on the shifts it already served. Cleared if it comes back.
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint(
            "(retired_at IS NULL) = (retired_by_id IS NULL)",
            name="retirement_records_who_and_when",
        ),
        Index("uq_vehicle_plate_number_lower", func.lower(plate_number), unique=True),
        CheckConstraint("trim(name) <> ''", name="name_not_blank"),
        CheckConstraint("trim(plate_number) <> ''", name="plate_number_not_blank"),
    )


class VehicleKmUpdate(Base):
    """One reported kilometer reading, and the manager's decision about it.

    The vehicle's current reading is the approved row that was reported last. Storing it only
    here means it can never disagree with its own history.
    """

    __tablename__ = "vehicle_km_update"

    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicle.id"), index=True)
    km: Mapped[int]
    submitted_by_id: Mapped[int] = mapped_column(ForeignKey("employee.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ApprovalStatus] = mapped_column(text_enum(ApprovalStatus, "status"))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("employee.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stops two managers from deciding the same update at the same moment.
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}

    __table_args__ = (
        CheckConstraint("km >= 0", name="km_not_negative"),
        # A pending update has no decision; any other status records who and when.
        CheckConstraint(
            "(status = 'pending' AND decided_by_id IS NULL AND decided_at IS NULL) OR "
            "(status <> 'pending' AND decided_by_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_matches_status",
        ),
    )
