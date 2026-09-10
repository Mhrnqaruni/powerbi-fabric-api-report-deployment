from dataclasses import replace

import pytest

from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.engine import deploy, load_backup, make_plan, reconcile, restore, verify
from fabric_report_deployer.errors import ApiError, ConflictError, OutcomeUnknown, ValidationError, VerificationError
from fabric_report_deployer.util import read_json, target_lock, write_json

from conftest import IDS, changed

SCHEMA = "a" * 64
def CLOCK():
    return 1700000000


def planned(client, artifact, contract, target):
    return make_plan(artifact, contract, target, client=client, schema_sha256=SCHEMA, clock=CLOCK)


def apply(client, artifact, contract, target, plan, state, **kwargs):
    values = dict(confirmation=plan["plan_sha256"], expected_workspace=target.workspace_id,
                  schema_sha256=SCHEMA, state=state, allow_create=True, clock=CLOCK)
    values.update(kwargs)
    return deploy(client, artifact, contract, target, plan, **values)


def seed(memory, artifact, target):
    memory.reports[IDS["report"]] = {"displayName": target.display_name,
                                     "definition": artifact.bind(target.semantic_model_id).definition()}
    return replace(target, report_id=IDS["report"])


def test_online_plan_is_non_mutating(client, memory, artifact, contract, target):
    plan = planned(client, artifact, contract, target)
    assert plan["mode"] == "online"
    assert memory.writes == []
    assert any(call[0] == "POST" and call[1].endswith("getDefinition") for call in memory.calls)


def test_create_verify_and_repeat_noop(client, memory, artifact, contract, target, tmp_path):
    plan = planned(client, artifact, contract, target)
    result = apply(client, artifact, contract, target, plan, tmp_path)
    assert result["status"] == "verified"
    assert result["rendering_verified"] is False
    assert len(memory.writes) == 1
    exact = replace(target, report_id=result["report_id"])
    repeat = planned(client, artifact, contract, exact)
    assert repeat["action"] == "noop"
    assert apply(client, artifact, contract, exact, repeat, tmp_path)["status"] == "noop"
    assert len(memory.writes) == 1


