"""Eligibility assessment, kept strictly separate from relevance scoring."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from ..preprocessing.prepare import PreparedOpportunity, PreparedStudent

ELIGIBLE = "Eligible"
NOT_ELIGIBLE = "Not Eligible"
POSSIBLY_ELIGIBLE = "Possibly Eligible"
UNKNOWN = "Eligibility Unknown"
STATUSES = (ELIGIBLE, NOT_ELIGIBLE, POSSIBLY_ELIGIBLE, UNKNOWN)


@dataclass
class EligibilityResult:
    status: str
    reasons: List[str] = field(default_factory=list)
    missing_info: List[str] = field(default_factory=list)
    failed_checks: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"status": self.status, "reasons": list(self.reasons),
                "missing_info": list(self.missing_info), "failed_checks": list(self.failed_checks)}


def assess(student: PreparedStudent, opp: PreparedOpportunity) -> EligibilityResult:
    reasons: List[str] = []
    missing: List[str] = []
    failed: List[str] = []
    restricted = 0
    verified = 0

    def id_check(allowed, value, field_name: str, label: str) -> None:
        nonlocal restricted, verified
        if not allowed:
            return
        restricted += 1
        if value is None:
            missing.append(field_name)
        elif value in allowed:
            verified += 1
            reasons.append(f"{label} is eligible")
        else:
            failed.append(f"{label.lower()}: your {label.lower()} is not among the eligible ones")

    id_check(opp.university_ids, student.university_id, "university_id", "University")
    id_check(opp.campus_ids, student.campus_id, "campus_id", "Campus")
    id_check(opp.department_ids, student.department_id, "department_id", "Department")
    id_check(opp.programme_ids, student.programme_id, "programme_id", "Programme")

    if opp.degree_levels:
        restricted += 1
        if student.degree_level is None:
            missing.append("degree_level")
        elif student.degree_level in opp.degree_levels:
            verified += 1
            reasons.append(f"Degree level ({student.degree_level}) is eligible")
        else:
            failed.append(f"degree level: {student.degree_level} is not among "
                          f"{', '.join(sorted(opp.degree_levels))}")

    if opp.semesters:
        restricted += 1
        if student.semester is None and student.academic_year is None:
            missing.append("semester")
        elif student.semester in opp.semesters or student.academic_year in opp.semesters:
            verified += 1
            reasons.append("Semester/year is eligible")
        else:
            failed.append("semester: your semester/year is not among "
                          + ", ".join(str(x) for x in sorted(opp.semesters)))

    if opp.min_cgpa is not None or opp.max_cgpa is not None:
        restricted += 1
        if student.cgpa is None:
            missing.append("cgpa")
        else:
            bad = False
            if opp.min_cgpa is not None and student.cgpa < opp.min_cgpa:
                failed.append(f"cgpa: {student.cgpa:g} is below the minimum {opp.min_cgpa:g}")
                bad = True
            if opp.max_cgpa is not None and student.cgpa > opp.max_cgpa:
                failed.append(f"cgpa: {student.cgpa:g} is above the maximum {opp.max_cgpa:g}")
                bad = True
            if not bad:
                verified += 1
                reasons.append(f"CGPA {student.cgpa:g} satisfies the CGPA requirement")

    if failed:
        return EligibilityResult(NOT_ELIGIBLE, reasons, missing, failed)
    if restricted == 0:
        if opp.eligibility_criteria:
            return EligibilityResult(
                UNKNOWN,
                ["Eligibility is described only as free text; manual check recommended"],
                [], [])
        return EligibilityResult(ELIGIBLE, ["Open to all students (no eligibility restrictions)"], [], [])
    if missing:
        return EligibilityResult(POSSIBLY_ELIGIBLE, reasons, missing, [])
    return EligibilityResult(ELIGIBLE, reasons, [], [])
