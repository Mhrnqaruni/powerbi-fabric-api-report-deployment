"""Validate private run journals before they can authorize another operation.

A malformed journal is not equivalent to no outstanding write. These checks
provide fail-closed corruption detection, not a signature against a local attacker.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import Target
from .errors import ValidationError
from .util import read_json, uuid_value

STATUSES = {"prepared", "mutating", "verifying", "unknown", "verification_failed",
            "verified", "failed", "restored"}


def load_journal(path: Path) -> dict[str, Any]:
    value = read_json(path)
    required = {"version", "run_id", "target", "action", "report_id", "status",
                "operation_id", "desired_sha256", "before_sha256"}
    if not isinstance(value, dict) or not required <= value.keys():
        raise ValidationError("Incomplete run journal; inspect private state before retrying.")
    if type(value["version"]) is not int or value["version"] != 1:
        raise ValidationError("Unsupported run journal version.")
    for field, allowed in (("status", STATUSES), ("action", {"create", "update", "restore"})):
        if not isinstance(value[field], str) or value[field] not in allowed:
            raise ValidationError("Unrecognized run journal state or action.")
    if uuid_value(value["run_id"], "run_id") != path.parent.name:
        raise ValidationError("Journal directory does not match its run identity.")
    target = Target.from_dict(value["target"])
    for field in ("report_id", "operation_id"):
        if value[field] is not None:
            uuid_value(value[field], field)
    if target.report_id is not None and value["report_id"] != target.report_id:
        raise ValidationError("Journal report identity does not match its target.")
    for field in ("desired_sha256", "before_sha256"):
        checksum = value[field]
        if field == "before_sha256" and checksum is None:
            continue
        if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise ValidationError("Invalid run journal artifact checksum.")
    if ("write_completion_established" in value
            and type(value["write_completion_established"]) is not bool):
        raise ValidationError("Invalid journal completion evidence.")
    return value
