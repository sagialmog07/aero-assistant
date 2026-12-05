"""Types shared by several models."""

from enum import StrEnum

from sqlalchemy import Enum


class Platform(StrEnum):
    P2C = "2c"
    P3B = "3b"


class SequenceType(StrEnum):
    """What a shift's sequence is: flying, or on the ground."""

    AIR = "air"
    GROUND = "ground"


class ApprovalStatus(StrEnum):
    """For requests that a general manager decides, such as a km update or an absence."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class JobRole(StrEnum):
    OPERATOR = "operator"
    TECHNICIAN = "technician"


def text_enum(enum_class: type[StrEnum], name: str) -> Enum:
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
