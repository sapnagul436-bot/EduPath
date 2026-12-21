"""Small builders for test payloads."""
TODAY = "2026-12-20"


def student(**kw):
    d = {"student_id": "s1"}
    d.update(kw)
    return d


def opp(oid="o1", **kw):
    d = {"opportunity_id": oid, "title": f"Opportunity {oid}",
         "publication_status": "published", "verification_status": "verified"}
    d.update(kw)
    return d


def ids(result):
    return [r["opportunity_id"] for r in result["recommendations"]]
