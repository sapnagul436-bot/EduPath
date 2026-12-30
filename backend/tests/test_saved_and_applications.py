"""Phase 11: saved opportunities (/api/v1/saved) and the personal application tracker (/api/v1/applications)."""
from datetime import timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from .db_checks import check_violation

from app.extensions import db
from app.models import (ApplicationStatusHistory, ApplicationTracker, AuditLog, Opportunity, SavedOpportunity, User)
from app.services import opportunities as opp_svc
from app.services import tracking as svc

from .conftest import student_payload
from .opp_helpers import add_opp, world  # noqa: F401

SAVED, APPS = "/api/v1/saved", "/api/v1/applications"


def D(days):
    return opp_svc.today() + timedelta(days=days)


@pytest.fixture()
def opps(world):
    return {
        "a": add_opp("Alpha Internship", "internship", provider_name="Example Labs", deadline=D(10),
                     application_url="https://example.com/apply/a", summary="Fictional alpha summary"),
        "b": add_opp("Beta Scholarship", "scholarship", provider_name="Beta Foundation", deadline=D(40)),
        "c": add_opp("Gamma Workshop", "workshop", provider_name="Gamma Org", deadline=None),
    }


@pytest.fixture()
def other(app, world):
    """A second student at the same university, with their own session."""
    c = app.test_client()
    assert c.post("/api/v1/auth/register", json=student_payload(world.A, email="other@example.com")).status_code == 201
    return c


def uid(email="stud@example.com"):
    return User.query.filter_by(email=email).one().id


def save(c, o):
    return c.post(SAVED, json={"opportunity_id": o.id})


def track(c, o, **body):
    return c.post(APPS, json={"opportunity_id": o.id, **body})


# ================================================================================================ access control
ENDPOINTS = [("get", SAVED), ("post", SAVED), ("delete", SAVED + "/1"), ("get", APPS), ("post", APPS),
             ("get", APPS + "/1"), ("patch", APPS + "/1"), ("delete", APPS + "/1"), ("get", APPS + "/statuses")]


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_anonymous_gets_401(world, method, path):
    r = getattr(world.anon, method)(path, **({"json": {}} if method in ("post", "patch") else {}))
    assert r.status_code == 401


@pytest.mark.parametrize("who", ["admin_a", "rev_a", "org", "sa"])
@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_only_students_may_use_tracking(world, opps, who, method, path):
    c = getattr(world, who)
    r = getattr(c, method)(path, **({"json": {"opportunity_id": opps["a"].id}} if method in ("post", "patch") else {}))
    assert r.status_code == 403, (who, method, path, r.status_code)
    assert SavedOpportunity.query.count() == 0 and ApplicationTracker.query.count() == 0


# ================================================================================================ saved: write side
def test_save_creates_once_and_is_idempotent(world, opps):
    r = save(world.student, opps["a"])
    assert r.status_code == 201 and r.json["data"]["already_saved"] is False
    r = save(world.student, opps["a"])
    assert r.status_code == 200 and r.json["data"]["already_saved"] is True
    assert SavedOpportunity.query.count() == 1


def test_unique_constraint_backs_up_the_service(world, opps):
    db.session.add(SavedOpportunity(user_id=uid(), opportunity_id=opps["a"].id))
    db.session.commit()
    db.session.add(SavedOpportunity(user_id=uid(), opportunity_id=opps["a"].id))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


@pytest.mark.parametrize("make", [
    lambda: add_opp("Draft thing", status="draft"),
    lambda: add_opp("Unverified thing", status="approved", verification_status="unverified"),
    lambda: add_opp("Archived thing", status="archived", publication_status="archived"),
])
def test_cannot_save_what_is_not_public(world, make):
    o = make()
    assert save(world.student, o).status_code == 404
    assert save(world.student, type("X", (), {"id": 999999})).status_code == 404
    assert SavedOpportunity.query.count() == 0


def test_cannot_save_a_soft_deleted_opportunity(world, opps):
    opps["a"].deleted_at = opp_svc.utcnow()
    db.session.commit()
    assert save(world.student, opps["a"]).status_code == 404


@pytest.mark.parametrize("body", [{}, {"opportunity_id": 0}, {"opportunity_id": -3}, {"opportunity_id": "abc"},
                                  {"opportunity_id": 1.5}, {"opportunity_id": None}, {"opportunity_id": 1, "x": 1}])
