"""English and Urdu notification text, rendered from ``(message_key, params)`` in the *reader's* language.

Rules for wording (tested):
* Application-tracker messages describe the student's own record. They never say an application was "submitted",
  "received", "accepted by" or "rejected by" anyone: EduPath has no integration with organizations and cannot know.
* Opportunity titles and reviewer notes are user content and are inserted as given (never translated or altered).
"""
from __future__ import annotations

from datetime import date

LANGS = ("en", "ur")

STATUS_LABELS = {  # (en, ur): what the *student reports*
    "interested": ("Interested", "دلچسپی ہے"),
    "planning_to_apply": ("Planning to apply", "درخواست دینے کا ارادہ"),
    "applied": ("Applied (self-reported)", "درخواست دے دی (آپ کی اطلاع کے مطابق)"),
    "under_review": ("Under review (self-reported)", "زیرِ جائزہ (آپ کی اطلاع کے مطابق)"),
    "accepted": ("Accepted (self-reported)", "منظور (آپ کی اطلاع کے مطابق)"),
    "rejected": ("Not selected (self-reported)", "منتخب نہیں ہوئے (آپ کی اطلاع کے مطابق)"),
}

CATALOG: dict[str, dict[str, tuple[str, str]]] = {
    # ---- student: tracker -------------------------------------------------------------------------------
    "application_status": {
        "en": ("Tracker updated: {opportunity}",
               "You marked it as “{status_label}”. This is your own record in EduPath; nothing was sent to the "
               "organization."),
        "ur": ("ٹریکر اپڈیٹ ہو گیا: {opportunity}",
               "آپ نے اسے «{status_label}» درج کیا۔ یہ EduPath میں آپ کا اپنا ریکارڈ ہے؛ تنظیم کو کچھ نہیں بھیجا گیا۔"),
    },
    # ---- student: reminders -----------------------------------------------------------------------------
    "deadline_saved": {
        "en": ("Deadline {when}: {opportunity}",
               "{opportunity} is in your saved list and closes {when} ({deadline}). Apply through the "
               "organization's own application link."),
        "ur": ("آخری تاریخ {when}: {opportunity}",
               "{opportunity} آپ کی محفوظ فہرست میں ہے اور {when} بند ہو رہی ہے ({deadline})۔ درخواست تنظیم کے اپنے لنک سے دیں۔"),
    },
    "deadline_tracked": {
        "en": ("Deadline {when}: {opportunity}",
               "You are tracking {opportunity} but have not marked it as applied. It closes {when} ({deadline})."),
        "ur": ("آخری تاریخ {when}: {opportunity}",
               "آپ {opportunity} کو ٹریک کر رہے ہیں مگر اسے ”درخواست دے دی“ درج نہیں کیا۔ یہ {when} بند ہو رہی ہے ({deadline})۔"),
    },
    "personal_deadline": {
        "en": ("Your own deadline {when}: {opportunity}",
               "The personal deadline you set for {opportunity} is {when} ({deadline})."),
        "ur": ("آپ کی اپنی آخری تاریخ {when}: {opportunity}",
               "{opportunity} کے لیے آپ کی مقرر کردہ ذاتی آخری تاریخ {when} ہے ({deadline})۔"),
    },
    "deadline_recommended": {
        "en": ("Closing {when} and a good match: {opportunity}",
               "{opportunity} matches your profile and you appear to meet its requirements. It closes {when} "
               "({deadline}). Please check the details and eligibility before you apply."),
        "ur": ("{when} بند ہو رہی ہے اور آپ کے لیے موزوں: {opportunity}",
               "{opportunity} آپ کی پروفائل سے مطابقت رکھتی ہے اور بظاہر آپ شرائط پوری کرتے ہیں۔ یہ {when} بند ہو رہی ہے "
               "({deadline})۔ درخواست سے پہلے تفصیل اور اہلیت خود دیکھ لیں۔"),
    },
    "opportunity_unavailable": {
        "en": ("No longer available: {opportunity}",
               "An opportunity you saved or tracked has been withdrawn from EduPath. Your own record is kept."),
        "ur": ("اب دستیاب نہیں: {opportunity}",
               "آپ کا محفوظ یا ٹریک کیا ہوا ایک موقع EduPath سے ہٹا دیا گیا ہے۔ آپ کا اپنا ریکارڈ محفوظ ہے۔"),
    },
    # ---- opportunity creators (organizations and university staff) --------------------------------------
    "opportunity_verified": {
        "en": ("Your opportunity was verified", "“{opportunity}” was verified by a reviewer."),
        "ur": ("آپ کے موقع کی تصدیق ہو گئی", "«{opportunity}» کی ایک جائزہ کار نے تصدیق کر دی ہے۔"),
    },
    "opportunity_approved": {
        "en": ("Your opportunity was approved", "'{opportunity}' passed review and is approved for publication."),
        "ur": ("آپ کا موقع منظور ہو گیا", "«{opportunity}» جائزے میں کامیاب رہا اور اشاعت کے لیے منظور ہو گیا۔"),
    },
    "opportunity_rejected": {
        "en": ("Your opportunity was rejected", "'{opportunity}' was rejected. Reviewer note: {note}"),
        "ur": ("آپ کا موقع مسترد کر دیا گیا", "«{opportunity}» مسترد کر دیا گیا۔ جائزہ کار کا نوٹ: {note}"),
    },
    "opportunity_published": {
        "en": ("Your opportunity is live", "'{opportunity}' has been published on EduPath."),
        "ur": ("آپ کا موقع شائع ہو گیا", "«{opportunity}» EduPath پر شائع کر دیا گیا ہے۔"),
    },
    # ---- organizations ----------------------------------------------------------------------------------
    "organization_verified": {
        "en": ("Organization verified", "You can now submit opportunities for review."),
        "ur": ("تنظیم کی تصدیق ہو گئی", "اب آپ جائزے کے لیے مواقع جمع کرا سکتے ہیں۔"),
    },
    "organization_rejected": {
        "en": ("Organization verification rejected", "Reviewer note: {note}"),
        "ur": ("تنظیم کی تصدیق مسترد ہو گئی", "جائزہ کار کا نوٹ: {note}"),
    },
}

