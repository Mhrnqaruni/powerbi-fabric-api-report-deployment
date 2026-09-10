"""Independent rc3 regressions: exercise false-success and validation boundaries."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.config import Target
from fabric_report_deployer.engine import reconcile
from fabric_report_deployer.errors import ApiError, ConflictError, OutcomeUnknown, ValidationError
from fabric_report_deployer.http import BASE, FabricClient, Response, TransportFailure, UrllibTransport
from fabric_report_deployer.util import canonical, json_digest, json_loads, read_json, write_json

from conftest import Auth, IDS, QueueTransport, ROOT, changed
from test_engine import apply, planned, seed


@pytest.mark.parametrize("document", [b'{"v":1e999}', b'{"v":-1e999}',
    '{"v":1}'.encode("utf-16"), '{"v":1}'.encode("utf-32"), b'{"v":"\\ud800"}'])
def test_strict_json_rejects_non_utf8_nonfinite_and_surrogates(document):
    with pytest.raises(ValidationError):
        json_loads(document)


def test_unicode_serialization_error_is_sanitized():
    with pytest.raises(ValidationError):
        canonical({"private": "\ud800"})


@pytest.mark.parametrize("environment", ["production", [], {}, True, None])
def test_direct_target_construction_cannot_bypass_environment_guard(environment):
    with pytest.raises(ValidationError):
        Target(IDS["tenant"], IDS["workspace"], IDS["model"], environment,
               display_name="Example")


def test_direct_target_construction_validates_identifiers():
    with pytest.raises(ValidationError):
        Target("YOUR_TENANT", IDS["workspace"], IDS["model"], "test", display_name="Example")


def test_unknown_definition_file_cannot_hide_behind_an_approved_schema(artifact):
    parts = dict(artifact.parts)
    parts["definition/unreviewed.json"] = canonical({
        "$schema": artifact.json("definition/report.json")["$schema"],
        "annotations": [{"name": "unreviewed", "value": "private fixture"}],
    })
    with pytest.raises(ValidationError):
        Artifact.from_definition(Artifact(parts).definition())


def test_mobile_state_is_not_silently_dropped(tmp_path):
    import shutil
    source = tmp_path / "report"
    shutil.copytree(ROOT / "examples/Synthetic.Report", source)
    (source / "mobileState.json").write_text('{}')
    with pytest.raises(ValidationError):
        Artifact.from_directory(source)


@pytest.mark.parametrize("field,value", [("action", "update"), ("action", "restore"),
    ("effects", []), ("changes", {"added": [], "removed": [], "changed": []})])
def test_rehashed_inconsistent_plan_is_rejected(client, memory, artifact, contract, target,
                                                tmp_path, field, value):
    plan = planned(client, artifact, contract, target)
    plan[field] = value
    plan["plan_sha256"] = json_digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    memory.calls.clear()
    with pytest.raises((ValidationError, ConflictError)):
        apply(client, artifact, contract, target, plan, tmp_path)
    assert not memory.writes


def test_realistic_short_content_length_is_a_transport_failure(monkeypatch):
    class ShortResponse(BytesIO):
        code = 200
        headers = {"Content-Length": "20"}
    response = ShortResponse(b'{}')
    monkeypatch.setattr("urllib.request.build_opener", lambda *_: SimpleNamespace(
        open=lambda *args, **kwargs: response))
    with pytest.raises(TransportFailure):
        UrllibTransport().request("GET", BASE + "/workspaces", {}, None, 1)


@pytest.mark.parametrize("status", [201, 204])
def test_unexpected_update_success_code_is_not_accepted(status):
    transport = QueueTransport([Response(status, {}, b'')])
    client = FabricClient(Auth(), transport=transport, write_enabled=True)
    with pytest.raises(OutcomeUnknown):
        client.update_report(IDS["workspace"], IDS["report"], {"parts": []})
    assert len(transport.calls) == 1


def test_lro_does_not_claim_success_after_deadline():
    now = [0.0]
    class SlowTransport:
        def request(self, *args):
            now[0] = 20.0
            return Response(200, {}, canonical({"status": "Succeeded"}))
    client = FabricClient(Auth(), transport=SlowTransport(), lro_timeout=5,
                          clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    with pytest.raises(ApiError):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"], "Retry-After": "0"}),
                      result_required=False)


def test_lro_request_timeout_fits_remaining_budget():
    now = [0.0]
    transport = QueueTransport([Response(200, {}, canonical({"status": "Succeeded"}))])
    client = FabricClient(Auth(), transport=transport, timeout=30, lro_timeout=5,
                          clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    client.finish(Response(202, {"x-ms-operation-id": IDS["operation"], "Retry-After": "1"}),
                  result_required=False)
    assert transport.calls[0][-1] <= 4


def test_unknown_write_cannot_be_cleared_from_snapshot_alone(client, memory, artifact,
                                                            contract, target, tmp_path):
    plan = planned(client, artifact, contract, target)
    memory.fail_write_after_accept = True
    with pytest.raises(OutcomeUnknown):
        apply(client, artifact, contract, target, plan, tmp_path)
    run = next((tmp_path / "runs").iterdir())
    with pytest.raises(OutcomeUnknown):
        reconcile(client, run, expected_workspace=target.workspace_id, report_id=IDS["report"])
    assert read_json(run / "journal.json")["status"] == "unknown"
    assert len(memory.writes) == 1


def test_restored_journal_is_not_reopened_by_reconciliation(client, memory, artifact,
                                                         contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    run = Path(result["run_directory"])
    journal = read_json(run / "journal.json")
    journal["status"] = "restored"
    write_json(run / "journal.json", journal, replace=True)
    with pytest.raises(ConflictError):
        reconcile(client, run, expected_workspace=target.workspace_id)
    assert read_json(run / "journal.json")["status"] == "restored"


@pytest.mark.parametrize("field", ["position", "visual"])
@pytest.mark.parametrize("value", [None, True, 0, 1.5, "bad", []])
def test_malformed_visual_structure_raises_validation_not_attribute_error(artifact, field, value):
    path = "definition/pages/price_overview/visuals/close_trend/visual.json"
    doc = artifact.json(path)
    doc[field] = value
    with pytest.raises(ValidationError):
        Artifact.from_definition(Artifact({**artifact.parts, path: canonical(doc)}).definition())


@pytest.mark.parametrize("value", [[], {}, None, 1])
def test_invalid_active_page_is_a_validation_error(artifact, value):
    path = "definition/pages/pages.json"
    doc = artifact.json(path)
    doc["activePageName"] = value
    with pytest.raises(ValidationError):
        Artifact.from_definition(Artifact({**artifact.parts, path: canonical(doc)}).definition())


@pytest.mark.parametrize("value", [[], {}, None, 0])
def test_invalid_visual_type_is_a_validation_error(artifact, value):
    path = "definition/pages/price_overview/visuals/close_trend/visual.json"
    doc = artifact.json(path)
    doc["visual"]["visualType"] = value
    with pytest.raises(ValidationError):
        Artifact.from_definition(Artifact({**artifact.parts, path: canonical(doc)}).definition())


def pending_create(client, memory, artifact, contract, target, state):
    plan = planned(client, artifact, contract, target)
    memory.fail_write_after_accept = True
    with pytest.raises(OutcomeUnknown):
        apply(client, artifact, contract, target, plan, state)
    return next((state / "runs").iterdir())


def test_reconcile_uses_recovered_operation_handle_without_new_write(
        client, memory, artifact, contract, target, tmp_path, monkeypatch):
    run = pending_create(client, memory, artifact, contract, target, tmp_path)
    original = client.finish
    def finish(response, *, result_required, mutating=False):
        if response.header("x-ms-operation-id") == IDS["operation"]:
            assert result_required
            return {"id": IDS["report"]}
        return original(response, result_required=result_required, mutating=mutating)
    monkeypatch.setattr(client, "finish", finish)
    result = reconcile(client, run, expected_workspace=target.workspace_id,
                       operation_id=IDS["operation"])
    assert result["status"] == "verified"
    assert result["completion_basis"] == "operation-state"
    assert read_json(run / "journal.json")["operation_id"] == IDS["operation"]
    assert len(memory.writes) == 1


def test_reconcile_persists_explicit_operation_failure(
        client, memory, artifact, contract, target, tmp_path, monkeypatch):
    from fabric_report_deployer.http import OperationFailed
    run = pending_create(client, memory, artifact, contract, target, tmp_path)
    def failed(*args, **kwargs):
        raise OperationFailed("Terminal failure")
    monkeypatch.setattr(client, "finish", failed)
    result = reconcile(client, run, expected_workspace=target.workspace_id,
                       operation_id=IDS["operation"])
    assert result["status"] == "failed"
    journal = read_json(run / "journal.json")
    assert journal["status"] == "failed"
    assert journal["write_completion_established"] is True
    assert journal["completion_basis"] == "operation-state-failed"
    assert len(memory.writes) == 1


def test_operator_attestation_is_recorded_as_attestation_not_api_proof(
        client, memory, artifact, contract, target, tmp_path):
    run = pending_create(client, memory, artifact, contract, target, tmp_path)
    result = reconcile(client, run, expected_workspace=target.workspace_id,
                       report_id=IDS["report"], confirm_completed=run.name)
    assert result["completion_basis"] == "operator-attested"
    assert read_json(run / "journal.json")["completion_basis"] == "operator-attested"
    assert len(memory.writes) == 1


def test_wrong_completion_confirmation_is_not_accepted(
        client, memory, artifact, contract, target, tmp_path):
    run = pending_create(client, memory, artifact, contract, target, tmp_path)
    with pytest.raises(OutcomeUnknown):
        reconcile(client, run, expected_workspace=target.workspace_id,
                  report_id=IDS["report"], confirm_completed="yes")
    assert read_json(run / "journal.json")["status"] == "unknown"


def test_recorded_operation_handle_cannot_be_replaced(
        client, memory, artifact, contract, target, tmp_path):
    run = pending_create(client, memory, artifact, contract, target, tmp_path)
    journal = read_json(run / "journal.json")
    journal["operation_id"] = IDS["operation"]
    write_json(run / "journal.json", journal, replace=True)
    with pytest.raises(ValidationError):
        reconcile(client, run, expected_workspace=target.workspace_id, operation_id=IDS["other"])
    assert read_json(run / "journal.json")["operation_id"] == IDS["operation"]


def test_library_replace_preserves_target_validation(target):
    with pytest.raises(ValidationError):
        replace(target, environment="production")


def test_read_retries_share_lro_deadline():
    now = [0.0]
    transport = QueueTransport([Response(503, {"Retry-After": "8"})])
    client = FabricClient(Auth(), transport=transport, lro_timeout=5,
                          clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    with pytest.raises(ApiError):
        client.finish(Response(202, {"x-ms-operation-id": IDS["operation"], "Retry-After": "0"}),
                      result_required=False)
    assert len(transport.calls) == 1
    assert now[0] == 0


def test_invalid_update_diff_cannot_authorize_write(client, memory, artifact, contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    plan = planned(client, update, contract, target)
    plan["changes"] = {"added": [], "removed": [], "changed": []}
    plan["plan_sha256"] = json_digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    with pytest.raises(ConflictError):
        apply(client, update, contract, target, plan, tmp_path)
    assert not memory.writes


def test_mutation_response_after_deadline_is_unknown_not_known_failure():
    now = [0.0]
    class SlowWrite:
        def request(self, *args):
            now[0] = 10.0
            return Response(201, {}, canonical({"id": IDS["report"]}))
    client = FabricClient(Auth(), transport=SlowWrite(), write_enabled=True, clock=lambda: now[0])
    with pytest.raises(OutcomeUnknown):
        client.request("POST", f"{BASE}/workspaces/{IDS['workspace']}/reports",
                       mutating=True, body={}, deadline=5)


def test_cli_reconciliation_failure_returns_nonzero(target, tmp_path, monkeypatch, capsys):
    from fabric_report_deployer import cli
    run = tmp_path / "run"
    write_json(run / "journal.json", {"target": target.public_dict()})
    monkeypatch.setattr(cli, "_client", lambda *_: object())
    monkeypatch.setattr(cli, "reconcile", lambda *args, **kwargs: {"status": "failed"})
    assert cli.main(["reconcile", "--run", str(run), "--expected-workspace", target.workspace_id]) == 4
    assert '"failed"' in capsys.readouterr().out