def test_save_validation(world, opps, body):
    r = world.student.post(SAVED, json=body)
    assert r.status_code == 422 and r.json["error"]["code"] == "validation_error"


def test_save_rejects_non_json(world, opps):
    r = world.student.post(SAVED, data="opportunity_id=1", content_type="text/plain")
    assert r.status_code == 400 and r.json["error"]["code"] == "invalid_json"


def test_unsave_removes_only_my_row(world, opps, other):
    save(world.student, opps["a"])
    save(other, opps["a"])
    assert world.student.delete(f"{SAVED}/{opps['a'].id}").status_code == 200
    assert [r.user_id for r in SavedOpportunity.query.all()] == [uid("other@example.com")]
    assert world.student.delete(f"{SAVED}/{opps['a'].id}").status_code == 404, "second unsave: nothing to remove"
    assert SavedOpportunity.query.count() == 1, "must not remove the other student's bookmark"


def test_unsave_works_even_after_the_opportunity_was_withdrawn(world, opps):
    save(world.student, opps["a"])
    opps["a"].status, opps["a"].publication_status = "archived", "archived"
    db.session.commit()
    assert world.student.delete(f"{SAVED}/{opps['a'].id}").status_code == 200


# ================================================================================================ saved: read side
def test_list_saved_newest_first_with_cards_and_pagination(world, opps):
    for k in ("a", "b", "c"):
        save(world.student, opps[k])
    r = world.student.get(SAVED)
    assert r.status_code == 200
    assert [i["opportunity"]["id"] for i in r.json["data"]] == [opps["c"].id, opps["b"].id, opps["a"].id]
    assert r.json["meta"] == {"page": 1, "per_page": 20, "total": 3, "pages": 1}
    card = r.json["data"][2]["opportunity"]
    assert card["title"] == "Alpha Internship" and card["availability"] == "open"
    assert card["how_to_apply"]["application_url"] == "https://example.com/apply/a"
    assert card["category"]["slug"] == "internship"
    assert r.json["data"][0]["application"] is None
    p2 = world.student.get(SAVED + "?per_page=2&page=2").json
    assert len(p2["data"]) == 1 and p2["meta"]["pages"] == 2 and p2["meta"]["total"] == 3
    assert world.student.get(SAVED + "?page=9").json["data"] == []


def test_list_saved_filters(world, opps):
    for k in ("a", "b", "c"):
        save(world.student, opps[k])
    ids = lambda qs: [i["opportunity"]["title"] for i in world.student.get(SAVED + qs).json["data"]]  # noqa: E731
    assert ids("?category=scholarship") == ["Beta Scholarship"]
    assert ids("?q=alpha") == ["Alpha Internship"]
    assert ids("?q=%25") == [] and ids("?q=_lpha") == [], "LIKE wildcards in user input are escaped, not interpreted"
    assert ids("?category=nope") == []
    assert ids("?q=%20%20") == ids("")  # blank filter is ignored


def test_list_saved_sorting_puts_undated_last(world, opps):
    for k in ("a", "b", "c"):
        save(world.student, opps[k])
    titles = lambda qs: [i["opportunity"]["title"] for i in world.student.get(SAVED + qs).json["data"]]  # noqa: E731
    assert titles("?sort=deadline") == ["Alpha Internship", "Beta Scholarship", "Gamma Workshop"]
    assert titles("?sort=deadline&order=desc") == ["Beta Scholarship", "Alpha Internship", "Gamma Workshop"]
    assert titles("?sort=saved_at&order=asc") == ["Alpha Internship", "Beta Scholarship", "Gamma Workshop"]


def test_availability_states_and_filters(world, opps):
    for k in ("a", "b", "c"):
        save(world.student, opps[k])
    opps["a"].deadline = D(-2)                       # still published, deadline passed -> closed
    opps["b"].status = opps["b"].publication_status = "archived"  # withdrawn -> unavailable
    db.session.commit()
    by = {i["opportunity"]["id"]: i["opportunity"] for i in world.student.get(SAVED).json["data"]}
    assert by[opps["a"].id]["availability"] == "closed" and by[opps["c"].id]["availability"] == "open"
    assert by[opps["b"].id]["availability"] == "unavailable"
    get = lambda f: {i["opportunity"]["id"] for i in world.student.get(SAVED + "?availability=" + f).json["data"]}  # noqa
    assert get("open") == {opps["c"].id} and get("closed") == {opps["a"].id} and get("unavailable") == {opps["b"].id}
    assert get("all") == {o.id for o in opps.values()}