def test_update_is_backed_up_and_metadata_not_written(client, memory, artifact, contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    plan = planned(client, update, contract, target)
    result = apply(client, update, contract, target, plan, tmp_path)
    from pathlib import Path
    run = Path(result["run_directory"])
    backup, saved, original, _ = load_backup(run / "backup.json")
    assert saved.fingerprint == artifact.bind(target.semantic_model_id).fingerprint
    assert original == target
    assert backup["scope"] == "report-definition-only"
    request = memory.writes[-1]
    assert "updateMetadata" not in request[1]
    assert not any(part["path"] == ".platform" for part in request[2]["definition"]["parts"])
    assert read_json(run / "journal.json")["plan_sha256"] == plan["plan_sha256"]


def test_restore_verified_definition_and_keep_pre_restore_backup(client, memory, artifact, contract, target, tmp_path):
    from pathlib import Path
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    run = Path(result["run_directory"])
    backup, _, _, _ = load_backup(run / "backup.json")
    restored = restore(client, run / "backup.json", target, confirmation=backup["backup_sha256"],
                       expected_workspace=target.workspace_id,
                       expected_current_hash=update.bind(target.semantic_model_id).fingerprint,
                       state=tmp_path, validate_schema=lambda _: SCHEMA)
    assert restored["status"] == "verified"
    assert Artifact.from_definition(memory.reports[IDS["report"]]["definition"]).fingerprint == artifact.bind(target.semantic_model_id).fingerprint
    assert read_json(run / "journal.json")["status"] == "restored"
    assert (Path(restored["run_directory"]) / "backup.json").exists()


@pytest.mark.parametrize("change", ["confirmation", "workspace", "expired", "artifact", "target", "schema", "offline", "tampered"])
def test_apply_guards_run_before_network(client, memory, artifact, contract, target, tmp_path, change):
    plan = planned(client, artifact, contract, target)
    memory.calls.clear()
    args = {}
    if change == "confirmation":
        args["confirmation"] = "wrong"
    elif change == "workspace":
        args["expected_workspace"] = IDS["other"]
    elif change == "expired":
        args["clock"] = lambda: CLOCK() + 3600
    elif change == "artifact":
        artifact = changed(artifact)
    elif change == "target":
        target = replace(target, semantic_model_id=IDS["other"])
    elif change == "schema":
        args["schema_sha256"] = "b" * 64
    elif change == "offline":
        plan = make_plan(artifact, contract, target, clock=CLOCK)
    else:
        plan["action"] = "noop"
    with pytest.raises((ValidationError, ConflictError)):
        apply(client, artifact, contract, target, plan, tmp_path, **args)
    assert memory.calls == []


def test_create_requires_explicit_flag(client, memory, artifact, contract, target, tmp_path):
    plan = planned(client, artifact, contract, target)
    memory.calls.clear()
    with pytest.raises(ValidationError):
        apply(client, artifact, contract, target, plan, tmp_path, allow_create=False)
    assert memory.calls == []


def test_name_collision_never_selects_first_match(client, memory, artifact, contract, target):
    seed(memory, artifact, target)
    with pytest.raises(ConflictError):
        planned(client, artifact, contract, target)
    assert memory.writes == []


def test_listing_permission_failure_never_falls_through_to_create(client, memory, artifact, contract, target):
    memory.fail_listing = True
    with pytest.raises(ApiError):
        planned(client, artifact, contract, target)
    assert memory.writes == []


def test_stale_remote_report_stops_update(client, memory, artifact, contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    plan = planned(client, update, contract, target)
    memory.reports[IDS["report"]]["definition"] = changed(artifact.bind(target.semantic_model_id), "Someone else's edit").definition()
    with pytest.raises(ConflictError):
        apply(client, update, contract, target, plan, tmp_path)
    assert memory.writes == []


def test_model_metadata_drift_stops_update(client, memory, artifact, contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    plan = planned(client, update, contract, target)
    memory.model["model"]["tables"][0]["measures"].append({"name": "New unrelated measure", "expression": "1"})
    with pytest.raises(ConflictError):
        apply(client, update, contract, target, plan, tmp_path)
    assert memory.writes == []


def test_wrong_model_binding_is_not_implicitly_rebound(client, memory, artifact, contract, target):
    target = seed(memory, artifact.bind(IDS["other"]), target)
    memory.reports[IDS["report"]]["definition"] = artifact.bind(IDS["other"]).definition()
    with pytest.raises(ValidationError):
        planned(client, artifact, contract, target)
    assert memory.writes == []


def test_unknown_create_blocks_retries_and_can_be_reconciled(client, memory, artifact, contract, target, tmp_path):
    plan = planned(client, artifact, contract, target)
    memory.fail_write_after_accept = True
    with pytest.raises(OutcomeUnknown):
        apply(client, artifact, contract, target, plan, tmp_path)
    assert len(memory.writes) == 1
    run = next((tmp_path / "runs").iterdir())
    assert read_json(run / "journal.json")["status"] == "unknown"
    with pytest.raises(ConflictError):
        apply(client, artifact, contract, target, plan, tmp_path)
    assert len(memory.writes) == 1
    # A lost response needs separately established completion, not just a matching snapshot.
    recovered = reconcile(client, run, expected_workspace=target.workspace_id,
                          report_id=IDS["report"], confirm_completed=run.name)
    assert recovered["status"] == "verified"
    assert read_json(run / "journal.json")["status"] == "verified"
    assert len(memory.writes) == 1


def test_post_deploy_drift_is_not_reported_as_success(client, memory, artifact, contract, target, tmp_path):
    target = seed(memory, artifact, target)
    update = changed(artifact)
    plan = planned(client, update, contract, target)
    memory.alter_after_write = True
    with pytest.raises(VerificationError):
        apply(client, update, contract, target, plan, tmp_path)
    run = next((tmp_path / "runs").iterdir())
    assert (run / "backup.json").exists()
    assert read_json(run / "journal.json")["status"] == "verification_failed"
    assert "observed_sha256" in read_json(run / "journal.json")
    assert len(memory.writes) == 1


def test_restore_drift_guard_prevents_overwriting_new_changes(client, memory, artifact, contract, target, tmp_path):
    from pathlib import Path
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    backup_path = Path(result["run_directory"]) / "backup.json"
    backup = read_json(backup_path)
    writes_before = len(memory.writes)
    with pytest.raises(ConflictError):
        restore(client, backup_path, target, confirmation=backup["backup_sha256"],
                expected_workspace=target.workspace_id, expected_current_hash="wrong", state=tmp_path,
                validate_schema=lambda _: SCHEMA)
    assert len(memory.writes) == writes_before


def test_backup_tampering_is_detected(client, memory, artifact, contract, target, tmp_path):
    from pathlib import Path
    target = seed(memory, artifact, target)
    update = changed(artifact)
    result = apply(client, update, contract, target, planned(client, update, contract, target), tmp_path)
    path = Path(result["run_directory"]) / "backup.json"
    data = read_json(path)
    data["target"]["workspace_id"] = IDS["other"]
    write_json(path, data, replace=True)
    with pytest.raises(ValidationError):
        load_backup(path)


def test_lock_excludes_second_local_deployment(tmp_path):
    with target_lock(tmp_path, "workspace"):
        with pytest.raises(ConflictError):
            with target_lock(tmp_path, "workspace"):
                pytest.fail("Second lock was acquired")
    assert list(tmp_path.glob("*.lock")) == []


def test_verify_reports_nonmatching_hash_without_mutation(client, memory, artifact, target):
    target = seed(memory, artifact, target)
    result = verify(client, changed(artifact), target)
    assert result["matches"] is False
    assert result["rendering_verified"] is False
    assert memory.writes == []
