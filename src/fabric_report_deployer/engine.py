"""Plan/apply/verify/restore orchestration with explicit, journaled mutation boundaries."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from .artifacts import Artifact
from .config import Target
from .contract import ModelContract
from .errors import ConflictError, DeploymentError, OutcomeUnknown, ValidationError, VerificationError
from .http import FabricClient, OperationFailed, Response
from .state import load_journal
from .util import json_digest, object_keys, private_dir, read_json, target_lock, uuid_value, write_json

PLAN_LIFETIME = 1800


def _identity(item: Any, identifier: str, kind: str | None, workspace: str) -> None:
    if (not isinstance(item, dict) or item.get("id") != identifier
            or (kind and item.get("type") != kind)
            or ("workspaceId" in item and item["workspaceId"] != workspace)):
        raise ValidationError("Remote resource identity/type does not match the explicit target.")


def inspect_target(client: FabricClient, target: Target, contract: ModelContract,
                   artifact: Artifact) -> tuple[Artifact | None, ModelContract]:
    _identity(client.get_workspace(target.workspace_id), target.workspace_id, None, target.workspace_id)
    _identity(client.get_model(target.workspace_id, target.semantic_model_id),
              target.semantic_model_id, "SemanticModel", target.workspace_id)
    actual = ModelContract.from_model_definition(client.model_definition(target.workspace_id, target.semantic_model_id))
    contract.check_model(actual)
    actual.check_report(artifact)
    previous = None
    if target.report_id:
        report = client.get_report(target.workspace_id, target.report_id)
        _identity(report, target.report_id, "Report", target.workspace_id)
        if target.display_name and report.get("displayName") != target.display_name:
            raise ValidationError("Explicit report ID has an unexpected display name.")
        previous = Artifact.from_definition(client.report_definition(target.workspace_id, target.report_id))
        if previous.model_id != target.semantic_model_id:
            raise ValidationError("Implicit rebinding is refused. This release only updates reports already bound to the selected model.")
    else:
        # Name is only a creation collision guard, never an update target selector.
        if any(str(r.get("displayName", "")).casefold() == str(target.display_name).casefold()
               for r in client.list_reports(target.workspace_id)):
            raise ConflictError("A report with this name exists. Configure its exact report_id or choose a new name.")
    return previous, actual


def make_plan(artifact: Artifact, contract: ModelContract, target: Target, *,
              client: FabricClient | None = None, schema_sha256: str | None = None,
              clock: Callable[[], float] = time.time) -> dict[str, Any]:
    artifact.validate()
    candidate = artifact.bind(target.semantic_model_id)
    contract.check_report(candidate)
    now = int(clock())
    previous = None
    actual = None
    if client:
        if not schema_sha256:
            raise ValidationError("Online plans require successful upstream schema validation.")
        previous, actual = inspect_target(client, target, contract, candidate)
    action = "update" if target.report_id else "create"
    if previous and previous.fingerprint == candidate.fingerprint:
        action = "noop"
    plan: dict[str, Any] = {
        "version": 1, "mode": "online" if client else "offline", "created_at": now,
        "expires_at": now + PLAN_LIFETIME, "target": target.public_dict(), "action": action,
        "artifact": candidate.manifest(), "contract_sha256": contract.fingerprint,
        "schema_sha256": schema_sha256,
        "before_sha256": previous.fingerprint if previous else None,
        "model_schema_sha256": actual.fingerprint if actual else None,
        "changes": candidate.difference(previous) if previous else {
            "added": sorted(candidate.parts), "changed": [], "removed": []},
        "effects": [] if action == "noop" else [
            "Create report" if action == "create" else "Replace report definition; preserve item metadata"],
        "limitations": ["No data refresh, deletion, label changes, or production targets",
                        "Verification checks definition/model metadata, not visual rendering",
                        "Preflight drift checks are not a server-side atomic compare-and-swap"],
    }
    plan["plan_sha256"] = json_digest(plan)
    return plan


def check_plan(plan: Any, artifact: Artifact, contract: ModelContract, target: Target,
               confirmation: str, expected_workspace: str, schema_sha256: str,
               *, clock: Callable[[], float] = time.time) -> None:
    artifact.validate()
    if not isinstance(plan, dict):
        raise ValidationError("Invalid plan file.")
    object_keys(plan, {"version", "mode", "created_at", "expires_at", "target", "action",
                       "artifact", "contract_sha256", "schema_sha256", "before_sha256",
                       "model_schema_sha256", "changes", "effects", "limitations", "plan_sha256"})
    candidate = artifact.bind(target.semantic_model_id)
    expected_action = "create" if target.report_id is None else (
        "noop" if plan["before_sha256"] == candidate.fingerprint else "update")
    expected_effects = [] if expected_action == "noop" else [
        "Create report" if expected_action == "create" else
        "Replace report definition; preserve item metadata"]
    if plan["action"] != expected_action or plan["effects"] != expected_effects:
        raise ValidationError("Plan action/effects disagree with its target and artifact.")
    if target.report_id is None and (plan["before_sha256"] is not None or plan["changes"] != {
            "added": sorted(candidate.parts), "changed": [], "removed": []}):
        raise ValidationError("Creation plan has an inconsistent baseline or file changes.")
    stored_hash = plan.get("plan_sha256")
    body = {k: v for k, v in plan.items() if k != "plan_sha256"}
    if stored_hash != json_digest(body) or confirmation != stored_hash:
        raise ValidationError("Plan checksum/confirmation mismatch. Review and confirm the exact plan.")
    if plan.get("version") != 1 or plan.get("mode") != "online":
        raise ValidationError("Only an online version-1 plan can authorize deployment.")
    now = clock()
    if (type(plan.get("created_at")) is not int or type(plan.get("expires_at")) is not int
            or plan["created_at"] > now + 60 or now >= plan["expires_at"]
            or not 0 < plan["expires_at"] - plan["created_at"] <= PLAN_LIFETIME):
        raise ValidationError("Plan expired or has invalid timestamps. Generate and review a fresh plan.")
    if target.workspace_id != uuid_value(expected_workspace, "expected workspace"):
        raise ValidationError("Expected workspace does not match target configuration.")
    if (plan.get("target") != target.public_dict()
            or plan.get("artifact") != artifact.bind(target.semantic_model_id).manifest()
            or plan.get("contract_sha256") != contract.fingerprint
            or plan.get("schema_sha256") != schema_sha256):
        raise ConflictError("Target, artifact, model contract or schema snapshot changed after planning.")


def _unresolved(state: Path, workspace: str) -> None:
    for path in (state / "runs").glob("*/journal.json"):
        journal = load_journal(path)
        if journal.get("target", {}).get("workspace_id") == workspace and journal.get("status") in {
            "mutating", "verifying", "unknown", "verification_failed"}:
            raise ConflictError("An unresolved write exists in this workspace's local state. Reconcile or restore it first.")


def _new_run(state: Path, target: Target, candidate: Artifact, *, action: str,
             before: Artifact | None, contract: ModelContract) -> tuple[Path, dict[str, Any]]:
    run = state / "runs" / str(uuid4())
    private_dir(run)
    journal: dict[str, Any] = {
        "version": 1, "run_id": run.name, "target": target.public_dict(), "action": action,
        "report_id": target.report_id, "status": "prepared", "operation_id": None,
        "desired_sha256": candidate.fingerprint,
        "before_sha256": before.fingerprint if before else None,
    }
    write_json(run / "candidate.json", candidate.definition())
    write_json(run / "journal.json", journal)
    if before:
        backup: dict[str, Any] = {
            "version": 1, "scope": "report-definition-only", "target": target.public_dict(),
            "definition": before.definition(), "artifact_sha256": before.fingerprint,
            "contract": contract.document,
        }
        backup["backup_sha256"] = json_digest(backup)
        write_json(run / "backup.json", backup)
    return run, journal


def _perform(client: FabricClient, target: Target, candidate: Artifact,
             run: Path, journal: dict[str, Any], *,
             authorize_write: Callable[[], None] | None = None) -> dict[str, Any]:
    previous_callback = client.on_operation
    previous_guard = client.before_write

    def guard_write() -> None:
        if previous_guard is not None:
            previous_guard()
        if authorize_write is not None:
            authorize_write()

    def record_operation(identifier: str) -> None:
        journal["operation_id"] = identifier
        write_json(run / "journal.json", journal, replace=True)

    client.on_operation = record_operation
    client.before_write = guard_write
    try:
        journal["status"] = "mutating"
        write_json(run / "journal.json", journal, replace=True)
        if target.report_id:
            client.update_report(target.workspace_id, target.report_id, candidate.definition())
            report_id = target.report_id
        else:
            report_id = client.create_report(target.workspace_id, str(target.display_name), candidate.definition())
        journal["report_id"] = report_id
        journal["write_completion_established"] = True
        journal["completion_basis"] = "api-response"
        journal["status"] = "verifying"
        write_json(run / "journal.json", journal, replace=True)
        # Do not overwrite the write operation ID with a getDefinition operation ID.
        client.on_operation = None
        _identity(client.get_report(target.workspace_id, report_id), report_id, "Report", target.workspace_id)
        observed = Artifact.from_definition(client.report_definition(target.workspace_id, report_id))
        journal["observed_sha256"] = observed.fingerprint
        if observed.model_id != target.semantic_model_id or observed.fingerprint != candidate.fingerprint:
            raise VerificationError("Server definition differs from the planned artifact. Backup is retained; do not blindly redeploy.")
        journal["status"] = "verified"
        write_json(run / "journal.json", journal, replace=True)
        return {"status": "verified", "report_id": report_id, "artifact_sha256": observed.fingerprint,
                "run_directory": str(run), "rendering_verified": False}
    except BaseException as error:
        if isinstance(error, OutcomeUnknown) or not isinstance(error, DeploymentError):
            journal["status"] = "unknown"
        elif isinstance(error, VerificationError) or journal["status"] == "verifying":
            journal["status"] = "verification_failed"
        else:
            journal["status"] = "failed"
        journal["error_type"] = type(error).__name__
        write_json(run / "journal.json", journal, replace=True)
        raise
    finally:
        client.on_operation = previous_callback
        client.before_write = previous_guard


def deploy(client: FabricClient, artifact: Artifact, contract: ModelContract, target: Target,
           plan: dict[str, Any], *, confirmation: str, expected_workspace: str,
           schema_sha256: str, state: Path, allow_create: bool = False,
           clock: Callable[[], float] = time.time) -> dict[str, Any]:
    check_plan(plan, artifact, contract, target, confirmation, expected_workspace, schema_sha256, clock=clock)
    if not target.report_id and not allow_create:
        raise ValidationError("Creating a report requires --allow-create.")
    if not client.write_enabled:
        raise ValidationError("Deploy requires a mutation-enabled client.")
    candidate = artifact.bind(target.semantic_model_id)
    with target_lock(state / "locks", target.tenant_id + "/" + target.workspace_id):
        _unresolved(state, target.workspace_id)
        previous, actual = inspect_target(client, target, contract, candidate)
        observed_hash = previous.fingerprint if previous else None
        if observed_hash != plan["before_sha256"] or actual.fingerprint != plan["model_schema_sha256"]:
            raise ConflictError("Remote report/model changed after planning. No write was sent.")
        # Slow authentication, schema reads, or backups must not extend approval.
        check_plan(plan, artifact, contract, target, confirmation, expected_workspace,
                   schema_sha256, clock=clock)
        expected_changes = candidate.difference(previous) if previous else {
            "added": sorted(candidate.parts), "changed": [], "removed": []}
        if plan["changes"] != expected_changes:
            raise ConflictError("Reviewed file changes do not match the remote baseline. No write was sent.")
        if plan["action"] == "noop":
            if not previous or previous.fingerprint != candidate.fingerprint:
                raise ConflictError("No-op plan no longer matches the target.")
            return {"status": "noop", "report_id": target.report_id, "artifact_sha256": candidate.fingerprint,
                    "rendering_verified": False}
        run, journal = _new_run(state, target, candidate, action=plan["action"], before=previous, contract=actual)
        journal["plan_sha256"] = plan["plan_sha256"]
        write_json(run / "journal.json", journal, replace=True)
        return _perform(
            client, target, candidate, run, journal,
            authorize_write=lambda: check_plan(plan, artifact, contract, target, confirmation,
                                               expected_workspace, schema_sha256, clock=clock))


def load_backup(path: Path) -> tuple[dict[str, Any], Artifact, Target, ModelContract]:
    value = read_json(path, 128 * 1024 * 1024)
    if not isinstance(value, dict) or value.get("version") != 1 or value.get("scope") != "report-definition-only":
        raise ValidationError("Invalid backup format or recovery scope.")
    object_keys(value, {"version", "scope", "target", "definition", "artifact_sha256",
                        "contract", "backup_sha256"})
    checksum = value.get("backup_sha256")
    if checksum != json_digest({k: v for k, v in value.items() if k != "backup_sha256"}):
        raise ValidationError("Backup checksum mismatch.")
    target = Target.from_dict(value["target"])
    if not target.report_id:
        raise ValidationError("Backup must identify an existing report.")
    artifact = Artifact.from_definition(value["definition"])
    if artifact.model_id != target.semantic_model_id or artifact.fingerprint != value["artifact_sha256"]:
        raise ValidationError("Backup binding/hash mismatch.")
    return value, artifact, target, ModelContract(value["contract"])


def _settle_pending_writes(client: FabricClient, state: Path, target: Target) -> None:
    """Never restore while a previously accepted write might still complete later."""
    for path in sorted((state / "runs").glob("*/journal.json")):
        journal = load_journal(path)
        recorded = journal.get("target", {})
        if (recorded.get("tenant_id") != target.tenant_id
                or recorded.get("workspace_id") != target.workspace_id
                or journal.get("status") not in {"mutating", "unknown"}):
            continue
        operation = journal.get("operation_id")
        if not operation:
            raise OutcomeUnknown(
                "An earlier write has no operation handle. Establish its outcome and "
                "reconcile the journal before restoring; no restore was sent.")
        response = Response(202, {"x-ms-operation-id": uuid_value(operation, "operation_id"),
                                  "Retry-After": "0"})
        try:
            client.finish(response, result_required=False)
            journal["write_completion_established"] = True
            journal["completion_basis"] = "operation-state"
            journal["status"] = "verification_failed"
        except OperationFailed:
            journal["status"] = "failed"
        write_json(path, journal, replace=True)


def restore(client: FabricClient, backup_path: Path, target: Target, *, confirmation: str,
            expected_workspace: str, expected_current_hash: str, state: Path,
            validate_schema: Callable[[Artifact], str]) -> dict[str, Any]:
    if not client.write_enabled:
        raise ValidationError("Restore requires a mutation-enabled client.")
    backup, candidate, original, contract = load_backup(backup_path)
    if (confirmation != backup["backup_sha256"] or target != original
            or target.workspace_id != uuid_value(expected_workspace, "expected workspace")):
        raise ValidationError("Restore confirmation or exact target does not match the backup.")
    validate_schema(candidate)
    with target_lock(state / "locks", target.tenant_id + "/" + target.workspace_id):
        _settle_pending_writes(client, state, target)
        previous, actual = inspect_target(client, target, contract, candidate)
        if not previous or previous.fingerprint != expected_current_hash:
            raise ConflictError("Restore target drifted. Review its current definition hash before proceeding.")
        run, journal = _new_run(state, target, candidate, action="restore", before=previous, contract=actual)
        result = _perform(client, target, candidate, run, journal)
        original_journal_path = backup_path.parent / "journal.json"
        if original_journal_path.exists():
            original_journal = read_json(original_journal_path)
            if original_journal.get("target") == target.public_dict():
                original_journal["status"] = "restored"
                original_journal["restored_by"] = run.name
                write_json(original_journal_path, original_journal, replace=True)
        return result


def verify(client: FabricClient, artifact: Artifact, target: Target) -> dict[str, Any]:
    if not target.report_id:
        raise ValidationError("Verification requires an explicit report_id.")
    _identity(client.get_report(target.workspace_id, target.report_id), target.report_id, "Report", target.workspace_id)
    observed = Artifact.from_definition(client.report_definition(target.workspace_id, target.report_id))
    expected = artifact.bind(target.semantic_model_id)
    return {"matches": observed.fingerprint == expected.fingerprint,
            "expected_sha256": expected.fingerprint, "observed_sha256": observed.fingerprint,
            "model_binding_matches": observed.model_id == target.semantic_model_id,
            "rendering_verified": False, "changes": expected.difference(observed)}


def reconcile(client: FabricClient, run: Path, *, expected_workspace: str,
              report_id: str | None = None, operation_id: str | None = None,
              confirm_completed: str | None = None) -> dict[str, Any]:
    journal = load_journal(run / "journal.json")
    target = Target.from_dict(journal["target"])
    if target.workspace_id != uuid_value(expected_workspace, "expected workspace"):
        raise ValidationError("Reconciliation workspace mismatch.")
    with target_lock(run.parent.parent / "locks", target.tenant_id + "/" + target.workspace_id):
        return _reconcile(client, run, expected_workspace=expected_workspace,
                          report_id=report_id, operation_id=operation_id,
                          confirm_completed=confirm_completed)


def _reconcile(client: FabricClient, run: Path, *, expected_workspace: str,
               report_id: str | None = None, operation_id: str | None = None,
               confirm_completed: str | None = None) -> dict[str, Any]:
    journal_path = run / "journal.json"
    journal = load_journal(journal_path)
    target = Target.from_dict(journal["target"])
    if target.workspace_id != uuid_value(expected_workspace, "expected workspace"):
        raise ValidationError("Reconciliation workspace mismatch.")
    if journal.get("status") not in {"mutating", "unknown", "verifying", "verification_failed"}:
        raise ConflictError("Only unresolved journals can be reconciled; use verify for a completed run.")
    if (journal.get("version") != 1 or journal.get("action") not in {"create", "update", "restore"}
            or uuid_value(journal.get("run_id"), "run_id") != run.name):
        raise ValidationError("Invalid journal identity or operation.")
    candidate = Artifact.from_definition(read_json(run / "candidate.json", 128 * 1024 * 1024))
    if (candidate.fingerprint != journal.get("desired_sha256")
            or candidate.model_id != target.semantic_model_id):
        raise ValidationError("Journal candidate checksum or model binding mismatch.")
    identifier = journal.get("report_id")
    if identifier is not None:
        identifier = uuid_value(identifier, "report_id")
    if target.report_id and identifier != target.report_id:
        raise ValidationError("Journal report ID disagrees with its explicit target.")
    if report_id:
        report_id = uuid_value(report_id, "report_id")
        if identifier and identifier != report_id:
            raise ValidationError("Reconciliation cannot change a known report ID.")
        identifier = report_id
    recorded_operation = journal.get("operation_id")
    if recorded_operation:
        recorded_operation = uuid_value(recorded_operation, "operation_id")
    if operation_id:
        operation_id = uuid_value(operation_id, "operation_id")
        if recorded_operation and recorded_operation != operation_id:
            raise ValidationError("Reconciliation cannot replace a recorded operation ID.")
        recorded_operation = operation_id
        journal["operation_id"] = recorded_operation
        journal["operation_handle_supplied_by_operator"] = True
        write_json(journal_path, journal, replace=True)
    if recorded_operation:
        response = Response(202, {"x-ms-operation-id": recorded_operation, "Retry-After": "0"})
        try:
            result = client.finish(response, result_required=journal["action"] == "create")
        except OperationFailed:
            journal["status"] = "failed"
            journal["write_completion_established"] = True
            journal["completion_basis"] = "operation-state-failed"
            journal["error_type"] = "OperationFailed"
            write_json(journal_path, journal, replace=True)
            return {"status": "failed", "report_id": identifier, "operation_id": recorded_operation,
                    "rendering_verified": False}
        if journal["action"] == "create":
            obtained = uuid_value(result.get("id"), "created report_id")
            if identifier and identifier != obtained:
                raise ValidationError("Reconciled operation and supplied report IDs disagree.")
            identifier = obtained
        journal["write_completion_established"] = True
        journal["completion_basis"] = "operation-state"
    elif journal["status"] in {"mutating", "unknown"}:
        # A matching snapshot alone cannot prove an older accepted operation will not
        # complete later. An operator must establish completion from service evidence.
        if confirm_completed != journal["run_id"]:
            raise OutcomeUnknown(
                "No operation handle proves completion. Supply the matching --operation-id "
                "or, only after service-side investigation, --confirm-completed with the exact run ID.")
        journal["write_completion_established"] = True
        journal["completion_basis"] = "operator-attested"
    journal["report_id"] = identifier
    journal["status"] = "verifying"
    write_json(journal_path, journal, replace=True)
    if not identifier:
        raise OutcomeUnknown("No report ID is available. Inspect the workspace and explicitly supply the created report ID.")
    if target.display_name:
        item = client.get_report(target.workspace_id, identifier)
        if item.get("displayName") != target.display_name:
            raise ValidationError("Reconciliation report has an unexpected display name.")
    current_target = replace(target, report_id=identifier)
    result = verify(client, candidate, current_target)
    journal["observed_sha256"] = result["observed_sha256"]
    journal["status"] = "verified" if result["matches"] else "verification_failed"
    write_json(journal_path, journal, replace=True)
    if not result["matches"]:
        raise VerificationError("Reconciled report does not match the journal candidate. Review the retained backup.")
    return {"status": "verified", "report_id": identifier, "rendering_verified": False,
            "completion_basis": journal.get("completion_basis", "previously-completed")}
