import subprocess
from types import SimpleNamespace

import pytest

from fabric_report_deployer.auth import AzureCliTokenProvider
from fabric_report_deployer.errors import ApiError, AuthenticationError, OutcomeUnknown, ValidationError
from fabric_report_deployer.http import BASE, FabricClient, OperationFailed, Response, TransportFailure, fabric_url
from fabric_report_deployer.util import canonical

from conftest import Auth, IDS, QueueTransport


def new_client(responses, **kwargs):
    transport = QueueTransport(responses)
    waits = []
    client = FabricClient(Auth(), transport=transport, sleep=waits.append, **kwargs)
    return client, transport, waits


@pytest.mark.parametrize("url", ["https://evil.example/v1/operations/x", "https://api.fabric.microsoft.com.evil.example/v1/x", "http://api.fabric.microsoft.com/v1/x", "https://user@api.fabric.microsoft.com/v1/x", "https://api.fabric.microsoft.com:444/v1/x", "https://api.fabric.microsoft.com/v1/%2e%2e/x", "https://api.fabric.microsoft.com/v1/x#fragment"])
def test_reject_untrusted_urls(url):
    with pytest.raises(ValidationError):
        fabric_url(url)


def test_retry_read_429_honors_header():
    client, transport, waits = new_client([Response(429, {"Retry-After": "7"}), Response(200, {}, b'{}')])
    assert client.request("GET", BASE + "/workspaces").status == 200
    assert waits == [7.0]
    assert len(transport.calls) == 2


def test_retry_after_above_budget_does_not_poll_early():
    client, transport, waits = new_client([Response(429, {"Retry-After": "3600"})])
    with pytest.raises(ApiError):
        client.request("GET", BASE + "/workspaces")
    assert len(transport.calls) == 1
    assert waits == []


def test_read_transport_retries_are_bounded():
    client, transport, waits = new_client([TransportFailure() for _ in range(4)])
    with pytest.raises(ApiError):
        client.request("GET", BASE + "/workspaces")
    assert len(transport.calls) == 4
    assert waits == [1.0, 2.0, 4.0]


@pytest.mark.parametrize("response", [TransportFailure(), Response(500, {}, b'{}'), Response(503, {}, b'{}')])
def test_write_ambiguous_failure_never_retried(response):
    client, transport, waits = new_client([response], write_enabled=True)
    with pytest.raises(OutcomeUnknown):
        client.request("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports", mutating=True, body={})
    assert len(transport.calls) == 1
    assert waits == []


def test_write_throttling_is_not_automatically_repeated():
    client, transport, waits = new_client([Response(429, {"Retry-After": "1"})], write_enabled=True)
    with pytest.raises(ApiError):
        client.request("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports", mutating=True, body={})
    assert len(transport.calls) == 1


def test_read_only_client_blocks_writes_before_auth():
    client, transport, _ = new_client([])
    with pytest.raises(ValidationError):
        client.request("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports", mutating=True)
    assert transport.calls == []


@pytest.mark.parametrize("status", [302, 403, 404, 409])
def test_http_errors_suppress_body_and_untrusted_header(status):
    marker = "DO-NOT-LOG-THIS-PRIVATE-TEXT"
    client, _, _ = new_client([Response(status, {"request-id": marker}, canonical({"message": marker}))])
    with pytest.raises(ApiError) as error:
        client.request("GET", BASE + "/workspaces")
    assert marker not in str(error.value)


def test_http_401_is_actionable_and_sanitized():
    client, _, _ = new_client([Response(401, {}, b'private-text')])
    with pytest.raises(AuthenticationError) as error:
        client.request("GET", BASE + "/workspaces")
    assert "private-text" not in str(error.value)


def test_lro_location_only_without_result_endpoint():
    url = f"{BASE}/operations/{IDS['operation']}"
    responses = [Response(200, {"Retry-After": "2"}, canonical({"status": "Running"})),
                 Response(200, {}, canonical({"status": "Succeeded"}))]
    client, transport, waits = new_client(responses)
    assert client.finish(Response(202, {"Location": url, "Retry-After": "1"}), result_required=False) == {}
    assert waits == [1.0, 2.0]
    assert len(transport.calls) == 2
    assert not any(call[1].endswith("/result") for call in transport.calls)


