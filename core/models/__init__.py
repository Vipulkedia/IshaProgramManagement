"""Domain models, grouped by area. See docs/schema.md for the design and CONTEXT.md for the vocabulary."""

from .access import Login
from .autoplan import CalendarDay, CentreChangeRequest, PlanMonth, PlanSeen
from .briefing import BriefRecipient
from .feedback import Feedback
from .catalog import (
    JobKind,
    ProgramCategory,
    ProgramType,
    SessionTemplate,
    SlotTemplate,
    SupportJobTemplate,
)
from .notifications import (
    ChatAccount,
    DailyTally,
    HandMessage,
    MessageTemplate,
    Notification,
    RegionSetting,
    SettingChange,
    Setting,
)
from .people import (
    BlackoutDate,
    CentreCoordinator,
    Language,
    Person,
    Teacher,
    TeacherNote,
    TeacherTraining,
    Training,
    Volunteer,
)
from .places import Centre, Facility, Region, Venue
from .process import (
    ProcessStage,
    ProgramStageStatus,
    StageDeadlineRule,
    StageOwner,
    create_stage_statuses,
    refresh_stage_due_dates,
)
from .programs import (
    Program,
    ProgramCoordinator,
    ProgramRegistration,
    Session,
    SessionAttendance,
    SupportJob,
    TeacherSlot,
)
from .workflow import Assignment, Invitation, ProgramOptOut, ShortlistEntry, StaffingEvent

__all__ = [
    "Assignment",
    "BlackoutDate",
    "BriefRecipient",
    "CalendarDay",
    "CentreChangeRequest",
    "Centre",
    "CentreCoordinator",
    "ChatAccount",
    "DailyTally",
    "Facility",
    "Feedback",
    "HandMessage",
    "Invitation",
    "ProgramOptOut",
    "JobKind",
    "Language",
    "Login",
    "MessageTemplate",
    "Notification",
    "Person",
    "PlanMonth",
    "PlanSeen",
    "ProcessStage",
    "Program",
    "ProgramCategory",
    "ProgramCoordinator",
    "ProgramRegistration",
    "ProgramStageStatus",
    "ProgramType",
    "Region",
    "RegionSetting",
    "SettingChange",
    "Session",
    "SessionTemplate",
    "SessionAttendance",
    "Setting",
    "ShortlistEntry",
    "SlotTemplate",
    "StaffingEvent",
    "StageDeadlineRule",
    "StageOwner",
    "SupportJob",
    "SupportJobTemplate",
    "Teacher",
    "TeacherNote",
    "TeacherSlot",
    "TeacherTraining",
    "Training",
    "Venue",
    "Volunteer",
    "create_stage_statuses",
    "refresh_stage_due_dates",
]
