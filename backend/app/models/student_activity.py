"""Saved items, application tracking, notifications, AI chat, recommendation logs, audit, settings."""
from ..extensions import db
from .base import DateTime6, ApplicationStatus, TimestampMixin, utcnow


class SavedOpportunity(db.Model):
    __tablename__ = "saved_opportunities"
    __table_args__ = (db.UniqueConstraint("user_id", "opportunity_id", name="uq_saved_user_opp"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False)
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)
    opportunity = db.relationship("Opportunity")


class ApplicationTracker(db.Model, TimestampMixin):
    __tablename__ = "application_trackers"
    __table_args__ = (db.UniqueConstraint("user_id", "opportunity_id", name="uq_tracker_user_opp"),
                      db.CheckConstraint("status IN ('" + "', '".join(ApplicationStatus.ALL) + "')", name="ck_tracker_status"))
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(25), nullable=False, default=ApplicationStatus.INTERESTED, index=True)
    notes = db.Column(db.Text)
    applied_on = db.Column(db.Date)
    personal_deadline = db.Column(db.Date)
    opportunity = db.relationship("Opportunity")
    history = db.relationship("ApplicationStatusHistory", cascade="all, delete-orphan",
                              order_by=lambda: (ApplicationStatusHistory.created_at, ApplicationStatusHistory.id))  # id breaks same-second ties (MySQL DATETIME has no fractions)

    def to_dict(self):
        return {"id": self.id, "opportunity_id": self.opportunity_id, "status": self.status,
                "notes": self.notes,
                "applied_on": self.applied_on.isoformat() if self.applied_on else None,
                "personal_deadline": self.personal_deadline.isoformat() if self.personal_deadline else None,
                "opportunity": self.opportunity.to_dict() if self.opportunity else None,
                "updated_at": self.updated_at.isoformat() if self.updated_at else None}


class ApplicationStatusHistory(db.Model):
    __tablename__ = "application_status_history"
    __table_args__ = (
        db.CheckConstraint("to_status IN ('" + "', '".join(ApplicationStatus.ALL) + "')", name="ck_apphist_to_status"),
        db.CheckConstraint("from_status IS NULL OR from_status IN ('" + "', '".join(ApplicationStatus.ALL) + "')",
                           name="ck_apphist_from_status"))
    id = db.Column(db.Integer, primary_key=True)
    tracker_id = db.Column(db.Integer, db.ForeignKey("application_trackers.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status = db.Column(db.String(25))
    to_status = db.Column(db.String(25), nullable=False)
    note = db.Column(db.Text)
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)

    def to_dict(self):
        return {"from_status": self.from_status, "to_status": self.to_status, "note": self.note,
                "created_at": self.created_at.isoformat()}


class Notification(db.Model):
    """One in-app notification.

    ``message_key`` + ``params`` are the source of truth for the text: it is rendered in the *reader's* language
    when read (``services.notification_messages``). ``title``/``body`` hold the English rendering made at creation,
    which is also what legacy rows (no ``message_key``) display.
    """
    __tablename__ = "notifications"
    # dedupe_key prevents duplicate notifications for the same user + event
    __table_args__ = (db.UniqueConstraint("user_id", "dedupe_key", name="uq_notification_dedupe"),
                      db.Index("ix_notif_user_read", "user_id", "is_read"),
                      db.Index("ix_notif_user_created", "user_id", "created_at"))
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type = db.Column(db.String(40), nullable=False)
    category = db.Column(db.String(30), nullable=False, default="general", server_default="general")
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text)
    message_key = db.Column(db.String(60))
    params = db.Column(db.JSON)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"))
    dedupe_key = db.Column(db.String(120), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    read_at = db.Column(DateTime6)
    emailed_at = db.Column(DateTime6)
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)


class NotificationPreference(db.Model):
    """Per-user switches. A missing row means "all defaults" (everything on, reminders 7/3/1 days before)."""
    __tablename__ = "notification_preferences"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    application_updates = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    deadline_reminders = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    saved_opportunity_updates = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    review_updates = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    reminder_days = db.Column(db.String(40), nullable=False, default="7,3,1", server_default="7,3,1")
    updated_at = db.Column(DateTime6, nullable=False, default=utcnow, onupdate=utcnow)


class AIConversation(db.Model, TimestampMixin):
    __tablename__ = "ai_conversations"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False, default="New conversation")
    language = db.Column(db.String(5), nullable=False, default="en")
    messages = db.relationship("AIMessage", cascade="all, delete-orphan", order_by="AIMessage.id")

    def to_dict(self, with_messages=False):
        d = {"id": self.id, "title": self.title, "language": self.language,
             "created_at": self.created_at.isoformat(), "updated_at": self.updated_at.isoformat()}
        if with_messages:
            d["messages"] = [m.to_dict() for m in self.messages]
        return d


class AIMessage(db.Model):
    __tablename__ = "ai_messages"
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = db.Column(db.String(12), nullable=False)  # user|assistant
    content = db.Column(db.Text, nullable=False)
    sources = db.Column(db.JSON, nullable=True)  # [{opportunity_id, title}] the answer was grounded in
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)

    def to_dict(self):
        return {"id": self.id, "role": self.role, "content": self.content,
                "created_at": self.created_at.isoformat()}


class RecommendationLog(db.Model):
    __tablename__ = "recommendation_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    university_id = db.Column(db.Integer, db.ForeignKey("universities.id", ondelete="SET NULL"), index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="SET NULL"))
    mode = db.Column(db.String(30), nullable=False, default="personalized")
    candidates = db.Column(db.Integer, nullable=False, default=0)
    returned = db.Column(db.Integer, nullable=False, default=0)
    processing_ms = db.Column(db.Float)
    success = db.Column(db.Boolean, nullable=False, default=True)
    error = db.Column(db.String(500))
    results_json = db.Column(db.JSON)  # [{opportunity_id, score, eligibility, category}]
    created_at = db.Column(DateTime6, nullable=False, default=utcnow, index=True)


class RecommendationFeedback(db.Model):
    __tablename__ = "recommendation_feedback"
    __table_args__ = (db.UniqueConstraint("user_id", "opportunity_id", name="uq_feedback_user_opp"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=False)
    useful = db.Column(db.Boolean, nullable=False)
    comment = db.Column(db.String(500))
    created_at = db.Column(DateTime6, nullable=False, default=utcnow)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(60))
    entity_id = db.Column(db.Integer)
    detail = db.Column(db.JSON)
    ip_address = db.Column(db.String(45))
    created_at = db.Column(DateTime6, nullable=False, default=utcnow, index=True)

    def to_dict(self):
        return {"id": self.id, "actor_id": self.actor_id, "action": self.action,
                "entity_type": self.entity_type, "entity_id": self.entity_id, "detail": self.detail,
                "ip_address": self.ip_address, "created_at": self.created_at.isoformat()}


class SystemSetting(db.Model):
    __tablename__ = "system_settings"
    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.JSON)
    description = db.Column(db.String(255))
    updated_at = db.Column(DateTime6, nullable=False, default=utcnow, onupdate=utcnow)
