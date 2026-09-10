"""Recovery must not race an unresolved cloud write or another local operator."""
import pytest

from fabric_report_deployer.engine import reconcile, restore
from fabric_report_deployer.errors import ConflictError, OutcomeUnknown
from fabric_report_deployer.util import read_json, target_lock, write_json

from conftest import IDS, changed
from test_engine import SCHEMA, apply, planned, seed

def test_restore_refuses_unsettled_write_without_handle(client, memory, artifact, contract, target, tmp_path):
    from pathlib import Path
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    run = Path(result["run_directory"])
    journal = read_json(run / "journal.json")
    journal["status"] = "unknown"
    journal["operation_id"] = None
    write_json(run / "journal.json", journal, replace=True)
    backup = read_json(run / "backup.json")
    before = len(memory.writes)
    with pytest.raises(OutcomeUnknown, match="no operation handle"):
        restore(client, run / "backup.json", target, confirmation=backup["backup_sha256"],
                expected_workspace=target.workspace_id,
                expected_current_hash=update.bind(target.semantic_model_id).fingerprint,
                state=tmp_path, validate_schema=lambda _: SCHEMA)
    assert len(memory.writes) == before


def test_reconcile_respects_workspace_lock(client, memory, artifact, contract, target, tmp_path):
    from pathlib import Path
    result = apply(client, artifact, contract, target, planned(client, artifact, contract, target), tmp_path)
    before = len(memory.calls)
    with target_lock(tmp_path / "locks", target.tenant_id + "/" + target.workspace_id):
        with pytest.raises(ConflictError, match="locked"):
            reconcile(client, Path(result["run_directory"]), expected_workspace=target.workspace_id)
    assert len(memory.calls) == before


@pytest.mark.parametrize("terminal_failure", [False, True])
def test_restore_settles_recorded_write_before_replacing_definition(
        client, memory, artifact, contract, target, tmp_path, monkeypatch, terminal_failure):
    from pathlib import Path
    from fabric_report_deployer.http import OperationFailed
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    run = Path(result["run_directory"])
    journal = read_json(run / "journal.json")
    journal.update(status="unknown", operation_id=IDS["operation"])
    write_json(run / "journal.json", journal, replace=True)
    backup = read_json(run / "backup.json")
    calls = []
    original = client.finish

    def finish(response, *, result_required, mutating=False):
        if response.header("x-ms-operation-id") == IDS["operation"]:
            calls.append("settled")
            if terminal_failure:
                raise OperationFailed("Explicitly failed")
            return {}
        return original(response, result_required=result_required, mutating=mutating)

    monkeypatch.setattr(client, "finish", finish)
    restored = restore(client, run / "backup.json", target, confirmation=backup["backup_sha256"],
                       expected_workspace=target.workspace_id,
                       expected_current_hash=update.bind(target.semantic_model_id).fingerprint,
                       state=tmp_path, validate_schema=lambda _: SCHEMA)
    assert calls == ["settled"]
    assert restored["status"] == "verified"
    assert read_json(run / "journal.json")["status"] == "restored"