def test_lro_gets_result_when_endpoint_requires_it():
    url = f"{BASE}/operations/{IDS['operation']}"
    client, transport, _ = new_client([
        Response(200, {"Location": url + "/result"}, canonical({"status": "Succeeded"})),
        Response(200, {}, canonical({"id": IDS["report"]})),
    ])
    result = client.finish(Response(202, {"x-ms-operation-id": IDS["operation"]}), result_required=True)
    assert result["id"] == IDS["report"]
    assert transport.calls[-1][1] == url + "/result"


def test_lro_result_fallback_is_only_for_required_result():
    client, transport, _ = new_client([
        Response(200, {}, canonical({"status": "Succeeded"})), Response(200, {}, b'{"definition":{}}')])
    client.finish(Response(202, {"x-ms-operation-id": IDS["operation"]}), result_required=True)
    assert transport.calls[-1][1].endswith("/result")


@pytest.mark.parametrize("status", ["Failed", "Canceled", "Cancelled"])
def test_explicit_terminal_failure_not_unknown(status):
    client, _, _ = new_client([Response(200, {}, canonical({"status": status}))])
    with pytest.raises(OperationFailed):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"]}), result_required=False, mutating=True)


def test_unknown_operation_status_fails_closed():
    client, _, _ = new_client([Response(200, {}, canonical({"status": "FutureStatus"}))])
    with pytest.raises(OutcomeUnknown):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"]}), result_required=False, mutating=True)


def test_lro_without_handle_cannot_report_write_success():
    client, transport, _ = new_client([])
    with pytest.raises(OutcomeUnknown):
        client.finish(Response(202, {}), result_required=False, mutating=True)
    assert transport.calls == []


def test_lro_location_and_operation_id_must_match():
    client, _, _ = new_client([])
    with pytest.raises(ApiError):
        client.finish(Response(202, {"Location": f"{BASE}/operations/{IDS['other']}",
                                     "x-ms-operation-id": IDS["operation"]}), result_required=False)


def test_lro_result_redirect_to_other_host_is_rejected():
    client, transport, _ = new_client([Response(200, {"Location": "https://evil.example/result"}, canonical({"status": "Succeeded"}))])
    with pytest.raises(ValidationError):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"]}), result_required=True)
    assert len(transport.calls) == 1


def test_lro_deadline_is_bounded():
    client, transport, waits = new_client([], lro_timeout=1, clock=lambda: 0)
    with pytest.raises(ApiError):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"], "Retry-After": "2"}), result_required=False)
    assert transport.calls == []
    assert waits == []


def test_pagination_uses_encoded_continuation_token():
    client, transport, _ = new_client([
        Response(200, {}, canonical({"value": [{"id": "first"}], "continuationToken": "a/b+c="})),
        Response(200, {}, canonical({"value": [{"id": "second"}]})),
    ])
    assert len(client.list_reports(IDS["workspace"])) == 2
    assert "continuationToken=a%2Fb%2Bc%3D" in transport.calls[-1][1]


def test_pagination_cycle_fails():
    response = Response(200, {}, canonical({"value": [], "continuationToken": "cycle"}))
    client, transport, _ = new_client([response, response])
    with pytest.raises(ApiError):
        client.list_reports(IDS["workspace"])
    assert len(transport.calls) == 2


def test_pagination_cannot_switch_workspaces():
    client, _, _ = new_client([Response(200, {}, canonical({"value": [], "continuationUri": f"{BASE}/workspaces/{IDS['other']}/reports?continuationToken=x"}))])
    with pytest.raises(ApiError):
        client.list_reports(IDS["workspace"])


def test_get_definition_read_uses_post_but_can_retry():
    client, transport, _ = new_client([Response(503, {}), Response(200, {}, b'{"definition":{"parts":[]}}')])
    assert client.report_definition(IDS["workspace"], IDS["report"]) == {"parts": []}
    assert [call[0] for call in transport.calls] == ["POST", "POST"]


