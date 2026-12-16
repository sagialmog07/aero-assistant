"""All database models. Importing this package registers every table on Base.metadata."""

from app.models.account import UserAccount
from app.models.agent import (
    ACTION_ARGUMENTS_LENGTH,
    ACTION_KIND_LENGTH,
    CLIENT_NAME_LENGTH,
    MAX_REDIRECTS,
    REDIRECT_LENGTH,
    STATE_LENGTH,
    AgentAction,
    AgentClient,
    AgentGrant,
    AgentRequest,
    AgentToken,
)
from app.models.aircraft import TAIL_NUMBER_LENGTH, Aircraft
from app.models.assignment import NO_OVERLAP_CONSTRAINT, OVERLAP_CONSTRAINTS, Assignment
from app.models.audit import AuditEntry
from app.models.availability import DayPreference, EmployeeConstraint
from app.models.calendar import Absence, CalendarEvent
from app.models.common import ApprovalStatus, JobRole, SequenceType
from app.models.draft import DRAFT_NAME_LENGTH, DRAFT_NOTE_LENGTH, RosterDraft
from app.models.employee import Certification, DriverLicense, Employee, PermissionRole
from app.models.jobs import Job, Notification
from app.models.limits import AddressAttempt, LoginAttempt, SignupDay
from app.models.login_record import LoginRecord
from app.models.office import (
    MAX_OFFICE_HEADCOUNT,
    OFFICE_NO_OVERLAP_CONSTRAINT,
    OFFICE_PROJECT_LENGTH,
    OFFICE_SHIFT_OVERLAP_CONSTRAINT,
    OfficeAssignment,
    OfficeDuty,
)
from app.models.priority import MAX_CERTIFIED_COUNT, PriorityKind, SchedulePriority
from app.models.publication import RosterPublication, RosterPublicationVersion
from app.models.push import PushSubscription
from app.models.schedule import Algorithm, ScheduleRun
from app.models.session import UserSession
from app.models.shift import (
    CANCEL_NOTE_LENGTH,
    LEAD_POSITION,
    PROJECT_NUMBER_LENGTH,
    SHIFT_NOTES_LENGTH,
    VEHICLE_NOTE_LENGTH,
    CancelledAssignment,
    JointMission,
    RosterSlot,
    ShiftDemand,
    ShiftVehicle,
)
from app.models.shift_type import ShiftType
from app.models.shortfall import ContractShortfallApproval
from app.models.site import MAX_SITE_MINUTES, Site
from app.models.sortie import MAX_SORTIE_HOURS, SORTIE_TEXT_LENGTH, Sortie
from app.models.submission import WeekDeadline, WeeklySubmission
from app.models.swap import SWAP_NOTE_LENGTH, SwapRequest, SwapVolunteer
from app.models.tool import TOOL_NAME_LENGTH, Tool
from app.models.vehicle import Vehicle, VehicleKmUpdate, VehicleLicense
from app.models.week_note import WEEK_NOTE_LENGTH, WeekNote

__all__ = [
    "SWAP_NOTE_LENGTH",
    "SwapRequest",
    "SwapVolunteer",
    "DRAFT_NAME_LENGTH",
    "DRAFT_NOTE_LENGTH",
    "RosterDraft",
    "CLIENT_NAME_LENGTH",
    "MAX_REDIRECTS",
    "REDIRECT_LENGTH",
    "STATE_LENGTH",
    "ACTION_ARGUMENTS_LENGTH",
    "ACTION_KIND_LENGTH",
    "AgentAction",
    "AgentClient",
    "AgentGrant",
    "AgentRequest",
    "AgentToken",
    "PushSubscription",
    "Job",
    "Notification",
    "AddressAttempt",
    "LEAD_POSITION",
    "NO_OVERLAP_CONSTRAINT",
    "Absence",
    "Aircraft",
    "OVERLAP_CONSTRAINTS",
    "OfficeAssignment",
    "OfficeDuty",
    "MAX_OFFICE_HEADCOUNT",
    "OFFICE_NO_OVERLAP_CONSTRAINT",
    "OFFICE_PROJECT_LENGTH",
    "OFFICE_SHIFT_OVERLAP_CONSTRAINT",
    "TAIL_NUMBER_LENGTH",
    "Algorithm",
    "ApprovalStatus",
    "Assignment",
    "AuditEntry",
    "CancelledAssignment",
    "CalendarEvent",
    "Certification",
    "ContractShortfallApproval",
    "DayPreference",
    "DriverLicense",
    "Employee",
    "EmployeeConstraint",
    "JobRole",
    "JointMission",
    "LoginAttempt",
    "LoginRecord",
    "MAX_CERTIFIED_COUNT",
    "MAX_SITE_MINUTES",
    "PROJECT_NUMBER_LENGTH",
    "PermissionRole",
    "PriorityKind",
    "RosterPublication",
    "RosterPublicationVersion",
    "RosterSlot",
    "SHIFT_NOTES_LENGTH",
    "CANCEL_NOTE_LENGTH",
    "SchedulePriority",
    "ScheduleRun",
    "SequenceType",
    "ShiftDemand",
    "ShiftType",
    "ShiftVehicle",
    "SignupDay",
    "Site",
    "Sortie",
    "SORTIE_TEXT_LENGTH",
    "MAX_SORTIE_HOURS",
    "TOOL_NAME_LENGTH",
    "Tool",
    "UserAccount",
    "VEHICLE_NOTE_LENGTH",
    "UserSession",
    "Vehicle",
    "VehicleKmUpdate",
    "VehicleLicense",
    "WeekDeadline",
    "WeekNote",
    "WEEK_NOTE_LENGTH",
    "WeeklySubmission",
]
