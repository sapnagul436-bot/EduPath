"""Thin, safe client for the EduPath REST API used by the Streamlit analytics app.

The analytics app never opens the database. It signs in through the same ``/api/v1`` endpoints as the
web app, so every row it can see is already scoped by the server (a university admin only receives
their own university, a reviewer only their own review actions, and so on). The password is used for
one login request and is not kept; the session cookie lives only in memory.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Optional

DEFAULT_BASE_URL = "http://localhost:5000"
EXPORT_FORMATS = ("csv", "xlsx")


class ApiError(Exception):
    """An API call failed; ``status`` is the HTTP status (0 = could not connect)."""

    def __init__(self, message: str, status: int = 0, code: str = ""):
        super().__init__(message)
        self.status, self.code = status, code


class RequestsTransport:
    """Default transport: a ``requests`` session that keeps cookies and never follows redirects blindly."""

    def __init__(self, base_url: str, timeout: float = 20.0):
        import requests
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def __call__(self, method: str, path: str, *, json=None, params=None, headers=None):
        import requests
        try:
            r = self.session.request(method, self.base_url + path, json=json, params=params,
                                     headers=headers, timeout=self.timeout, allow_redirects=False)
        except requests.RequestException as exc:  # connection refused, DNS, timeout
            raise ApiError(f"Cannot reach the EduPath API at {self.base_url}: {exc.__class__.__name__}") from exc
        return r.status_code, r.content, dict(r.headers)


Transport = Callable[..., tuple]


class EduPathClient:
    def __init__(self, base_url: Optional[str] = None, transport: Optional[Transport] = None):
        self.base_url = (base_url or os.environ.get("EDUPATH_API_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._t = transport or RequestsTransport(self.base_url)
        self._csrf: Optional[str] = None
        self.user: Optional[dict] = None

    # -- plumbing -------------------------------------------------------------------------------
    def _call(self, method, path, *, json=None, params=None, write=False):
        headers = {"Accept": "application/json"}
        if write:
            headers["X-CSRFToken"] = self._token()
        status, body, resp_headers = self._t(method, path, json=json, params=params, headers=headers)
        return status, body, resp_headers

    def _token(self) -> str:
        if self._csrf is None:
            status, body, _ = self._t("GET", "/api/v1/auth/csrf", json=None, params=None,
                                      headers={"Accept": "application/json"})
            self._csrf = self._parse(status, body)["data"]["csrf_token"]
        return self._csrf

    @staticmethod
    def _parse(status: int, body: bytes) -> dict:
        import json as _json
        try:
            payload = _json.loads(body.decode("utf-8")) if body else {}
        except ValueError:
            raise ApiError(f"Unexpected non-JSON response (HTTP {status}).", status)
        if status >= 400 or payload.get("success") is False:
            err = payload.get("error") or {}
            raise ApiError(err.get("message") or f"Request failed (HTTP {status}).", status, err.get("code", ""))
        return payload

    # -- auth -----------------------------------------------------------------------------------
    def login(self, email: str, password: str) -> dict:
        if not email or not password:
            raise ApiError("Enter your email and password.", 0, "validation_error")
        status, body, _ = self._call("POST", "/api/v1/auth/login", json={"email": email, "password": password},
                                     write=True)
        data = self._parse(status, body)["data"]
        self.user = data.get("user") or data
        self._csrf = None  # the session rotated on login: fetch a fresh token for later writes
        return self.user

    def logout(self) -> None:
        try:
            status, body, _ = self._call("POST", "/api/v1/auth/logout", write=True)
        finally:
            self.user, self._csrf = None, None

    # -- data -----------------------------------------------------------------------------------
    def overview(self) -> dict:
        status, body, _ = self._call("GET", "/api/v1/analytics/overview")
        return self._parse(status, body)["data"]

    def catalogue(self) -> list:
        status, body, _ = self._call("GET", "/api/v1/reports")
        return self._parse(status, body)["data"]

    def report(self, key: str, date_from: str = "", date_to: str = "") -> dict:
        """A report as JSON: ``{columns, rows, ...}``."""
        status, body, _ = self._call("GET", f"/api/v1/reports/{key}", params=self._params("json", date_from, date_to))
        return self._parse(status, body)["data"]

    def export(self, key: str, fmt: str, date_from: str = "", date_to: str = "") -> tuple:
        """Download a report file; returns ``(bytes, filename, truncated)``."""
        if fmt not in EXPORT_FORMATS:
            raise ApiError(f"Unsupported export format: {fmt}", 0, "validation_error")
        status, body, headers = self._call("GET", f"/api/v1/reports/{key}",
                                           params=self._params(fmt, date_from, date_to))
        if status >= 400:
            self._parse(status, body)  # raises with the server's message
        low = {k.lower(): v for k, v in headers.items()}
        disp = low.get("content-disposition", "")
        name = disp.split("filename=")[-1].strip('"; ') if "filename=" in disp else f"edupath-{key}.{fmt}"
        return body, name, low.get("x-report-truncated", "false").lower() == "true"

    @staticmethod
    def _params(fmt, date_from, date_to) -> dict:
        p = {"format": fmt}
        if date_from:
            p["from"] = date_from
        if date_to:
            p["to"] = date_to
        return p
