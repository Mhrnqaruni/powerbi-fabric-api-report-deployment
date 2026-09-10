"""Bounded standard-library HTTP transport and Fabric operation semantics."""

from __future__ import annotations

import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from typing import Any, Callable, Protocol
from uuid import uuid4

from . import __version__
from .auth import TokenProvider
from .errors import ApiError, AuthenticationError, OutcomeUnknown, ValidationError
from .util import MAX_TOTAL, canonical, json_loads, uuid_value

BASE = "https://api.fabric.microsoft.com/v1"


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes = b""

    def header(self, name: str) -> str | None:
        return next((v for k, v in self.headers.items() if k.lower() == name.lower()), None)

    def json(self) -> dict[str, Any]:
        value = json_loads(self.body)
        if not isinstance(value, dict):
            raise ApiError("API returned a non-object JSON response.")
        return value


class OperationFailed(ApiError):
    """The service explicitly reported an unsuccessful terminal operation state."""


class TransportFailure(Exception):
    """No response was established. The server might have received a request."""


class Transport(Protocol):
    def request(self, method: str, url: str, headers: dict[str, str],
                body: bytes | None, timeout: float) -> Response: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


class UrllibTransport:
    """TLS verification is enabled; redirects are rejected, including same-origin redirects."""

    def request(self, method: str, url: str, headers: dict[str, str],
                body: bytes | None, timeout: float) -> Response:
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        opener = urllib.request.build_opener(NoRedirect())
        deadline = time.monotonic() + timeout
        try:
            try:
                response = opener.open(request, timeout=timeout)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                length_header = response.headers.get("Content-Length")
                expected_length = None
                if length_header is not None:
                    if not re.fullmatch(r"[0-9]{1,12}", length_header):
                        raise TransportFailure("Invalid response length.")
                    expected_length = int(length_header)
                    if expected_length > MAX_TOTAL:
                        raise TransportFailure("Response limit exceeded.")
                chunks: list[bytes] = []
                size = 0
                # read1 returns after one buffered read rather than waiting to fill a
                # large buffer while a slow peer repeatedly resets a socket timeout.
                read = getattr(response, "read1", response.read)
                while True:
                    if time.monotonic() >= deadline:
                        raise TransportFailure("Response time budget exceeded.")
                    chunk = read(64 * 1024)
                    if time.monotonic() >= deadline:
                        raise TransportFailure("Response time budget exceeded.")
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_TOTAL or time.monotonic() > deadline:
                        raise TransportFailure("Response limit exceeded.")
                    chunks.append(chunk)
                if expected_length is not None and size != expected_length:
                    raise TransportFailure("Incomplete response body.")
                return Response(response.code, dict(response.headers), b"".join(chunks))
        except (urllib.error.URLError, OSError, TimeoutError, HTTPException):
            raise TransportFailure("HTTP transport failed.") from None


def fabric_url(url: str) -> str:
    if (not isinstance(url, str) or not url or url != url.strip()
            or any(ord(c) < 32 or ord(c) == 127 for c in url)):
        raise ValidationError("Rejected an untrusted Fabric API URL.")
    try:
        if any(part in {".", ".."} for part in urllib.parse.urlsplit(url).path.split("/")):
            raise ValidationError("Rejected path traversal in Fabric API URL.")
    except ValueError:
        raise ValidationError("Invalid Fabric API URL.") from None
    absolute = urllib.parse.urljoin(BASE + "/", url)
    parsed = urllib.parse.urlsplit(absolute)
    if (parsed.scheme != "https" or parsed.netloc != "api.fabric.microsoft.com"
            or not parsed.path.startswith("/v1/") or parsed.fragment
            or "\\" in absolute or any(ord(c) < 32 for c in absolute)
            or any(p in {".", ".."} for p in parsed.path.split("/"))
            or "%" in parsed.path):
        raise ValidationError("Rejected an untrusted Fabric API URL.")
    return absolute


