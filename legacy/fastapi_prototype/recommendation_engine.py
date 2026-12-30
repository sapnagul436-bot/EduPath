from datetime import date


def clean_list(items):
    """Convert list items to lowercase for matching."""
    if not items:
        return set()
    return {
        str(item).strip().lower()
        for item in items
        if str(item).strip()
    }


def check_list_restriction(student_value, allowed_values):
    """Empty allowed_values means there is no restriction."""
    if not allowed_values:
        return "no_restriction"
    if student_value is None or str(student_value).strip() == "":
        return "needs_review"
    return (
        "match"
        if str(student_value).strip().lower() in clean_list(allowed_values)
        else "mismatch"
    )


def check_eligibility(student, opportunity):
    """Check whether a student meets the opportunity requirements."""
    if opportunity.get("verified") is not True:
        return "ineligible", ["Opportunity is not verified"]
    if opportunity.get("published") is not True:
        return "ineligible", ["Opportunity is not published"]
    if opportunity.get("archived") is True:
        return "ineligible", ["Opportunity is archived"]

    deadline = opportunity.get("deadline")
    if deadline:
        try:
            if date.fromisoformat(deadline) < date.today():
                return "ineligible", ["Application deadline has passed"]
        except ValueError:
            return "needs_review", ["Invalid deadline format"]

    checks = [
        ("university", "eligible_universities"),
        ("department", "eligible_departments"),
        ("programme", "eligible_programmes"),
        ("degree_level", "eligible_degree_levels"),
        ("semester", "eligible_semesters"),
    ]

    reasons = []
    needs_review = False

    for student_field, opportunity_field in checks:
        result = check_list_restriction(
            student.get(student_field),
            opportunity.get(opportunity_field, [])
        )
        if result == "mismatch":
            return "ineligible", [f"{student_field} does not match"]
        if result == "needs_review":
            reasons.append(f"{student_field} information is missing")
            needs_review = True

    minimum_cgpa = opportunity.get("minimum_cgpa")
    if minimum_cgpa is not None:
        student_cgpa = student.get("cgpa")
        if student_cgpa is None:
            reasons.append("CGPA information is missing")
            needs_review = True
        else:
            try:
                if float(student_cgpa) < float(minimum_cgpa):
                    return "ineligible", [
                        "CGPA is below the required minimum"
                    ]
            except (TypeError, ValueError):
                return "needs_review", ["CGPA value is invalid"]

    if needs_review:
        return "needs_review", reasons
    return "eligible", ["Student meets the available eligibility requirements"]


def calculate_relevance(student, opportunity):
    """Calculate a relevance score out of 100."""
    student_skills = clean_list(student.get("skills", []))
    required_skills = clean_list(opportunity.get("required_skills", []))
    student_interests = clean_list(student.get("interests", []))
    opportunity_interests = clean_list(
        opportunity.get("related_interests", [])
    )
    preferred_categories = clean_list(
        student.get("preferred_categories", [])
    )
    category = str(opportunity.get("category", "")).strip().lower()

    matching_skills = sorted(student_skills & required_skills)
    matching_interests = sorted(student_interests & opportunity_interests)

    skill_score = (
        len(matching_skills) / len(required_skills) * 40
        if required_skills else 0
    )
    interest_score = (
        len(matching_interests) / len(opportunity_interests) * 35
        if opportunity_interests else 0
    )
    category_score = 25 if category in preferred_categories else 0

    total_score = round(skill_score + interest_score + category_score)

    return {
        "relevance_score": total_score,
        "matching_skills": matching_skills,
        "matching_interests": matching_interests,
        "score_breakdown": {
            "skills": round(skill_score, 2),
            "interests": round(interest_score, 2),
            "category": category_score
        }
    }


