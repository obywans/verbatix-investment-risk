"""HTTP client for the REST API. Holds the token in memory only; never logs it or the password."""

import os
from typing import Any

import httpx

DEFAULT_URL = "http://localhost:8010"
DEFAULT_TIMEOUT = 60.0


class ApiError(Exception):
    """An error with a message that is safe and clear enough to show to an AI client."""


def _detail(r: httpx.Response) -> str:
    try:
        d = r.json().get("detail")
    except (ValueError, AttributeError):
        d = None
    if isinstance(d, list):  # FastAPI 422: list of {loc, msg}
        d = "; ".join(f"{'.'.join(str(x) for x in e.get('loc', [])[1:])}: {e.get('msg')}" for e in d if isinstance(e, dict))
    return str(d) if d else r.text[:200]


class Api:
    def __init__(self, base_url: str | None = None, token: str | None = None, email: str | None = None, password: str | None = None, http: httpx.AsyncClient | None = None):
        self.base_url = (base_url or os.environ.get("VERBATIX_API_URL") or DEFAULT_URL).rstrip("/")
        self._token = token if token is not None else os.environ.get("VERBATIX_API_TOKEN") or None
        self._email = email if email is not None else os.environ.get("VERBATIX_API_EMAIL") or None
        self._password = password if password is not None else os.environ.get("VERBATIX_API_PASSWORD") or None
        self._static_token = bool(self._token)  # a fixed token cannot be refreshed
        self._http = http or httpx.AsyncClient(base_url=self.base_url, timeout=DEFAULT_TIMEOUT)

    async def _login(self) -> None:
        if not (self._email and self._password):
            raise ApiError("Not authenticated. Set VERBATIX_API_TOKEN, or VERBATIX_API_EMAIL and VERBATIX_API_PASSWORD, in the MCP server environment.")
        try:
            r = await self._http.post("/api/auth/login", json={"email": self._email, "password": self._password})
        except httpx.HTTPError as e:
            raise self._unreachable(e) from None
        if r.status_code != 200:
            raise ApiError(f"Login failed (HTTP {r.status_code}): {_detail(r)}. Check VERBATIX_API_EMAIL and VERBATIX_API_PASSWORD.")
        self._token = r.json()["access_token"]

    def _unreachable(self, e: Exception) -> ApiError:
        if isinstance(e, httpx.TimeoutException):
            return ApiError(f"The API at {self.base_url} did not answer in time ({type(e).__name__}). Ingestion can take minutes: retry, or check the API.")
        return ApiError(f"Cannot reach the API at {self.base_url} ({type(e).__name__}). Check VERBATIX_API_URL and that the API runs.")

    async def request(self, method: str, path: str, *, timeout: float | None = None, **kw: Any) -> httpx.Response:
        for attempt in (1, 2):
            if not self._token:
                await self._login()
            try:
                r = await self._http.request(method, path, headers={"Authorization": f"Bearer {self._token}"}, timeout=timeout or DEFAULT_TIMEOUT, **kw)
            except httpx.HTTPError as e:
                raise self._unreachable(e) from None
            if r.status_code == 401 and attempt == 1 and not self._static_token and self._email and self._password:
                self._token = None  # expired: log in again once
                continue
            break
        if r.status_code < 400:
            return r
        msg = _detail(r)
        s = r.status_code
        if s == 401:
            raise ApiError(f"Authentication failed (401): {msg}. The token is invalid or expired.")
        if s == 403:
            raise ApiError(f"Permission denied (403): {msg}. The API account has too low a role for this tool.")
        if s == 404:
            raise ApiError(f"Not found (404): {msg}")
        if s == 409:
            raise ApiError(f"Conflict (409): {msg}")
        if s == 422:
            raise ApiError(f"Invalid input (422): {msg}")
        if s in (502, 503):
            raise ApiError(f"Upstream or service problem ({s}): {msg}")
        raise ApiError(f"API error {s}: {msg}")

    async def json(self, method: str, path: str, **kw: Any) -> Any:
        return (await self.request(method, path, **kw)).json()

    async def aclose(self) -> None:
        await self._http.aclose()
