"""Regression coverage for interrupted responses and invalid transport budgets."""
import pytest

from fabric_report_deployer.errors import ValidationError
from fabric_report_deployer.http import FabricClient, Response

@pytest.mark.parametrize("kwargs", [{"timeout": 0}, {"timeout": float("inf")},
    {"lro_timeout": -1}, {"max_wait": float("nan")}, {"max_attempts": 0},
    {"max_attempts": True}, {"max_attempts": 11}])
def test_invalid_transport_budgets_are_rejected(kwargs):
    from conftest import Auth
    with pytest.raises(ValidationError):
        FabricClient(Auth(), **kwargs)


def test_http_request_timeout_does_not_retry_mutation():
    from conftest import Auth, IDS, QueueTransport
    from fabric_report_deployer.errors import OutcomeUnknown
    transport = QueueTransport([Response(408, {}, b"")])
    client = FabricClient(Auth(), transport=transport, write_enabled=True)
    with pytest.raises(OutcomeUnknown):
        client.create_report(IDS["workspace"], "Test", {"parts": []})
    assert len(transport.calls) == 1


def test_incomplete_http_body_becomes_transport_failure(monkeypatch):
    from http.client import IncompleteRead
    from types import SimpleNamespace
    from fabric_report_deployer.http import TransportFailure, UrllibTransport
    import urllib.request

    def incomplete(*args, **kwargs):
        raise IncompleteRead(b"private response fragment")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: SimpleNamespace(open=incomplete))
    with pytest.raises(TransportFailure) as error:
        UrllibTransport().request("GET", "https://api.fabric.microsoft.com/v1/workspaces", {}, None, 1)
    assert "private response" not in str(error.value)
