"""One calendar for the whole application.

Deadlines are calendar dates. The database filters, the expiry job and the recommendation engine must all decide
"is this past its deadline?" using the same 'today', in the configured ``APP_TIMEZONE``. A mismatch (found while
building Phase 9: the engine used the server's local date, the app used UTC) makes an opportunity pass one check and
fail the other for several hours a day.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services import opportunities as svc
from app.services import recommendations as rec

from .opp_helpers import add_opp, world  # noqa: F401

EAST, WEST = "Pacific/Kiritimati", "Pacific/Pago_Pago"  # UTC+14 and UTC-11: always at least a calendar day apart


@pytest.mark.parametrize("zone", ["UTC", "Asia/Karachi", EAST, WEST])
def test_today_follows_app_timezone(app, zone):
    app.config["APP_TIMEZONE"] = zone
    assert svc.today() == datetime.now(ZoneInfo(zone)).date()


def test_default_timezone_is_the_first_universitys():
    from app.config import Config
    assert Config.APP_TIMEZONE == "Asia/Karachi"


def test_unknown_timezone_falls_back_to_utc_instead_of_crashing(app):
    app.config["APP_TIMEZONE"] = "Mars/Olympus_Mons"
    assert svc.today() == datetime.now(ZoneInfo("UTC")).date()


def test_engine_and_application_always_agree_on_today(app):
    for zone in ("UTC", "Asia/Karachi", EAST, WEST):
        app.config["APP_TIMEZONE"] = zone
        assert svc.make_engine().today() == svc.today()


def test_deadline_filter_and_engine_agree_across_timezones(world):
    """The same stored deadline is open in one timezone and closed in another - and both layers say the same thing."""
    app = world.anon.application
    app.config["APP_TIMEZONE"] = WEST
    deadline = svc.today()  # 'today' in UTC-11
    o = add_opp("Edge Of Day Programme", "internship", provider_name="Example", deadline=deadline)

    app.config["APP_TIMEZONE"] = WEST
    rows, _ = rec.candidate_pool()
    assert o.id in {r.id for r in rows}
    items, meta = rec.generate(_student(), mode="personalized", include_ineligible=True)
    assert o.id in {i["opportunity_id"] for i in items} and meta["excluded_reasons"].get("expired", 0) == 0

    app.config["APP_TIMEZONE"] = EAST  # the date there is already later: deadline has passed
    rows, _ = rec.candidate_pool()
    assert o.id not in {r.id for r in rows}
    items, _ = rec.generate(_student(), mode="personalized", include_ineligible=True)
    assert o.id not in {i["opportunity_id"] for i in items}
    r = world.anon.get("/api/v1/opportunities")  # public search uses the same calendar
    assert o.id not in {i["id"] for i in r.json["data"]}


def _student():
    from app.models import User
    return User.query.filter_by(email="stud@example.com").one()


def test_days_left_matches_the_application_calendar(world):
    add_opp("Ten Day Programme", "internship", provider_name="Example", deadline=svc.today() + timedelta(days=10))
    items, _ = rec.generate(_student(), mode="deadline", within_days=30)
    assert [i["days_left"] for i in items] == [10]
