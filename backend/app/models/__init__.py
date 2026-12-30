"""Import every model so Alembic/SQLAlchemy metadata sees all 35+ tables."""
from .academic import Campus, DegreeProgramme, Department, Faculty, University
from .base import (AcademicStructure, ApplicationStatus, DegreeLevel, OpportunityStatus,
                   PublicationStatus, RoleName, Status, VerificationStatus)
from .opportunity import (Opportunity, OpportunityCategory, OpportunityEligibleDegreeLevel,
                          OpportunityEligibleDepartment, OpportunityEligibleProgramme,
                          OpportunityEligibleSemester, OpportunityEligibleUniversity,
                          OpportunityReviewHistory, Organization, OrganizationVerification,
                          opportunity_skills)
from .student_activity import (AIConversation, AIMessage, ApplicationStatusHistory, ApplicationTracker,
                               AuditLog, Notification, NotificationPreference, RecommendationFeedback,
                               RecommendationLog,
                               SavedOpportunity, SystemSetting)
from .user import (Interest, PasswordResetToken, Permission, Role, Skill, StudentProfile, User,
                   role_permissions, student_interests, student_skills)

__all__ = [n for n in dir() if not n.startswith("_")]