def operation_url(url: str, expected_id: str | None = None, *, result: bool = False) -> str:
    absolute = fabric_url(url)
    parsed = urllib.parse.urlsplit(absolute)
    suffix = "/result" if result else ""
    match = re.fullmatch(r"/v1/operations/([0-9a-fA-F-]{36})" + suffix, parsed.path)
    if not match or parsed.query:
        raise ApiError("Invalid long-running operation URL.")
    identifier = uuid_value(match.group(1), "operation_id")
    if expected_id and identifier != expected_id:
        raise ApiError("Long-running operation identity changed.")
    return absolute


def retry_delay(response: Response, default: float) -> float:
    value = response.header("Retry-After")
    if value is None:
        return default
    if not re.fullmatch(r"[0-9]{1,8}", value):
        raise ApiError("Malformed Retry-After header; refusing to poll early.")
    return float(value)


class FabricClient:
    def __init__(self, auth: TokenProvider, *, transport: Transport | None = None,
                 write_enabled: bool = False, timeout: float = 30, lro_timeout: float = 900,
                 max_wait: float = 120, max_attempts: int = 4,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic,
                 on_operation: Callable[[str], None] | None = None) -> None:
        budgets = (timeout, lro_timeout, max_wait)
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) or value <= 0 for value in budgets):
            raise ValidationError("HTTP timeout budgets must be positive finite numbers.")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 10:
            raise ValidationError("Read attempts must be an integer between 1 and 10.")
        self.auth = auth
        self.transport = transport or UrllibTransport()
        self.write_enabled = write_enabled
        self.timeout = timeout
        self.lro_timeout = lro_timeout
        self.max_wait = max_wait
        self.max_attempts = max_attempts
        self.sleep = sleep
        self.clock = clock
        self.on_operation = on_operation
        self.last_operation: str | None = None
        # Optional engine guard, evaluated after authentication and before dispatch.
        self.before_write: Callable[[], None] | None = None

    def _wait(self, seconds: float, deadline: float | None = None) -> None:
        if seconds > self.max_wait or (deadline is not None and self.clock() + seconds >= deadline):
            raise ApiError("Server wait exceeds the operation budget; no early retry was sent.")
        self.sleep(seconds)
        if deadline is not None and self.clock() >= deadline:
            raise ApiError("Operation deadline exceeded; no further request was sent.")

    def _remaining(self, deadline: float | None) -> float:
        remaining = self.timeout if deadline is None else min(self.timeout, deadline - self.clock())
        if remaining <= 0:
            raise ApiError("Operation deadline exceeded; completion is not established.")
        return remaining

    def request(self, method: str, path: str, *, body: Any = None,
                mutating: bool = False, deadline: float | None = None) -> Response:
        if mutating and not self.write_enabled:
            raise ValidationError("This client is read-only; cloud mutation is disabled.")
        url = fabric_url(path)
        parsed = urllib.parse.urlsplit(url)
        identifier = r"[0-9a-fA-F-]{36}"
        readonly_post = re.fullmatch(r"/v1/workspaces/" + identifier
                                    + r"/(reports|semanticModels)/" + identifier + r"/getDefinition", parsed.path)
        write_post = re.fullmatch(r"/v1/workspaces/" + identifier + r"/reports(?:/"
                                 + identifier + r"/updateDefinition)?", parsed.path)
        if method not in {"GET", "POST"} or (method == "GET" and mutating):
            raise ValidationError("HTTP operation is outside this client's supported profile.")
        if method == "POST":
            if mutating and (not write_post or parsed.query):
                raise ValidationError("Unapproved report mutation endpoint.")
            if not mutating and (not readonly_post or body is not None
                                 or parsed.query not in {"", "format=PBIR", "format=TMSL"}):
                raise ValidationError("Only approved non-mutating definition POSTs are allowed in read mode.")
        attempts = 1 if mutating else self.max_attempts
        for attempt in range(attempts):
            self._remaining(deadline)
            headers = {"Authorization": "Bearer " + self.auth.token(),
                       "Content-Type": "application/json",
                       "User-Agent": "fabric-report-deployer/" + __version__,
                       "x-ms-client-request-id": str(uuid4())}
            if mutating and self.before_write is not None:
                self.before_write()
            try:
                response = self.transport.request(method, url, headers,
                                                  None if body is None else canonical(body),
                                                  self._remaining(deadline))
            except TransportFailure:
                if mutating:
                    raise OutcomeUnknown("Write outcome is unknown. Inspect the journal and remote target before retrying.") from None
                if attempt + 1 == attempts:
                    raise ApiError("Read request failed after bounded transport retries.") from None
                self._wait(float(2 ** attempt), deadline)
                continue
            if deadline is not None and self.clock() >= deadline and mutating:
                raise OutcomeUnknown("Write response arrived after its deadline. Reconcile before retrying.")
            self._remaining(deadline)
            if response.status in {200, 201, 202, 204}:
                if method == "GET" and response.status != 200:
                    raise ApiError("Unexpected read response status; no success is assumed.")
                return response
            if response.status == 401:
                raise AuthenticationError("Fabric rejected authentication. Check tenant, login and delegated scopes.")
            if not mutating and response.status in {429, 500, 502, 503, 504} and attempt + 1 < attempts:
                self._wait(retry_delay(response, float(2 ** attempt)), deadline)
                continue
            if mutating and (response.status == 408 or response.status >= 500):
                raise OutcomeUnknown("Timeout/server error after a write: its outcome is unknown. Reconcile before retrying.")
            request_id = response.header("request-id") or response.header("x-ms-request-id") or "unavailable"
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", request_id):
                request_id = "unavailable"
            raise ApiError(f"Fabric HTTP {response.status}; request_id={request_id}. Response body suppressed.")
        raise ApiError("Read retry budget exhausted.")

    def finish(self, response: Response, *, result_required: bool,
               mutating: bool = False) -> dict[str, Any]:
        try:
            return self._finish(response, result_required=result_required)
        except (OutcomeUnknown, OperationFailed):
            raise
        except (ApiError, ValidationError, AuthenticationError):
            if mutating:
                raise OutcomeUnknown("Write completion could not be established. Preserve the journal and reconcile the target.") from None
            raise

    def _finish(self, response: Response, *, result_required: bool) -> dict[str, Any]:
        if response.status != 202:
            if response.status not in ({200, 201} if result_required else {200}):
                raise ApiError("Unexpected operation completion status; no success is assumed.")
            return response.json() if result_required else {}
        identifier = response.header("x-ms-operation-id")
        if identifier:
            identifier = uuid_value(identifier, "operation_id")
        location = response.header("Location")
        if location:
            poll_url = operation_url(location, identifier)
            identifier = urllib.parse.urlsplit(poll_url).path.rsplit("/", 1)[-1].lower()
        elif identifier:
            poll_url = operation_url(f"{BASE}/operations/{identifier}")
        else:
            raise ApiError("202 response lacks a usable operation handle.")
        self.last_operation = identifier
        if self.on_operation:
            self.on_operation(identifier)
        deadline = self.clock() + self.lro_timeout
        current = response
        for _ in range(300):
            self._wait(retry_delay(current, 1.0), deadline)
            current = self.request("GET", poll_url, deadline=deadline)
            if current.status != 200:
                raise ApiError("Unexpected operation-state response status.")
            status = current.json().get("status")
            if status in {"Failed", "Canceled", "Cancelled"}:
                raise OperationFailed("Fabric operation reached an unsuccessful terminal state.")
            if status == "Succeeded":
                if not result_required:
                    return {}
                result_url = current.header("Location") or poll_url + "/result"
                result_url = operation_url(result_url, identifier, result=True)
                result = self.request("GET", result_url, deadline=deadline)
                if result.status != 200:
                    raise ApiError("Operation result is not yet available; no success was reported.")
                return result.json()
            if status not in {"NotStarted", "Running"}:
                raise ApiError("Unknown Fabric operation status; refusing to assume success.")
        raise ApiError("Long-running operation polling budget exhausted.")

    def get_workspace(self, workspace: str) -> dict[str, Any]:
        return self.request("GET", f"{BASE}/workspaces/{workspace}").json()

    def get_report(self, workspace: str, report: str) -> dict[str, Any]:
        return self.request("GET", f"{BASE}/workspaces/{workspace}/reports/{report}").json()

    def get_model(self, workspace: str, model: str) -> dict[str, Any]:
        return self.request("GET", f"{BASE}/workspaces/{workspace}/semanticModels/{model}").json()

    def report_definition(self, workspace: str, report: str) -> dict[str, Any]:
        response = self.request("POST", f"{BASE}/workspaces/{workspace}/reports/{report}/getDefinition?format=PBIR")
        value = self.finish(response, result_required=True).get("definition")
        if not isinstance(value, dict):
            raise ApiError("Definition response is missing its definition object.")
        return value

    def model_definition(self, workspace: str, model: str) -> dict[str, Any]:
        response = self.request("POST", f"{BASE}/workspaces/{workspace}/semanticModels/{model}/getDefinition?format=TMSL")
        value = self.finish(response, result_required=True).get("definition")
        if not isinstance(value, dict):
            raise ApiError("Definition response is missing its definition object.")
        return value

    def list_reports(self, workspace: str) -> list[dict[str, Any]]:
        endpoint = f"{BASE}/workspaces/{workspace}/reports"
        url = endpoint
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for _ in range(1000):
            page = self.request("GET", url).json()
            values = page.get("value")
            if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
                raise ApiError("Malformed report listing.")
            result.extend(values)
            for field in ("continuationToken", "continuationUri"):
                value = page.get(field)
                if value is not None and not isinstance(value, str):
                    raise ApiError("Malformed pagination metadata; listing is not complete.")
            token = page.get("continuationToken")
            if not token and page.get("continuationUri"):
                parsed = urllib.parse.urlsplit(fabric_url(page["continuationUri"]))
                if parsed.path != urllib.parse.urlsplit(endpoint).path:
                    raise ApiError("Pagination changed the target endpoint.")
                query = urllib.parse.parse_qs(parsed.query)
                if set(query) != {"continuationToken"} or len(query["continuationToken"]) != 1:
                    raise ApiError("Invalid pagination query.")
                token = query["continuationToken"][0]
            if not token:
                return result
            if not isinstance(token, str) or token in seen or len(token) > 8192:
                raise ApiError("Invalid or cyclic pagination token.")
            seen.add(token)
            url = endpoint + "?" + urllib.parse.urlencode({"continuationToken": token})
        raise ApiError("Pagination budget exhausted.")

    def create_report(self, workspace: str, name: str, definition: dict[str, Any]) -> str:
        response = self.request("POST", f"{BASE}/workspaces/{workspace}/reports",
                                body={"displayName": name, "definition": definition}, mutating=True)
        result = self.finish(response, result_required=True, mutating=True)
        try:
            return uuid_value(result["id"], "created report_id")
        except (KeyError, ValidationError):
            raise OutcomeUnknown("Creation returned no valid report ID. Reconcile before creating again.") from None

    def update_report(self, workspace: str, report: str, definition: dict[str, Any]) -> None:
        # Metadata is intentionally not updated. No .platform part is uploaded.
        response = self.request("POST", f"{BASE}/workspaces/{workspace}/reports/{report}/updateDefinition",
                                body={"definition": definition}, mutating=True)
        self.finish(response, result_required=False, mutating=True)
