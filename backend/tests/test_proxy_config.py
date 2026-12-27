"""Client IP handling behind a reverse proxy (rate limits are per IP, so this must be right)."""
from app import create_app


def _app(hops):
    from app.config import TestingConfig
    TestingConfig.TRUSTED_PROXY_HOPS = hops
    try:
        app = create_app("testing")
    finally:
        TestingConfig.TRUSTED_PROXY_HOPS = 0

    @app.get("/_ip")
    def _ip():
        from flask import request
        return {"ip": request.remote_addr, "scheme": request.scheme}
    return app


def test_forwarded_headers_are_ignored_by_default():
    r = _app(0).test_client().get("/_ip", headers={"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"})
    assert r.get_json() == {"ip": "127.0.0.1", "scheme": "http"}          # a spoofed header must not change the client IP


def test_one_trusted_proxy_sets_client_ip_and_scheme():
    r = _app(1).test_client().get("/_ip", headers={"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"})
    assert r.get_json() == {"ip": "203.0.113.9", "scheme": "https"}


def test_only_the_last_hop_is_trusted():
    r = _app(1).test_client().get("/_ip", headers={"X-Forwarded-For": "198.51.100.7, 203.0.113.9"})
    assert r.get_json()["ip"] == "203.0.113.9"                             # the client-supplied first entry is not believed
