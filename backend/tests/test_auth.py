from app.extensions import db
from app.models import PasswordResetToken, User

from .conftest import login, make_user, student_payload


def test_register_student_logs_in_and_hashes_password(client, academic):
    r = client.post("/api/v1/auth/register", json=student_payload(academic["a"]))
    assert r.status_code == 201, r.json
    assert r.json["data"]["role"] == "student"
    assert client.get("/api/v1/auth/me").json["data"]["email"] == "ayesha@example.com"
    u = User.query.filter_by(email="ayesha@example.com").one()
    assert u.password_hash != "Passw0rdX" and u.password_hash.startswith("pbkdf2:")
    assert u.check_password("Passw0rdX") and not u.check_password("wrong")


def test_register_validation_errors(client, academic):
    ids = academic["a"]
    assert client.post("/api/v1/auth/register", json=student_payload(ids, password="short")).status_code == 422
    assert client.post("/api/v1/auth/register", json=student_payload(ids, email="not-an-email")).status_code == 422
    assert client.post("/api/v1/auth/register", json=student_payload(ids, degree_level="wizard")).status_code == 422
    assert client.post("/api/v1/auth/register", json=student_payload(ids, semester=None)).status_code == 422
    assert client.post("/api/v1/auth/register", json=student_payload(ids, cgpa=4.5)).status_code == 422
    assert client.post("/api/v1/auth/register", data="nope", content_type="application/json").status_code in (400, 422)


def test_register_rejects_inconsistent_academic_chain(client, academic):
    a, b = academic["a"], academic["b"]
    # department of university B with university A
    r = client.post("/api/v1/auth/register", json=student_payload(a, department_id=b["cs"], programme_id=b["bscs"]))
    assert r.status_code == 422 and r.json["error"]["code"] == "invalid_academic_chain"
    # programme from another department
    r = client.post("/api/v1/auth/register", json=student_payload(a, programme_id=a["mba"]))
    assert r.status_code == 422
    # campus of another university
    r = client.post("/api/v1/auth/register", json=student_payload(a, campus_id=b["campus"]))
    assert r.status_code == 422


def test_duplicate_email_case_insensitive(client, academic):
    assert client.post("/api/v1/auth/register", json=student_payload(academic["a"])).status_code == 201
    r = client.post("/api/v1/auth/register", json=student_payload(academic["a"], email="AYESHA@example.com"))
    assert r.status_code == 409


def test_login_logout_and_invalid_credentials(client, academic):
    make_user("s@example.com", "student")
    assert login(client, "s@example.com", "bad").status_code == 401
    assert login(client, "nobody@example.com").status_code == 401
    assert login(client, "s@example.com").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_unauthenticated_routes_are_401(client):
    for path in ("/api/v1/auth/me", "/api/v1/students/me"):
        assert client.get(path).status_code == 401


def test_account_lockout_after_repeated_failures(client):
    make_user("lock@example.com", "student")
    for _ in range(5):
        assert login(client, "lock@example.com", "wrong").status_code == 401
    r = login(client, "lock@example.com")  # correct password but locked
    assert r.status_code == 423


def test_suspended_user_cannot_login(client):
    u = make_user("sus@example.com", "student")
    u.status = "inactive"
    db.session.commit()
    assert login(client, "sus@example.com").status_code == 403


def test_password_reset_flow_and_no_enumeration(client, monkeypatch):
    make_user("r@example.com", "student")
    ok_resp = client.post("/api/v1/auth/password-reset/request", json={"email": "r@example.com"})
    none_resp = client.post("/api/v1/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert ok_resp.status_code == none_resp.status_code == 200
    assert ok_resp.json == none_resp.json
    assert PasswordResetToken.query.count() == 1

    # Raw token is never stored; craft a known one to test confirm.
    import hashlib
    from datetime import timedelta
    from app.models.base import utcnow
    tok = PasswordResetToken.query.one()
    raw = "known-token-value-123456"
    tok.token_hash = hashlib.sha256(raw.encode()).hexdigest()
    db.session.commit()

    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": raw, "password": "short"}).status_code == 422
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": "bogus-token-123456", "password": "NewPassw0rd"}).status_code == 400
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": raw, "password": "NewPassw0rd"}).status_code == 200
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": raw, "password": "Another1234"}).status_code == 400  # single use
    assert login(client, "r@example.com", "NewPassw0rd").status_code == 200

    tok2 = PasswordResetToken(user_id=tok.user_id, token_hash=hashlib.sha256(b"expired-token-9999").hexdigest(),
                              expires_at=utcnow() - timedelta(minutes=1))
    db.session.add(tok2)
    db.session.commit()
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": "expired-token-9999", "password": "NewPassw0rd1"}).status_code == 400


def test_change_password(client):
    make_user("c@example.com", "student")
    login(client, "c@example.com")
    assert client.post("/api/v1/auth/change-password", json={"current_password": "nope1234", "new_password": "Brandn3wPass"}).status_code == 400
    assert client.post("/api/v1/auth/change-password", json={"current_password": "Passw0rdX", "new_password": "Brandn3wPass"}).status_code == 200
    client.post("/api/v1/auth/logout")
    assert login(client, "c@example.com", "Brandn3wPass").status_code == 200


def test_register_organization(client):
    r = client.post("/api/v1/auth/register-organization", json={
        "contact_name": "Org Person", "email": "org@example.com", "password": "Passw0rdX",
        "organization_name": "Fictional Labs", "evidence_url": "https://example.com/about"})
    assert r.status_code == 201
    assert r.json["data"]["organization"]["verification_status"] == "unverified"
    assert r.json["data"]["user"]["role"] == "organization"


def test_security_headers_and_error_envelope(client):
    r = client.get("/api/v1/auth/me")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    assert r.json["success"] is False and r.json["error"]["code"] == "unauthenticated"
    assert client.get("/api/v1/nope").json["error"]["code"] == "http_404"