def generate_explanation(student, opportunity, result):
    """Create a readable explanation for a recommendation."""
    explanation = []

    if result["matching_skills"]:
        explanation.append(
            "Matching skills: " + ", ".join(result["matching_skills"])
        )
    if result["matching_interests"]:
        explanation.append(
            "Matching interests: " + ", ".join(result["matching_interests"])
        )
    if not result["matching_skills"] and not result["matching_interests"]:
        explanation.append("No direct skill or interest matches were found.")

    category = str(opportunity.get("category", "")).strip().lower()
    if category in clean_list(student.get("preferred_categories", [])):
        explanation.append("This is one of your preferred categories.")

    return " ".join(explanation)


def recommend_opportunities(student, opportunities):
    """Return eligible opportunities ranked by relevance."""
    recommendations = []
    needs_review = []

    for opportunity in opportunities:
        eligibility, eligibility_reasons = check_eligibility(
            student, opportunity
        )
        score_data = calculate_relevance(student, opportunity)

        result = {
            "student_id": student.get("student_id"),
            "opportunity_id": opportunity.get("opportunity_id"),
            "title": opportunity.get("title"),
            **score_data,
            "eligibility_assessment": eligibility,
            "eligibility_reasons": eligibility_reasons,
            "university_match": check_list_restriction(
                student.get("university"),
                opportunity.get("eligible_universities", [])
            ),
            "department_match": check_list_restriction(
                student.get("department"),
                opportunity.get("eligible_departments", [])
            ),
            "programme_match": check_list_restriction(
                student.get("programme"),
                opportunity.get("eligible_programmes", [])
            ),
        }

        result["recommendation_explanation"] = generate_explanation(
            student, opportunity, result
        )

        if eligibility == "eligible":
            recommendations.append(result)
        elif eligibility == "needs_review":
            needs_review.append(result)

    recommendations.sort(
        key=lambda item: item["relevance_score"],
        reverse=True
    )

    for rank, item in enumerate(recommendations, start=1):
        item["ranking"] = rank

    return {
        "student_id": student.get("student_id"),
        "recommendations": recommendations,
        "needs_review": needs_review
    }


if __name__ == "__main__":
    student = {
        "student_id": "STU001",
        "university": "University of Punjab",
        "department": "Computer Science",
        "programme": "BS Computer Science",
        "degree_level": "Bachelor's",
        "semester": "1",
        "cgpa": 3.2,
        "skills": ["Python", "HTML", "Communication"],
        "interests": ["Artificial Intelligence", "Programming"],
        "preferred_categories": ["internships", "competitions"]
    }

    opportunities = [
        {
            "opportunity_id": "OP001",
            "title": "AI Internship",
            "category": "internships",
            "required_skills": ["Python", "Machine Learning"],
            "related_interests": [
                "Artificial Intelligence", "Programming"
            ],
            "eligible_universities": [],
            "eligible_departments": ["Computer Science"],
            "eligible_programmes": [],
            "eligible_degree_levels": ["Bachelor's"],
            "eligible_semesters": ["1", "2", "3", "4"],
            "minimum_cgpa": 2.5,
            "deadline": "2027-12-31",
            "verified": True,
            "published": True,
            "archived": False
        },
        {
            "opportunity_id": "OP002",
            "title": "Business Internship",
            "category": "internships",
            "required_skills": ["Marketing", "Communication"],
            "related_interests": ["Business", "Marketing"],
            "eligible_universities": [],
            "eligible_departments": ["Business Administration"],
            "eligible_programmes": [],
            "eligible_degree_levels": ["Bachelor's"],
            "eligible_semesters": ["1", "2", "3", "4"],
            "minimum_cgpa": 2.0,
            "deadline": "2027-12-31",
            "verified": True,
            "published": True,
            "archived": False
        },
        {
            "opportunity_id": "OP003",
            "title": "Python Online Course",
            "category": "courses",
            "required_skills": ["Python"],
            "related_interests": ["Programming"],
            "eligible_universities": [],
            "eligible_departments": [],
            "eligible_programmes": [],
            "eligible_degree_levels": [],
            "eligible_semesters": [],
            "minimum_cgpa": None,
            "deadline": "2027-12-31",
            "verified": True,
            "published": True,
            "archived": False
        }
    ]

    import json
    output = recommend_opportunities(student, opportunities)
    print(json.dumps(output, indent=4))
