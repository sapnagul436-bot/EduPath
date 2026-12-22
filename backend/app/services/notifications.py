"""Minimal notification writer (Phase 12 extends this). Idempotent per (user, dedupe_key)."""
from ..extensions import db
from ..models import Notification


def notify(user_id, type_, title, body=None, opportunity_id=None, dedupe_key=None) -> bool:
    """Add a notification unless one with the same dedupe key exists. Caller commits."""
    key = dedupe_key or f"{type_}:{opportunity_id}"
    exists = db.session.query(Notification.id).filter_by(user_id=user_id, dedupe_key=key).first()
    if exists:
        return False
    db.session.add(Notification(user_id=user_id, type=type_, title=title, body=body,
                                opportunity_id=opportunity_id, dedupe_key=key))
    return True