def test_invalid_creation_json_remains_unknown():
    client, _, _ = new_client([Response(201, {}, b'not-json')], write_enabled=True)
    with pytest.raises(OutcomeUnknown):
        client.create_report(IDS["workspace"], "Example", {"parts": []})


def test_auth_uses_supported_command_and_correct_resource(monkeypatch):
    calls = []
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/az")
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=canonical({"accessToken": "fictional-unit-token", "tenant": IDS["tenant"], "expires_on": 5000}).decode())
    monkeypatch.setattr(subprocess, "run", run)
    provider = AzureCliTokenProvider(IDS["tenant"], clock=lambda: 1000)
    assert provider.token() == "fictional-unit-token"
    assert provider.token() == "fictional-unit-token"
    assert len(calls) == 1
    assert calls[0][1]["shell"] is False
    assert "https://api.fabric.microsoft.com" in calls[0][0]
    assert IDS["tenant"] in calls[0][0]


@pytest.mark.parametrize("scenario", ["missing", "expired", "wrong_tenant", "bad_json", "failed"])
def test_auth_errors_never_echo_raw_output(monkeypatch, scenario):
    marker = "PRIVATE-OUTPUT-DO-NOT-ECHO"
    monkeypatch.setattr("shutil.which", lambda _: None if scenario == "missing" else "/usr/bin/az")
    body = {"accessToken": marker, "tenant": IDS["other"] if scenario == "wrong_tenant" else IDS["tenant"], "expires_on": 1 if scenario == "expired" else 99999}
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1 if scenario == "failed" else 0,
                                                                          stdout=marker if scenario == "bad_json" else canonical(body).decode(), stderr=marker))
    with pytest.raises(AuthenticationError) as error:
        AzureCliTokenProvider(IDS["tenant"], clock=lambda: 1000).token()
    assert marker not in str(error.value)

@pytest.mark.parametrize("method,path,mutating", [
    ("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports", False),
    ("DELETE", f"{BASE}/workspaces/{IDS['workspace']}/reports/{IDS['report']}", True),
    ("GET", f"{BASE}/workspaces/{IDS['workspace']}/reports", True),
    ("POST", f"{BASE}/workspaces/{IDS['workspace']}/semanticModels", True),
    ("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports/{IDS['report']}/updateDefinition?updateMetadata=true", True),
])
def test_operation_semantics_cannot_be_mislabelled(method, path, mutating):
    client, transport, _ = new_client([], write_enabled=True)
    with pytest.raises(ValidationError):
        client.request(method, path, mutating=mutating)
    assert not transport.calls


def test_urllib_transport_is_bounded_and_does_not_redirect(monkeypatch):
    from fabric_report_deployer.http import NoRedirect, UrllibTransport
    class FakeResponse:
        code = 200
        headers = {"Content-Type": "application/json"}
        def __init__(self):
            self.done = False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self, size):
            assert size == 64 * 1024
            if self.done:
                return b""
            self.done = True
            return b"{}"
    calls = []
    class Opener:
        def open(self, request, timeout):
            calls.append((request, timeout))
            return FakeResponse()
    def build(handler):
        assert isinstance(handler, NoRedirect)
        assert handler.redirect_request(None, None, 302, "", None, "https://evil.example") is None
        return Opener()
    monkeypatch.setattr("urllib.request.build_opener", build)
    response = UrllibTransport().request("GET", BASE + "/workspaces", {"Accept": "application/json"}, None, 4)
    assert response.json() == {}
    assert calls[0][1] == 4


def test_urllib_transport_sanitizes_network_error(monkeypatch):
    import urllib.error
    from fabric_report_deployer.http import UrllibTransport
    class Opener:
        def open(self, *args, **kwargs):
            raise urllib.error.URLError("DO-NOT-ECHO")
    monkeypatch.setattr("urllib.request.build_opener", lambda *_: Opener())
    with pytest.raises(TransportFailure) as error:
        UrllibTransport().request("GET", BASE + "/workspaces", {}, None, 1)
    assert "DO-NOT-ECHO" not in str(error.value)