def test_withdrawn_opportunity_exposes_only_a_minimal_card(world, opps):
    save(world.student, opps["a"])
    opps["a"].status = opps["a"].publication_status = "archived"
    db.session.commit()
    card = world.student.get(SAVED).json["data"][0]["opportunity"]
    assert set(card) == {"id", "title", "availability"} and card["availability"] == "unavailable"


def test_saved_list_shows_linked_application(world, opps):
    save(world.student, opps["a"])
    track(world.student, opps["a"], status="planning_to_apply")
    item = world.student.get(SAVED).json["data"][0]
    assert item["application"]["status"] == "planning_to_apply" and item["application"]["id"]


def test_saved_lists_are_private(world, opps, other):
    save(world.student, opps["a"])
    save(other, opps["b"])
    assert [i["opportunity"]["id"] for i in world.student.get(SAVED).json["data"]] == [opps["a"].id]
    assert [i["opportunity"]["id"] for i in other.get(SAVED).json["data"]] == [opps["b"].id]


@pytest.mark.parametrize("qs", ["page=0", "page=x", "per_page=0", "per_page=101", "availability=maybe", "sort=title",
                                "order=up", "bogus=1"])
def test_saved_query_validation(world, qs):
    assert world.student.get(f"{SAVED}?{qs}").status_code == 422


def test_saved_mode_of_recommendations_now_works_end_to_end(world, opps):
    save(world.student, opps["a"])
    r = world.student.get("/api/v1/recommendations?mode=saved&include_ineligible=true")
    assert r.status_code == 200
    assert opps["a"].id not in [i["opportunity_id"] for i in r.json["data"]], "never recommend what is already saved"


# ================================================================================================ applications: create
def test_create_defaults_to_interested_and_records_history(world, opps):
    r = track(world.student, opps["a"])
    assert r.status_code == 201
    d = r.json["data"]
    assert d["status"] == "interested" and d["applied_on"] is None and d["opportunity"]["title"] == "Alpha Internship"
    assert [(h["from_status"], h["to_status"]) for h in d["history"]] == [(None, "interested")]
    assert d["opportunity"]["how_to_apply"]["application_url"] == "https://example.com/apply/a"


def test_every_tracker_response_says_it_is_a_personal_record_not_a_submission(world, opps):
    r = track(world.student, opps["a"])
    tid = r.json["data"]["id"]
    blocks = [r.json["data"]["tracking"],
              world.student.get(f"{APPS}/{tid}").json["data"]["tracking"],
              world.student.get(APPS).json["data"][0]["tracking"],
              world.student.get(APPS).json["meta"]["tracking"],
              world.student.get(APPS + "/statuses").json["meta"]["tracking"],
              world.student.patch(f"{APPS}/{tid}", json={"status": "applied"}).json["data"]["tracking"]]
    for b in blocks:
        assert b["submitted_through_edupath"] is False and b["verified_by_organization"] is False
        assert b["scope"] == "edupath_personal_tracker" and "does not submit" in b["message"]


def test_no_route_pretends_to_submit_an_application(app):
    """There is no external integration, so no endpoint may suggest one."""
    for rule in app.url_map.iter_rules():
        path = str(rule).lower()
        assert not any(w in path for w in ("submit", "send", "apply")) or "organizations" in path or "opportunities" in path, path


def test_status_catalogue_labels_are_honest_and_bilingual(world):
    r = world.student.get(APPS + "/statuses")
    cat = {s["status"]: s for s in r.json["data"]}
    assert list(cat) == ["interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected"]
    for s in ("applied", "under_review", "accepted", "rejected"):
        assert "self-reported" in cat[s]["label"].lower() and cat[s]["requires_applied_date"] is True
    assert cat["interested"]["requires_applied_date"] is False
    for s in cat.values():
        assert any("\u0600" <= ch <= "\u06ff" for ch in s["label_ur"])
    assert "submitted" not in " ".join(s["label"].lower() for s in cat.values())


