"""Final review regressions for stale plans, invalid inputs, and private state."""
from pathlib import Path

import pytest

from fabric_report_deployer import engine
from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.contract import ModelContract
from fabric_report_deployer.errors import ApiError, ValidationError
from fabric_report_deployer.http import BASE, FabricClient, Response, fabric_url
from fabric_report_deployer.util import canonical, write_json
from conftest import Auth, IDS, QueueTransport
from test_engine import CLOCK, apply, planned


def test_plan_expiry_is_rechecked_after_remote_preflight(
        client, memory, artifact, contract, target, tmp_path, monkeypatch):
    plan = planned(client, artifact, contract, target)
    now = [CLOCK()]
    inspect = engine.inspect_target

    def slow_inspect(*args):
        result = inspect(*args)
        now[0] = plan["expires_at"]
        return result

    monkeypatch.setattr(engine, "inspect_target", slow_inspect)
    with pytest.raises(ValidationError):
        apply(client, artifact, contract, target, plan, tmp_path, clock=lambda: now[0])
    assert memory.writes == []


def test_library_planning_validates_directly_constructed_artifacts(
        client, memory, artifact, contract, target):
    invalid = Artifact({**artifact.parts, "unapproved.txt": b"not a report part"})
    with pytest.raises(ValidationError):
        planned(client, invalid, contract, target)
    assert memory.calls == []


@pytest.mark.parametrize("value", [None, [], {}, True, 1, "not-bytes"])
def test_direct_artifact_validation_rejects_invalid_payload_types(artifact, value):
    invalid = Artifact({**artifact.parts, "StaticResources/invalid.png": value})
    with pytest.raises(ValidationError):
        invalid.validate()


@pytest.mark.parametrize("kind", [None, [], {}, True, 42])
def test_contract_invalid_column_types_are_controlled_errors(kind):
    with pytest.raises(ValidationError):
        ModelContract({"version": 1, "tables": {"T": {
            "columns": {"C": kind}, "measures": []}}})


def test_contract_version_is_an_integer_not_a_boolean():
    with pytest.raises(ValidationError):
        ModelContract({"version": True, "tables": {"T": {
            "columns": {"C": "string"}, "measures": []}}})


@pytest.mark.parametrize("field", ["continuationToken", "continuationUri"])
@pytest.mark.parametrize("value", [0, False, [], {}])
def test_malformed_pagination_never_looks_like_the_last_page(field, value):
    transport = QueueTransport([Response(200, {}, canonical({"value": [], field: value}))])
    client = FabricClient(Auth(), transport=transport)
    with pytest.raises(ApiError):
        client.list_reports(IDS["workspace"])
    assert len(transport.calls) == 1


@pytest.mark.parametrize("url", ["\n" + BASE + "/workspaces", BASE + "/work\tspaces",
    BASE + "/workspaces/../reports", " /v1/workspaces"])
def test_url_controls_and_traversal_rejected_before_normalization(url):
    with pytest.raises(ValidationError):
        fabric_url(url)


@pytest.mark.parametrize("journal", [{}, {"target": []}, {"status": "mystery"}, []])
def test_corrupt_journal_blocks_another_deployment(
        client, memory, artifact, contract, target, tmp_path, journal):
    plan = planned(client, artifact, contract, target)
    write_json(tmp_path / "runs" / IDS["other"] / "journal.json", journal)
    with pytest.raises(ValidationError):
        apply(client, artifact, contract, target, plan, tmp_path)
    assert memory.writes == []


def test_unexpected_get_status_is_not_a_successful_read():
    transport = QueueTransport([Response(202, {}, canonical({"value": []}))])
    client = FabricClient(Auth(), transport=transport)
    with pytest.raises(ApiError):
        client.list_reports(IDS["workspace"])


def test_expired_plan_during_backup_never_sends_a_write(
        client, memory, artifact, contract, target, tmp_path, monkeypatch):
    plan = planned(client, artifact, contract, target)
    now = [CLOCK()]
    original = engine._new_run

    def slow_state_write(*args, **kwargs):
        result = original(*args, **kwargs)
        now[0] = plan["expires_at"]
        return result

    monkeypatch.setattr(engine, "_new_run", slow_state_write)
    with pytest.raises(ValidationError):
        apply(client, artifact, contract, target, plan, tmp_path, clock=lambda: now[0])
    assert not memory.writes
    assert list((tmp_path / "runs").glob("*/journal.json"))


def test_expiry_during_token_acquisition_blocks_dispatch(
        client, memory, artifact, contract, target, tmp_path):
    plan = planned(client, artifact, contract, target)
    now = [CLOCK()]

    class DelayedAuth:
        def token(self):
            if list((tmp_path / "runs").glob("*/journal.json")):
                now[0] = plan["expires_at"]
            return Auth().token()

    client.auth = DelayedAuth()
    with pytest.raises(ValidationError):
        apply(client, artifact, contract, target, plan, tmp_path, clock=lambda: now[0])
    assert not memory.writes
    assert client.before_write is None


def test_existing_dispatch_guard_is_preserved(
        client, artifact, contract, target, tmp_path):
    calls = []
    def guard():
        calls.append("guarded")
    client.before_write = guard
    plan = planned(client, artifact, contract, target)
    result = apply(client, artifact, contract, target, plan, tmp_path)
    assert result["status"] == "verified"
    assert calls == ["guarded"]
    assert client.before_write is guard


@pytest.mark.parametrize("field,value", [
    ("version", True), ("run_id", IDS["other"]), ("status", "invented"),
    ("status", []), ("action", "delete"), ("operation_id", "invalid"),
    ("desired_sha256", "invalid"), ("before_sha256", False),
    ("write_completion_established", "true"), ("target", []),
])
def test_journal_validator_rejects_corrupted_fields(
        client, artifact, contract, target, tmp_path, field, value):
    from fabric_report_deployer.state import load_journal
    from fabric_report_deployer.util import read_json
    result = apply(client, artifact, contract, target,
                   planned(client, artifact, contract, target), tmp_path)
    path = Path(result["run_directory"]) / "journal.json"
    assert load_journal(path)["status"] == "verified"
    journal = read_json(path)
    journal[field] = value
    write_json(path, journal, replace=True)
    with pytest.raises(ValidationError):
        load_journal(path)
