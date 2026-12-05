"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.account import UserAccount
from app.models.assignment import NO_OVERLAP_CONSTRAINT, Assignment
from app.models.audit import AuditEntry
from app.models.availability import DayPreference, EmployeeConstraint
from app.models.calendar import Absence, CalendarEvent
from app.models.common import ApprovalStatus, JobRole, Platform
from app.models.employee import DriverLicense, Employee, PermissionRole
from app.models.jobs import Job, Notification
from app.models.limits import AddressAttempt, LoginAttempt, SignupDay
from app.models.priority import MAX_CERTIFIED_COUNT, PriorityKind, SchedulePriority
from app.models.publication import RosterPublication, RosterPublicationVersion
from app.models.push import PushSubscription
from app.models.schedule import Algorithm, ScheduleRun
from app.models.session import UserSession
from app.models.shift import (
    LEAD_POSITION,
    CancelledAssignment,
    JointMission,
    RosterSlot,
    ShiftDemand,
    ShiftVehicle,
)
from app.models.shift_type import ShiftType
from app.models.shortfall import ContractShortfallApproval
from app.models.site import MAX_SITE_MINUTES, Site
from app.models.submission import WeekDeadline, WeeklySubmission
from app.models.vehicle import Vehicle, VehicleKmUpdate, VehicleLicense

__all__ = [
    "PushSubscription",
    "Job",
    "Notification",
    "AddressAttempt",
    "LEAD_POSITION",
    "NO_OVERLAP_CONSTRAINT",
    "Absence",
    "Algorithm",
    "ApprovalStatus",
    "Assignment",
    "AuditEntry",
    "CancelledAssignment",
    "CalendarEvent",
    "ContractShortfallApproval",
    "DayPreference",
    "DriverLicense",
    "Employee",
    "EmployeeConstraint",
    "JobRole",
    "JointMission",
    "LoginAttempt",
    "MAX_CERTIFIED_COUNT",
    "MAX_SITE_MINUTES",
    "PermissionRole",
    "Platform",
    "PriorityKind",
    "RosterPublication",
    "RosterPublicationVersion",
    "RosterSlot",
    "SchedulePriority",
    "ScheduleRun",
    "ShiftDemand",
    "ShiftType",
    "ShiftVehicle",
    "SignupDay",
    "Site",
    "UserAccount",
    "UserSession",
    "Vehicle",
    "VehicleKmUpdate",
    "VehicleLicense",
    "WeekDeadline",
    "WeeklySubmission",
]
