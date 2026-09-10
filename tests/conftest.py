from __future__ import annotations

import base64
import copy
import socket
import urllib.parse
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest

from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.config import Target
from fabric_report_deployer.contract import ModelContract
from fabric_report_deployer.http import FabricClient, Response, TransportFailure
from fabric_report_deployer.util import canonical, json_loads, read_json

ROOT = Path(__file__).resolve().parents[1]
IDS = {name: str(uuid5(NAMESPACE_URL, "fabric-report-deployer/unit-tests/" + name))
       for name in ("tenant", "workspace", "model", "report", "operation", "other")}


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Unit tests must not open network connections.")
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.fixture
def artifact():
    return Artifact.from_directory(ROOT / "examples/Synthetic.Report")


@pytest.fixture
def contract():
    return ModelContract.load(ROOT / "examples/model-contract.json")


@pytest.fixture
def target():
    return Target(IDS["tenant"], IDS["workspace"], IDS["model"], "test", display_name="Test report")


class Auth:
    def token(self):
        return "unit-test-not-a-real-token"


class QueueTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, body, timeout))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class MemoryTransport:
    """A deterministic API-contract double, not evidence of actual Fabric compatibility."""

    def __init__(self):
        self.calls = []
        self.reports = {}
        self.model = read_json(ROOT / "examples/Synthetic.SemanticModel/model.bim")
        self.fail_write_after_accept = False
        self.alter_after_write = False
        self.fail_listing = False

    @property
    def writes(self):
        return [c for c in self.calls if c[0] == "POST" and not c[1].endswith("getDefinition")]

    def request(self, method, url, headers, body, timeout):
        path = urllib.parse.urlsplit(url).path
        payload = json_loads(body) if body else None
        self.calls.append((method, path, payload))
        prefix = "/v1/workspaces/" + IDS["workspace"]
        if method == "GET" and path == prefix:
            return Response(200, {}, canonical({"id": IDS["workspace"], "displayName": "Disposable test"}))
        if method == "GET" and path == prefix + "/semanticModels/" + IDS["model"]:
            return Response(200, {}, canonical({"id": IDS["model"], "type": "SemanticModel"}))
        if method == "POST" and path.endswith("/semanticModels/" + IDS["model"] + "/getDefinition"):
            return Response(200, {}, canonical({"definition": {"format": "TMSL", "parts": [{
                "path": "model.bim", "payloadType": "InlineBase64",
                "payload": base64.b64encode(canonical(self.model)).decode()}]}}))
        if path == prefix + "/reports" and method == "GET":
            if self.fail_listing:
                return Response(403, {}, b'{}')
            return Response(200, {}, canonical({"value": [self._item(i) for i in self.reports]}))
        if path == prefix + "/reports" and method == "POST":
            self.reports[IDS["report"]] = copy.deepcopy(payload)
            self._after(IDS["report"])
            return Response(201, {}, canonical(self._item(IDS["report"])))
        for identifier in self.reports:
            if path == prefix + "/reports/" + identifier and method == "GET":
                return Response(200, {}, canonical(self._item(identifier)))
            if path == prefix + "/reports/" + identifier + "/getDefinition" and method == "POST":
                return Response(200, {}, canonical({"definition": self.reports[identifier]["definition"]}))
            if path == prefix + "/reports/" + identifier + "/updateDefinition" and method == "POST":
                self.reports[identifier]["definition"] = copy.deepcopy(payload["definition"])
                self._after(identifier)
                return Response(200, {}, b"")
        return Response(404, {}, b'{}')

    def _item(self, identifier):
        return {"id": identifier, "type": "Report", "workspaceId": IDS["workspace"],
                "displayName": self.reports[identifier]["displayName"]}

    def _after(self, identifier):
        if self.alter_after_write:
            artifact = Artifact.from_definition(self.reports[identifier]["definition"])
            self.reports[identifier]["definition"] = changed(artifact, "Unexpected server change").definition()
        if self.fail_write_after_accept:
            raise TransportFailure("A response was lost after the server stored the write.")


def changed(artifact, name="Changed title"):
    parts = dict(artifact.parts)
    key = "definition/pages/price_overview/page.json"
    page = artifact.json(key)
    page["displayName"] = name
    parts[key] = canonical(page)
    return Artifact(parts)


@pytest.fixture
def memory():
    return MemoryTransport()


@pytest.fixture
def client(memory):
    return FabricClient(Auth(), transport=memory, write_enabled=True, sleep=lambda _: None)
