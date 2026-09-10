"""Explicit, validated target configuration for both Python and CLI callers."""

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

    def __post_init__(self) -> None:
        # dataclass construction and dataclasses.replace must enforce the same guards
        # as JSON loading. Environment labels remain operator assertions, not discovery.
        for name in ("tenant_id", "workspace_id", "semantic_model_id"):
            object.__setattr__(self, name, uuid_value(getattr(self, name), name))
        if not isinstance(self.environment, str) or self.environment not in {"development", "test"}:
            raise ValidationError("This release permits development/test targets only.")
        if self.report_id is not None:
            object.__setattr__(self, "report_id", uuid_value(self.report_id, "report_id"))
        name = self.display_name
        if name is not None and (not isinstance(name, str) or not name.strip()
                                 or len(name) > 128 or any(ord(c) < 32 for c in name)):
            raise ValidationError("display_name must be 1-128 printable characters.")
        if self.report_id is None and name is None:
            raise ValidationError("Creation requires display_name; updates require report_id.")

    @classmethod
    def from_dict(cls, obj: Any) -> Target:
        object_keys(obj, {"tenant_id", "workspace_id", "semantic_model_id", "environment"},
                    {"report_id", "display_name"})
        return cls(**obj)

    @classmethod
    def load(cls, path: Path) -> Target:
        return cls.from_dict(read_json(path))

    def public_dict(self) -> dict[str, Any]:
        # Identifiers are not secrets, but plans are still private environment metadata.
        return asdict(self)

    @property
    def key(self) -> str:
        return f"{self.tenant_id}/{self.workspace_id}/{self.report_id or self.display_name}"
