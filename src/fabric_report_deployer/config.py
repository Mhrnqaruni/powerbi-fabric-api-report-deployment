"""Explicit target configuration. No default tenant, workspace or item discovery."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .util import object_keys, read_json, uuid_value


@dataclass(frozen=True)
class Target:
    tenant_id: str
    workspace_id: str
    semantic_model_id: str
    environment: str
    report_id: str | None = None
    display_name: str | None = None

    @classmethod
    def from_dict(cls, obj: Any) -> Target:
        object_keys(obj, {"tenant_id", "workspace_id", "semantic_model_id", "environment"},
                    {"report_id", "display_name"})
        tenant = uuid_value(obj["tenant_id"], "tenant_id")
        workspace = uuid_value(obj["workspace_id"], "workspace_id")
        model = uuid_value(obj["semantic_model_id"], "semantic_model_id")
        if obj["environment"] not in {"development", "test"}:
            raise ValidationError("This release permits development/test targets only.")
        report = obj.get("report_id")
        if report is not None:
            report = uuid_value(report, "report_id")
        name = obj.get("display_name")
        if name is not None and (not isinstance(name, str) or not name.strip()
                                 or len(name) > 128 or any(ord(c) < 32 for c in name)):
            raise ValidationError("display_name must be 1-128 printable characters.")
        if report is None and name is None:
            raise ValidationError("Creation requires display_name; updates require report_id.")
        return cls(tenant, workspace, model, obj["environment"], report, name)

    @classmethod
    def load(cls, path: Path) -> Target:
        return cls.from_dict(read_json(path))

    def public_dict(self) -> dict[str, Any]:
        # These are identifiers, not secrets, but plans are still private environment metadata.
        return asdict(self)

    @property
    def key(self) -> str:
        return f"{self.tenant_id}/{self.workspace_id}/{self.report_id or self.display_name}"
