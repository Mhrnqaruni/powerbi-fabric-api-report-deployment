"""Opt-in, real disposable-workspace lifecycle. Never invoked by ordinary tests/CI.

Creates one uniquely named report, updates it, verifies a no-op, and restores its
prior definition. It does NOT delete the report or model. Cleanup is an explicit
owner action after reviewing the private evidence. No rendering claim is made.
"""
from __future__ import annotations

import argparse
import json
import platform
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.auth import AzureCliTokenProvider
from fabric_report_deployer.config import Target
from fabric_report_deployer.contract import ModelContract
from fabric_report_deployer.engine import deploy, make_plan, restore, verify
from fabric_report_deployer.errors import DeploymentError, ValidationError
from fabric_report_deployer.http import FabricClient
from fabric_report_deployer.schemas import validate_upstream
from fabric_report_deployer.util import canonical, read_json, uuid_value, write_json


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=Path("examples/Synthetic.Report"))
    parser.add_argument("--contract", type=Path, default=Path("examples/model-contract.json"))
    parser.add_argument("--schema-cache", type=Path, required=True)
    parser.add_argument("--expected-workspace", required=True)
    parser.add_argument("--candidate-sha", required=True, help="Exact reviewed Git commit, recorded as supplied; verify it before invoking.")
    parser.add_argument("--output", type=Path, default=Path(".fabric-report/live"))
    parser.add_argument("--execute-disposable-lifecycle", action="store_true")
    args = parser.parse_args(argv)
    target = Target.load(args.target)
    if (not args.execute_disposable_lifecycle or target.report_id is not None
            or target.workspace_id != uuid_value(args.expected_workspace, "expected workspace")):
        raise ValidationError("Requires explicit disposable-lifecycle approval, matching workspace, and no existing report_id.")
    if len(args.candidate_sha) != 40 or any(c not in "0123456789abcdef" for c in args.candidate_sha):
        raise ValidationError("Supply the exact reviewed 40-character Git commit SHA.")
    target = replace(target, display_name="frd-smoke-" + uuid4().hex[:12])
    artifact = Artifact.from_directory(args.source)
    contract = ModelContract.load(args.contract)
    contract.check_report(artifact)
    schema_hash = validate_upstream(artifact.bind(target.semantic_model_id), args.schema_cache)
    run = args.output / uuid4().hex
    state = run / "state"
    write_json(run / "target.json", target.public_dict())
    client = FabricClient(AzureCliTokenProvider(target.tenant_id), write_enabled=True)

    def apply(source, selected, name):
        plan = make_plan(source, contract, selected, client=client, schema_sha256=schema_hash)
        write_json(run / (name + "-plan.json"), plan)
        return deploy(client, source, contract, selected, plan, confirmation=plan["plan_sha256"],
                      expected_workspace=target.workspace_id, schema_sha256=schema_hash,
                      state=state, allow_create=selected.report_id is None)

    created = apply(artifact, target, "create")
    target = replace(target, report_id=created["report_id"])
    write_json(run / "created-target.json", target.public_dict())
    checks = {"create": created, "initial_verify": verify(client, artifact, target)}
    changed_parts = dict(artifact.parts)
    page_path = "definition/pages/price_overview/page.json"
    page = artifact.json(page_path)
    page["displayName"] += " - smoke update"
    changed_parts[page_path] = canonical(page)
    changed = Artifact(changed_parts)
    validate_upstream(changed.bind(target.semantic_model_id), args.schema_cache)
    checks["update"] = apply(changed, target, "update")
    checks["repeat"] = apply(changed, target, "repeat")
    if checks["repeat"]["status"] != "noop":
        raise ValidationError("Repeated deployment did not become a no-op.")
    backup_path = Path(checks["update"]["run_directory"]) / "backup.json"
    backup = read_json(backup_path)
    checks["restore"] = restore(client, backup_path, target, confirmation=backup["backup_sha256"],
        expected_workspace=target.workspace_id, expected_current_hash=changed.bind(target.semantic_model_id).fingerprint,
        state=state, validate_schema=lambda candidate: validate_upstream(candidate, args.schema_cache))
    checks["restored_verify"] = verify(client, artifact, target)
    if not checks["restored_verify"]["matches"]:
        raise ValidationError("Restored report does not match the original example.")
    evidence = {"candidate_sha_supplied_by_operator": args.candidate_sha,
                "python": platform.python_version(), "platform": platform.platform(),
                "schema_manifest_sha256": schema_hash, "checks": checks,
                "rendering_verified": False, "cleanup": "owner must delete only the newly created smoke report after review"}
    write_json(run / "evidence.json", evidence)
    print(json.dumps({"status": "api-lifecycle-verified", "private_evidence": str(run / "evidence.json"),
                      "created_report_id": target.report_id, "rendering_verified": False}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DeploymentError as error:
        print("Lifecycle stopped:", type(error).__name__, str(error))
        print("Preserve private state. Do not repeat after an unknown outcome; reconcile first.")
        raise SystemExit(error.exit_code) from None
