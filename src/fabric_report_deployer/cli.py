"""Command-line interface. No command, validate, build and offline plan do not authenticate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence
from uuid import NAMESPACE_URL, uuid5

from . import __version__
from .artifacts import Artifact
from .auth import AzureCliTokenProvider
from .config import Target
from .contract import ModelContract
from .engine import deploy, load_backup, make_plan, reconcile, restore, verify
from .errors import DeploymentError, ValidationError
from .http import FabricClient
from .schemas import fetch_schemas, validate_upstream
from .util import read_json, write_json


def _client(target: Target, write: bool = False) -> FabricClient:
    return FabricClient(AzureCliTokenProvider(target.tenant_id), write_enabled=write)


def _offline_target() -> Target:
    # Deliberately synthetic. Offline plans are rejected by deploy, regardless of their IDs.
    values = [str(uuid5(NAMESPACE_URL, "fabric-report-deployer/offline/" + name))
              for name in ("tenant", "workspace", "model")]
    return Target(values[0], values[1], values[2], environment="test",
                  display_name="Synthetic example - offline only")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="fabric-report", description="Plan-first enhanced PBIR report deployment.")
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command")
    for name, help_text in {
        "validate": "Validate source structure and field contract; offline by default.",
        "build": "Build deterministic JSON parts without cloud access.",
        "plan": "Write an offline plan; --online performs non-mutating Fabric reads.",
        "deploy": "Apply a reviewed online plan to an explicitly confirmed target.",
        "verify": "Compare a deployed report with its source definition.",
    }.items():
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--source", type=Path, required=True)
        command.add_argument("--contract", type=Path, required=True)
        command.add_argument("--schema-cache", type=Path)
        if name != "validate":
            command.add_argument("--target", type=Path, required=name in {"deploy", "verify"})
        if name in {"build", "plan"}:
            command.add_argument("--out", type=Path, required=True)
        if name == "plan":
            command.add_argument("--online", action="store_true")
        if name == "deploy":
            command.add_argument("--plan", type=Path, required=True)
            command.add_argument("--confirm", required=True, help="Exact plan_sha256 from the reviewed plan.")
            command.add_argument("--expected-workspace", required=True)
            command.add_argument("--allow-create", action="store_true")
            command.add_argument("--state-dir", type=Path, default=Path(".fabric-report"))
    schemas = commands.add_parser("schemas", help="Acquire a Microsoft schema snapshot without cloud credentials.")
    schema_commands = schemas.add_subparsers(dest="schema_command", required=True)
    fetch = schema_commands.add_parser("fetch")
    sources = fetch.add_mutually_exclusive_group(required=True)
    sources.add_argument("--source", type=Path)
    sources.add_argument("--backup", type=Path)
    fetch.add_argument("--out", type=Path, required=True)
    inspect = commands.add_parser("inspect", help="Read an exact report's definition fingerprint.")
    inspect.add_argument("--target", type=Path, required=True)
    recovery = commands.add_parser("restore", help="Restore one report definition from a verified backup.")
    recovery.add_argument("--backup", type=Path, required=True)
    recovery.add_argument("--target", type=Path, required=True)
    recovery.add_argument("--schema-cache", type=Path, required=True)
    recovery.add_argument("--confirm", required=True, help="Exact backup_sha256.")
    recovery.add_argument("--expected-workspace", required=True)
    recovery.add_argument("--expected-current-hash", required=True)
    recovery.add_argument("--state-dir", type=Path, default=Path(".fabric-report"))
    repair = commands.add_parser("reconcile", help="Resume operation reads and verify a journal; sends no new write.")
    repair.add_argument("--run", type=Path, required=True)
    repair.add_argument("--expected-workspace", required=True)
    repair.add_argument("--report-id")
    repair.add_argument("--operation-id", help="Exact matching write operation ID recovered from service evidence.")
    repair.add_argument("--confirm-completed", help="Exact run ID; attest completion only after service-side investigation.")
    return root


def main(argv: Sequence[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    if args.command is None:
        root.print_help()
        return 0
    try:
        result: dict[str, Any] | None = None
        target: Target | None = None
        if args.command == "schemas":
            artifact = (Artifact.from_directory(args.source) if args.source
                        else load_backup(args.backup)[1])
            checksum = fetch_schemas(artifact, args.out)
            result = {"schema_manifest_sha256": checksum, "cache": str(args.out),
                      "note": "Review and retain this dependency snapshot before deployment."}
        elif args.command == "restore":
            target = Target.load(args.target)
            result = restore(_client(target, True), args.backup, target, confirmation=args.confirm,
                             expected_workspace=args.expected_workspace,
                             expected_current_hash=args.expected_current_hash, state=args.state_dir,
                             validate_schema=lambda item: validate_upstream(item, args.schema_cache))
        elif args.command == "reconcile":
            target = Target.from_dict(read_json(args.run / "journal.json")["target"])
            result = reconcile(_client(target), args.run, expected_workspace=args.expected_workspace,
                               report_id=args.report_id, operation_id=args.operation_id,
                               confirm_completed=args.confirm_completed)
        elif args.command == "inspect":
            target = Target.load(args.target)
            if not target.report_id:
                raise ValidationError("Inspect requires report_id; it never selects an item by name.")
            item = Artifact.from_definition(_client(target).report_definition(target.workspace_id, target.report_id))
            result = {"report_id": target.report_id, "artifact_sha256": item.fingerprint,
                      "semantic_model_id": item.model_id, "rendering_verified": False}
        else:
            artifact = Artifact.from_directory(args.source)
            contract = ModelContract.load(args.contract)
            contract.check_report(artifact)
            target = Target.load(args.target) if getattr(args, "target", None) else None
            candidate = artifact.bind(target.semantic_model_id) if target else artifact
            schema_hash = validate_upstream(candidate, args.schema_cache) if args.schema_cache else None
            if args.command == "validate":
                result = {"valid": True, "validation": "upstream-schema-and-contract" if schema_hash else "structural-and-contract",
                          "artifact_sha256": artifact.fingerprint, "part_count": len(artifact.parts),
                          "schema_manifest_sha256": schema_hash, "rendering_verified": False}
            elif args.command == "build":
                result = {"manifest": candidate.manifest(), "definition": candidate.definition()}
                write_json(args.out, result)
                result = {"output": str(args.out), "artifact_sha256": candidate.fingerprint,
                          "part_count": len(candidate.parts)}
            elif args.command == "plan":
                if args.online and target is None:
                    raise ValidationError("Online planning requires an explicit --target.")
                target = target or _offline_target()
                result = make_plan(artifact, contract, target, client=_client(target) if args.online else None,
                                   schema_sha256=schema_hash)
                write_json(args.out, result)
            elif args.command == "deploy":
                if not schema_hash or not target:
                    raise ValidationError("Deploy requires --schema-cache and --target.")
                result = deploy(_client(target, True), artifact, contract, target, read_json(args.plan),
                                confirmation=args.confirm, expected_workspace=args.expected_workspace,
                                schema_sha256=schema_hash, state=args.state_dir, allow_create=args.allow_create)
            elif args.command == "verify":
                if not target:
                    raise ValidationError("Verification requires a target.")
                result = verify(_client(target), artifact, target)
        print(json.dumps(result, indent=2, sort_keys=True))
        if args.command == "reconcile" and result and result.get("status") == "failed":
            return 4
        if args.command == "verify" and result and not result["matches"]:
            return 6
        return 0
    except DeploymentError as error:
        print(f"ERROR [{type(error).__name__}]: {error}", file=sys.stderr)
        if args.command in {"deploy", "restore", "reconcile"}:
            print("Preserve private run journals/backups. No automatic rollback or repeated write was attempted.", file=sys.stderr)
        return error.exit_code
    except (OSError, KeyError, TypeError, RecursionError):
        print("ERROR: Invalid input, unexpected API structure, or inaccessible state. Details suppressed to protect credentials/data.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. A sent cloud write may still be running; reconcile its journal before retrying.", file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