# message key -> (stored `type`, preference category)
META = {
    "application_status": ("application_status", "application_updates"),
    "deadline_saved": ("deadline_reminder", "deadline_reminders"),
    "deadline_tracked": ("deadline_reminder", "deadline_reminders"),
    "personal_deadline": ("deadline_reminder", "deadline_reminders"),
    "deadline_recommended": ("deadline_reminder", "deadline_reminders"),
    "opportunity_unavailable": ("opportunity_unavailable", "saved_opportunity_updates"),
    "opportunity_verified": ("opportunity_verified", "review_updates"),
    "opportunity_approved": ("opportunity_approved", "review_updates"),
    "opportunity_rejected": ("opportunity_rejected", "review_updates"),
    "opportunity_published": ("opportunity_published", "review_updates"),
    "organization_verified": ("organization_verified", "review_updates"),
    "organization_rejected": ("organization_rejected", "review_updates"),
}
CATEGORIES = ("application_updates", "deadline_reminders", "saved_opportunity_updates", "review_updates")
assert set(CATALOG) == set(META) and {c for _, c in META.values()} <= set(CATEGORIES)


def when_phrase(days_left: int, lang: str) -> str:
    if days_left <= 0:
        return "today" if lang == "en" else "آج"
    if days_left == 1:
        return "tomorrow" if lang == "en" else "کل"
    return f"in {days_left} days" if lang == "en" else f"{days_left} دن میں"


def render(key: str, params: dict | None, lang: str = "en") -> tuple[str, str]:
    """``(title, body)`` for ``key`` in ``lang`` (falls back to English for an unknown language)."""
    lang = lang if lang in LANGS else "en"
    p = dict(params or {})
    idx = LANGS.index(lang)
    if "status" in p:
        p.setdefault("status_label", STATUS_LABELS.get(p["status"], (p["status"],) * 2)[idx])
    if "days_left" in p:
        p["when"] = when_phrase(int(p["days_left"]), lang)
    p.setdefault("note", "")
    title, body = CATALOG[key][lang]
    return title.format_map(_Safe(p)), body.format_map(_Safe(p))


class _Safe(dict):
    def __missing__(self, k):  # a missing param must never crash a notification list
        return ""


def iso(d: date) -> str:
    return d.isoformat()