def test_duplicate_tracking_is_refused_with_the_existing_id(world, opps):
    first = track(world.student, opps["a"]).json["data"]["id"]
    r = track(world.student, opps["a"], status="applied")
    assert r.status_code == 409 and r.json["error"]["code"] == "already_tracked"
    assert r.json["error"]["details"] == {"application_id": first}
    assert ApplicationTracker.query.count() == 1 and ApplicationStatusHistory.query.count() == 1


def test_two_students_may_track_the_same_opportunity(world, opps, other):
    assert track(world.student, opps["a"]).status_code == 201
    assert track(other, opps["a"]).status_code == 201


def test_unique_and_check_constraints_in_the_database(world, opps):
    db.session.add(ApplicationTracker(user_id=uid(), opportunity_id=opps["a"].id, status="interested"))
    db.session.commit()
    db.session.add(ApplicationTracker(user_id=uid(), opportunity_id=opps["a"].id, status="interested"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    db.session.add(ApplicationTracker(user_id=uid(), opportunity_id=opps["b"].id, status="submitted_to_org"))
    with check_violation():
        db.session.commit()
    db.session.rollback()
    t = ApplicationTracker.query.one()
    db.session.add(ApplicationStatusHistory(tracker_id=t.id, to_status="bogus"))
    with check_violation():
        db.session.commit()
    db.session.rollback()


@pytest.mark.parametrize("make", [
    lambda: add_opp("Draft", status="draft"),
    lambda: add_opp("Unverified", status="approved", verification_status="unverified"),
    lambda: add_opp("Archived", status="archived", publication_status="archived"),
])
def test_cannot_track_what_is_not_public(world, make):
    assert track(world.student, make()).status_code == 404
    assert world.student.post(APPS, json={"opportunity_id": 424242}).status_code == 404
    assert ApplicationTracker.query.count() == 0


def test_creating_as_applied_defaults_the_date_to_today(world, opps):
    d = track(world.student, opps["a"], status="applied").json["data"]
    assert d["status"] == "applied" and d["applied_on"] == opp_svc.today().isoformat()


def test_creating_as_applied_with_an_explicit_past_date(world, opps):
    d = track(world.student, opps["a"], status="applied", applied_on=D(-5).isoformat()).json["data"]
    assert d["applied_on"] == D(-5).isoformat()


def test_creating_a_later_status_requires_a_real_date_never_an_invented_one(world, opps):
    r = track(world.student, opps["a"], status="accepted")
    assert r.status_code == 422 and r.json["error"]["details"][0]["field"] == "applied_on"
    ok_ = track(world.student, opps["a"], status="accepted", applied_on=D(-20).isoformat())
    assert ok_.status_code == 201 and ok_.json["data"]["applied_on"] == D(-20).isoformat()


@pytest.mark.parametrize("body", [
    {"status": "interested", "applied_on": "2020-01-01"},          # date before 'applied'
    {"status": "applied", "applied_on": "2999-01-01"},             # future
    {"status": "applied", "applied_on": "not-a-date"},
    {"status": "submitted"},                                       # not a status: EduPath cannot submit
    {"status": ""}, {"notes": "x" * 2001}, {"personal_deadline": "31/12/2030"}, {"extra": 1},
])
def test_create_validation(world, opps, body):
    r = track(world.student, opps["a"], **body)
    assert r.status_code == 422, (body, r.json)
    assert ApplicationTracker.query.count() == 0


def test_create_trims_notes_and_stores_personal_deadline(world, opps):
    d = track(world.student, opps["a"], notes="  ask referee  ", personal_deadline=D(5).isoformat()).json["data"]
    assert d["notes"] == "ask referee" and d["personal_deadline"] == D(5).isoformat()


# ================================================================================================ applications: update
def test_full_status_journey_is_recorded_in_order(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    url = f"{APPS}/{tid}"
    for status, note in [("planning_to_apply", "CV first"), ("applied", "sent via portal"),
                         ("under_review", None), ("accepted", "offer letter received")]:
        r = world.student.patch(url, json={"status": status, **({"note": note} if note else {})})
        assert r.status_code == 200 and r.json["data"]["status"] == status
    d = world.student.get(url).json["data"]
    assert [(h["from_status"], h["to_status"], h["note"]) for h in d["history"]] == [
        (None, "interested", "Started tracking"), ("interested", "planning_to_apply", "CV first"),
        ("planning_to_apply", "applied", "sent via portal"), ("applied", "under_review", None),
        ("under_review", "accepted", "offer letter received")]
    assert d["applied_on"] == opp_svc.today().isoformat(), "moving to 'applied' stamps today unless a date is given"
    assert d["status_label"] == "Accepted (self-reported)"


def test_cannot_skip_applied(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    for target in ("under_review", "accepted", "rejected"):
        r = world.student.patch(f"{APPS}/{tid}", json={"status": target})
        assert r.status_code == 409 and r.json["error"]["code"] == "invalid_transition"
    t = db.session.get(ApplicationTracker, tid)
    assert t.status == "interested" and len(t.history) == 1


def test_setting_the_same_status_adds_no_history(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    r = world.student.patch(f"{APPS}/{tid}", json={"status": "interested", "note": "still keen"})
    assert r.status_code == 200 and len(r.json["data"]["history"]) == 1


def test_correcting_a_mistake_by_moving_back_is_allowed_and_recorded(world, opps):
    tid = track(world.student, opps["a"], status="applied").json["data"]["id"]
    r = world.student.patch(f"{APPS}/{tid}", json={"status": "planning_to_apply", "note": "marked too early"})
    assert r.status_code == 200
    assert [h["to_status"] for h in r.json["data"]["history"]] == ["applied", "planning_to_apply"]


def test_applied_on_can_be_set_with_the_status_or_corrected_later(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    d = world.student.patch(f"{APPS}/{tid}", json={"status": "applied", "applied_on": D(-3).isoformat()}).json["data"]
    assert d["applied_on"] == D(-3).isoformat()
    d = world.student.patch(f"{APPS}/{tid}", json={"applied_on": D(-4).isoformat()}).json["data"]
    assert d["applied_on"] == D(-4).isoformat() and len(d["history"]) == 2
    assert world.student.patch(f"{APPS}/{tid}", json={"applied_on": "2999-01-01"}).status_code == 422


def test_applied_on_refused_while_status_is_before_applied(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    assert world.student.patch(f"{APPS}/{tid}", json={"applied_on": D(-1).isoformat()}).status_code == 422
    assert world.student.patch(f"{APPS}/{tid}", json={"status": "planning_to_apply",
                                                      "applied_on": D(-1).isoformat()}).status_code == 422


def test_notes_and_personal_deadline_update_and_clear(world, opps):
    tid = track(world.student, opps["a"], notes="first", personal_deadline=D(3).isoformat()).json["data"]["id"]
    d = world.student.patch(f"{APPS}/{tid}", json={"notes": "second"}).json["data"]
    assert d["notes"] == "second" and d["personal_deadline"] == D(3).isoformat() and len(d["history"]) == 1
    d = world.student.patch(f"{APPS}/{tid}", json={"notes": None, "personal_deadline": None}).json["data"]
    assert d["notes"] is None and d["personal_deadline"] is None


@pytest.mark.parametrize("body", [{}, {"note": "orphan"}, {"status": None}, {"status": "submitted"},
                                  {"status": "applied", "note": "x" * 501}, {"opportunity_id": 2},
                                  {"user_id": 1}, {"id": 5}, {"applied_on": "yesterday"}])
def test_update_validation_and_mass_assignment_are_refused(world, opps, body):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    r = world.student.patch(f"{APPS}/{tid}", json=body)
    assert r.status_code == 422, (body, r.json)
    t = db.session.get(ApplicationTracker, tid)
    assert t.user_id == uid() and t.opportunity_id == opps["a"].id and t.status == "interested"


def test_tracker_survives_and_stays_editable_after_the_opportunity_is_withdrawn(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    opps["a"].status = opps["a"].publication_status = "archived"
    db.session.commit()
    d = world.student.get(f"{APPS}/{tid}").json["data"]
    assert d["opportunity"] == {"id": opps["a"].id, "title": "Alpha Internship", "availability": "unavailable"}
    r = world.student.patch(f"{APPS}/{tid}", json={"status": "applied"})
    assert r.status_code == 200, "the student's own record must remain theirs to maintain"


# ================================================================================================ ownership (IDOR)
def test_other_students_cannot_read_change_or_delete_my_application(world, opps, other):
    tid = track(world.student, opps["a"], notes="private").json["data"]["id"]
    url = f"{APPS}/{tid}"
    assert other.get(url).status_code == 404
    assert other.patch(url, json={"status": "applied"}).status_code == 404
    assert other.patch(url, json={"notes": "hacked"}).status_code == 404
    assert other.delete(url).status_code == 404
    assert other.get(APPS).json["data"] == []
    t = db.session.get(ApplicationTracker, tid)
    assert t.status == "interested" and t.notes == "private" and len(t.history) == 1
    # a missing id and someone else's id are indistinguishable (no existence leak)
    assert other.get(f"{APPS}/99999").json == other.get(url).json


def test_application_ids_are_not_a_way_to_probe_other_students(world, opps, other):
    for k in ("a", "b"):
        track(world.student, opps[k])
    assert [other.get(f"{APPS}/{i}").status_code for i in range(1, 6)] == [404] * 5


# ================================================================================================ list + delete
def test_list_filter_counts_and_pagination(world, opps):
    ids = {}
    for k, st in (("a", "interested"), ("b", "applied"), ("c", "planning_to_apply")):
        ids[k] = track(world.student, opps[k], status=st).json["data"]["id"]
    r = world.student.get(APPS)
    assert r.status_code == 200 and r.json["meta"]["total"] == 3
    assert r.json["meta"]["counts_by_status"] == {"interested": 1, "planning_to_apply": 1, "applied": 1,
                                                  "under_review": 0, "accepted": 0, "rejected": 0}
    assert [i["status"] for i in world.student.get(APPS + "?status=applied").json["data"]] == ["applied"]
    assert world.student.get(APPS + "?status=accepted").json["data"] == []
    p = world.student.get(APPS + "?per_page=2").json
    assert len(p["data"]) == 2 and p["meta"]["pages"] == 2 and p["meta"]["counts_by_status"]["applied"] == 1


def test_list_counts_are_unaffected_by_filters_and_other_students(world, opps, other):
    track(world.student, opps["a"], status="interested")
    track(other, opps["a"], status="interested")
    track(other, opps["b"], status="interested")
    m = world.student.get(APPS + "?status=applied").json["meta"]
    assert m["total"] == 0 and m["counts_by_status"]["interested"] == 1


def test_list_sort_by_deadline_uses_personal_deadline_first_and_puts_undated_last(world, opps):
    track(world.student, opps["a"])                                   # opportunity deadline +10
    track(world.student, opps["b"], personal_deadline=D(2).isoformat())  # personal +2 (opp +40)
    track(world.student, opps["c"])                                   # no deadline anywhere
    titles = [i["opportunity"]["title"] for i in world.student.get(APPS + "?sort=deadline").json["data"]]
    assert titles == ["Beta Scholarship", "Alpha Internship", "Gamma Workshop"]


def test_list_default_order_is_most_recently_updated(world, opps):
    a = track(world.student, opps["a"]).json["data"]["id"]
    track(world.student, opps["b"])
    world.student.patch(f"{APPS}/{a}", json={"notes": "touched"})
    assert [i["id"] for i in world.student.get(APPS).json["data"]][0] == a


@pytest.mark.parametrize("qs", ["status=submitted", "sort=priority", "page=0", "per_page=500", "x=1"])
def test_application_query_validation(world, qs):
    assert world.student.get(f"{APPS}?{qs}").status_code == 422


def test_delete_removes_record_and_history_but_not_the_opportunity(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    world.student.patch(f"{APPS}/{tid}", json={"status": "applied"})
    assert ApplicationStatusHistory.query.count() == 2
    assert world.student.delete(f"{APPS}/{tid}").json["data"] == {"id": tid, "deleted": True}
    assert world.student.get(f"{APPS}/{tid}").status_code == 404
    assert ApplicationTracker.query.count() == 0 and ApplicationStatusHistory.query.count() == 0
    assert db.session.get(Opportunity, opps["a"].id) is not None
    assert world.student.delete(f"{APPS}/{tid}").status_code == 404
    assert track(world.student, opps["a"]).status_code == 201, "can start tracking again after deleting"


def test_account_level_cascade_removes_student_data(world, opps):
    save(world.student, opps["a"])
    track(world.student, opps["a"])
    if db.engine.dialect.name == "sqlite":  # SQLite enforces foreign keys only when asked; MySQL always does
        db.session.execute(db.text("PRAGMA foreign_keys=ON"))
    db.session.delete(db.session.get(User, uid()))
    db.session.commit()
    assert SavedOpportunity.query.count() == 0 and ApplicationTracker.query.count() == 0


# ================================================================================================ audit
def test_application_changes_are_audited_without_note_text(world, opps):
    tid = track(world.student, opps["a"]).json["data"]["id"]
    world.student.patch(f"{APPS}/{tid}", json={"status": "applied", "note": "private note text"})
    world.student.patch(f"{APPS}/{tid}", json={"notes": "no status change"})
    world.student.delete(f"{APPS}/{tid}")
    rows = AuditLog.query.filter(AuditLog.action.like("application.%")).order_by(AuditLog.id).all()
    assert [r.action for r in rows] == ["application.track", "application.status", "application.delete"]
    assert all(r.actor_id == uid() and r.entity_id == tid for r in rows)
    assert "private note text" not in str([r.detail for r in rows])


# ================================================================================================ performance
def _count(fn):
    n = {"q": 0}
    hook = lambda *a, **k: n.__setitem__("q", n["q"] + 1)  # noqa: E731
    event.listen(db.engine, "before_cursor_execute", hook)
    try:
        fn()
    finally:
        event.remove(db.engine, "before_cursor_execute", hook)
    return n["q"]


def test_list_query_counts_do_not_grow_with_the_number_of_items(world):
    def fill(lo, hi):
        for i in range(lo, hi):
            o = add_opp(f"Bulk item {i:02d}", "internship", provider_name=f"P{i}")
            save(world.student, o)
            track(world.student, o)

    def both():
        db.session.expire_all()
        assert world.student.get(SAVED + "?per_page=100").status_code == 200
        assert world.student.get(APPS + "?per_page=100").status_code == 200

    fill(0, 3)
    small = _count(both)
    fill(3, 33)
    large = _count(both)
    assert large == small, f"queries grew with item count: 3 items -> {small}, 33 items -> {large}"


# ================================================================================================ rate limiting
@pytest.fixture()
def limited():
    from app.config import TestingConfig as T
    keys = ("RATELIMIT_ENABLED", "RATELIMIT_LOGIN", "RATELIMIT_REGISTER", "RATELIMIT_PASSWORD_RESET",
            "RATELIMIT_TRACKING")
    saved = {k: getattr(T, k) for k in keys}
    T.RATELIMIT_ENABLED = True
    T.RATELIMIT_LOGIN = T.RATELIMIT_REGISTER = T.RATELIMIT_PASSWORD_RESET = "10000 per minute"
    T.RATELIMIT_TRACKING = "3 per minute"
    yield
    for k, v in saved.items():
        setattr(T, k, v)


def test_write_endpoints_are_rate_limited_but_reads_are_not(limited, world, opps):
    codes = [world.student.post(SAVED, json={"opportunity_id": opps["a"].id}).status_code for _ in range(5)]
    assert codes == [201, 200, 200, 429, 429]
    assert [world.student.get(SAVED).status_code for _ in range(6)] == [200] * 6
    assert world.student.post(APPS, json={"opportunity_id": opps["a"].id}).status_code == 201  # own budget


def test_same_second_ordering_is_deterministic(world, opps):
    """MySQL DATETIME has whole-second precision, so rows created within one second share a timestamp. Force that
    situation on any database and require insertion order (oldest first / newest first) to stay correct."""
    from datetime import datetime
    for k in ("a", "b", "c"):
        save(world.student, opps[k])
    tid = track(world.student, opps["a"]).json["data"]["id"]
    for st in ("planning_to_apply", "applied"):
        assert world.student.patch(f"{APPS}/{tid}", json={"status": st}).status_code == 200
    same = datetime(2026, 1, 1, 12, 0, 0)
    db.session.query(SavedOpportunity).update({"created_at": same})
    db.session.query(ApplicationStatusHistory).update({"created_at": same})
    db.session.commit()
    titles = lambda qs: [i["opportunity"]["title"] for i in world.student.get(SAVED + qs).json["data"]]  # noqa: E731
    assert titles("?sort=saved_at&order=asc") == ["Alpha Internship", "Beta Scholarship", "Gamma Workshop"]
    assert titles("?sort=saved_at&order=desc") == ["Gamma Workshop", "Beta Scholarship", "Alpha Internship"]
    hist = world.student.get(f"{APPS}/{tid}").json["data"]["history"]
    assert [h["to_status"] for h in hist] == ["interested", "planning_to_apply", "applied"]
