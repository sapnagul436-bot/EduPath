"""GET /api/v1/auth/session: the error-free "who am I?" used by every page."""
from .opp_helpers import world  # noqa: F401

URL = "/api/v1/auth/session"


def test_visitor_gets_a_200_not_a_401(world):
    r = world.anon.get(URL)
    assert r.status_code == 200 and r.json["data"] == {"authenticated": False, "user": None}


def test_signed_in_user_gets_profile_and_permissions(world):
    d = world.student.get(URL).json["data"]
    assert d["authenticated"] is True and d["user"]["email"] == "stud@example.com"
    assert d["user"]["role"] == "student" and isinstance(d["user"]["permissions"], list)
    assert world.sa.get(URL).json["data"]["user"]["permissions"] == ["*"]


def test_me_still_refuses_visitors(world):
    assert world.anon.get("/api/v1/auth/me").status_code == 401


def test_session_response_matches_me_for_the_same_user(world):
    assert world.student.get(URL).json["data"]["user"] == world.student.get("/api/v1/auth/me").json["data"]
