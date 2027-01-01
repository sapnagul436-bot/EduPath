"""Template-based explanations built only from facts that were actually matched."""
from __future__ import annotations

from datetime import date
from typing import List, Optional

EN = {
    "intro": "Recommended because",
    "intro_ineligible": "Related to your profile because",
    "skills": "it matches your skills ({v})",
    "interests": "it matches your interests ({v})",
    "career": "it relates to your career goals ({v})",
    "programme": "it is open to your programme",
    "department": "it is open to your department",
    "field": "it relates to your field of study ({v})",
    "category": "it is in a category you prefer ({v})",
    "open_all": "it is open to students from all departments",
    "saved": "it is similar to an opportunity you saved",
    "weak": "Limited overlap with your profile was found.",
    "Eligible": "You meet the listed eligibility requirements.",
    "Possibly Eligible": "Some profile details are missing ({v}), so please verify eligibility.",
    "Eligibility Unknown": "Eligibility is not listed in a structured form; please check the requirements manually.",
    "Not Eligible": "You do not meet the eligibility requirements ({v}).",
    "deadline": "Deadline: {v}.",
    "and": " and ",
}
UR = {
    "intro": "اس کی سفارش اس لیے کی گئی کہ",
    "intro_ineligible": "یہ آپ کی پروفائل سے اس لیے متعلق ہے کہ",
    "skills": "یہ آپ کی مہارتوں ({v}) سے مطابقت رکھتا ہے",
    "interests": "یہ آپ کی دلچسپیوں ({v}) سے مطابقت رکھتا ہے",
    "career": "یہ آپ کے کیریئر اہداف ({v}) سے متعلق ہے",
    "programme": "یہ آپ کے پروگرام کے لیے کھلا ہے",
    "department": "یہ آپ کے ڈیپارٹمنٹ کے لیے کھلا ہے",
    "field": "یہ آپ کے شعبۂ تعلیم ({v}) سے متعلق ہے",
    "category": "یہ آپ کی پسندیدہ کیٹیگری ({v}) میں ہے",
    "open_all": "یہ تمام شعبوں کے طلبہ کے لیے کھلا ہے",
    "saved": "یہ آپ کے محفوظ کردہ موقع سے ملتا جلتا ہے",
    "weak": "آپ کی پروفائل سے محدود مطابقت ملی۔",
    "Eligible": "آپ درج شدہ اہلیت کی شرائط پوری کرتے ہیں۔",
    "Possibly Eligible": "آپ کی پروفائل میں کچھ معلومات موجود نہیں ({v})، لہٰذا اہلیت کی تصدیق کر لیں۔",
    "Eligibility Unknown": "اہلیت کی شرائط منظم صورت میں درج نہیں؛ براہِ کرم شرائط خود چیک کریں۔",
    "Not Eligible": "آپ اہلیت کی شرائط پوری نہیں کرتے ({v})۔",
    "deadline": "آخری تاریخ: {v}۔",
    "and": " اور ",
}
# Short Urdu names for the eligibility criteria, used so a "not eligible" explanation is fully Urdu.
UR_CRITERIA = {"university": "یونیورسٹی", "campus": "کیمپس", "department": "ڈیپارٹمنٹ", "programme": "پروگرام",
               "degree_level": "ڈگری کی سطح", "semester": "سمسٹر", "cgpa": "سی جی پی اے"}
LANGS = {"en": EN, "ur": UR}


def _join(items: List[str], t) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + t["and"] + items[-1]


def build_explanation(
    *,
    language: str = "en",
    matching_skills: Optional[List[str]] = None,
    matching_interests: Optional[List[str]] = None,
    matching_career: Optional[List[str]] = None,
    department_match: bool = False,
    programme_match: bool = False,
    field_match: Optional[str] = None,
    category_match: Optional[str] = None,
    open_to_all_departments: bool = False,
    similar_to_saved: bool = False,
    eligibility_status: str = "Eligible",
    missing_info: Optional[List[str]] = None,
    failed_checks: Optional[List[str]] = None,
    failed_criteria: Optional[List[str]] = None,
    deadline: Optional[date] = None,
) -> str:
    """Compose an explanation. Unknown languages fall back to English."""
    t = LANGS.get(language, EN)
    reasons: List[str] = []
    if matching_skills:
        reasons.append(t["skills"].format(v=", ".join(matching_skills)))
    if matching_interests:
        reasons.append(t["interests"].format(v=", ".join(matching_interests)))
    if matching_career:
        reasons.append(t["career"].format(v=", ".join(matching_career)))
    if programme_match:
        reasons.append(t["programme"])
    if department_match:
        reasons.append(t["department"])
    if field_match and not (programme_match or department_match):
        reasons.append(t["field"].format(v=field_match))
    if category_match:
        reasons.append(t["category"].format(v=category_match))
    if similar_to_saved:
        reasons.append(t["saved"])
    if open_to_all_departments and reasons and not (programme_match or department_match):
        reasons.append(t["open_all"])

    parts: List[str] = []
    if reasons:
        sep = "؛ " if language == "ur" else "; "
        end = "۔" if language == "ur" else "."
        parts.append(t["intro_ineligible" if eligibility_status == "Not Eligible" else "intro"] + " " + sep.join(reasons) + end)
    else:
        parts.append(t["weak"])

    status_tpl = t.get(eligibility_status)
    if status_tpl:
        if eligibility_status == "Possibly Eligible":
            parts.append(status_tpl.format(v=", ".join(missing_info or [])))
        elif eligibility_status == "Not Eligible":
            if language == "ur" and failed_criteria:
                detail = "، ".join(UR_CRITERIA.get(c, c) for c in failed_criteria)
            else:
                detail = "; ".join(failed_checks or [])
            parts.append(status_tpl.format(v=detail))
        else:
            parts.append(status_tpl)
    if deadline:
        parts.append(t["deadline"].format(v=deadline.isoformat()))
    return " ".join(parts)
