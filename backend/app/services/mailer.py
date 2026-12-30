"""Minimal SMTP mailer. When MAIL_ENABLED is false the message is only logged (never the token in production)."""
import logging
import smtplib
from email.message import EmailMessage

from flask import current_app

log = logging.getLogger(__name__)


def send_email(to: str, subject: str, body: str) -> bool:
    cfg = current_app.config
    if not cfg.get("MAIL_ENABLED") or not cfg.get("MAIL_SERVER"):
        log.info("Email disabled; would send to=%s subject=%s", to, subject)
        if cfg.get("DEBUG") or cfg.get("TESTING"):
            log.debug("Email body (dev only): %s", body)
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"], to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=10) as s:
            if cfg.get("MAIL_USE_TLS"):
                s.starttls()
            if cfg.get("MAIL_USERNAME"):
                s.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            s.send_message(msg)
        return True
    except Exception:  # never leak SMTP details to the client
        log.exception("Failed to send email to %s", to)
        return False
