"""Enhanced PBIR loading, structural checks, canonical builds and definition comparison."""

from __future__ import annotations

import base64
import copy
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .util import (MAX_FILE, MAX_PARTS, MAX_TOTAL, canonical, digest, json_digest,
                   json_loads, no_symlink, read_bytes, safe_identifier, safe_part_path,
                   uuid_value)

REQUIRED = {"definition.pbir", "definition/report.json", "definition/version.json",
            "definition/pages/pages.json"}
IGNORED = {".platform", ".gitignore"}
VISUAL_TYPES = {"lineChart", "clusteredColumnChart", "barChart", "areaChart", "card", "tableEx"}
SCHEMA_PREFIX = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
SCHEMA_ROLES = {
    "definition.pbir": "definitionProperties",
    "definition/report.json": "definition/report",
    "definition/version.json": "definition/versionMetadata",
    "definition/pages/pages.json": "definition/pagesMetadata",
}


def _schema_role(path: str) -> str | None:
    if path in SCHEMA_ROLES:
        return SCHEMA_ROLES[path]
    if re.fullmatch(r"definition/pages/[^/]+/page.json", path):
        return "definition/page"
    if re.fullmatch(r"definition/pages/[^/]+/visuals/[^/]+/visual.json", path):
        return "definition/visualContainer"
    return None



def _numeric_normalize(value: Any) -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValidationError("Non-finite numeric values are not supported.")
        return int(value) if value.is_integer() else value
    if isinstance(value, dict):
        return {k: _numeric_normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_numeric_normalize(v) for v in value]
    return value


def model_binding(document: dict[str, Any]) -> str:
    try:
        reference = document["datasetReference"]
        if not isinstance(reference, dict) or set(reference) != {"byConnection"}:
            raise ValidationError("A deployed report must have exactly one byConnection binding.")
        connection = reference["byConnection"]["connectionString"]
        if not isinstance(connection, str):
            raise ValidationError("Invalid semantic-model connection string.")
        values = [v.strip() for k, _, v in (p.partition("=") for p in connection.split(";"))
                  if k.strip().lower() == "semanticmodelid"]
        if len(values) != 1:
            raise ValidationError("Binding must contain exactly one semanticmodelid.")
        return uuid_value(values[0], "semanticmodelid")
    except (KeyError, TypeError, AttributeError):
        raise ValidationError("Report binding cannot be interpreted safely.") from None


def _allowed(path: str) -> bool:
    # A Microsoft URL on an arbitrary file is not a supported report-part contract.
    # Optional bookmarks/mobile/extensions need their own tests before being accepted.
    if _schema_role(path) is not None:
        return True
    if path.startswith("StaticResources/"):
        return Path(path).suffix.lower() in {".json", ".png", ".jpg", ".jpeg"}
    return False


@dataclass(frozen=True)
class Artifact:
    parts: dict[str, bytes]

    @classmethod
    def from_directory(cls, root: Path) -> Artifact:
        no_symlink(root)
        if not root.is_dir():
            raise ValidationError("Source must be a PBIR report directory.")
        parts: dict[str, bytes] = {}
        total = 0
        for path in sorted(root.rglob("*")):
            no_symlink(path)
            relative = path.relative_to(root).as_posix()
            if path.is_dir() or relative.split("/")[0] in {".pbi", ".git"} or relative in IGNORED:
                continue
            relative = safe_part_path(relative)
            if not _allowed(relative):
                raise ValidationError("Unsupported file in report source; legacy layouts and custom assets are not deployed.")
            value = read_bytes(path)
            total += len(value)
            if total > MAX_TOTAL or len(parts) >= MAX_PARTS:
                raise ValidationError("Report exceeds the artifact size or part-count limit.")
            parts[relative] = value
        result = cls._canonical_parts(parts)
        result.validate()
        return result

    @classmethod
    def from_definition(cls, definition: Any) -> Artifact:
        if not isinstance(definition, dict) or definition.get("format", "PBIR") != "PBIR":
            raise ValidationError("Only enhanced PBIR is supported; migrate PBIR-Legacy before deployment.")
        items = definition.get("parts")
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_PARTS:
            raise ValidationError("Invalid definition parts.")
        result: dict[str, bytes] = {}
        total = 0
        seen: set[str] = set()
        for part in items:
            if not isinstance(part, dict):
                raise ValidationError("Invalid definition part.")
            name = safe_part_path(part.get("path"))
            if name.casefold() in seen:
                raise ValidationError("Duplicate or case-colliding definition part.")
            seen.add(name.casefold())
            encoded = part.get("payload")
            if (part.get("payloadType") != "InlineBase64" or not isinstance(encoded, str)
                    or len(encoded) > 4 * ((MAX_FILE + 2) // 3)):
                raise ValidationError("Unsupported or oversized definition payload.")
            try:
                value = base64.b64decode(encoded, validate=True)
            except ValueError:
                raise ValidationError("Invalid base64 definition payload.") from None
            total += len(value)
            if len(value) > MAX_FILE or total > MAX_TOTAL:
                raise ValidationError("Definition exceeds size limits.")
            if name == ".platform":
                continue
            if not _allowed(name):
                raise ValidationError("Unsupported part in remote report definition.")
            result[name] = value
        artifact = cls._canonical_parts(result)
        artifact.validate()
        return artifact

    @classmethod
    def _canonical_parts(cls, parts: dict[str, bytes]) -> Artifact:
        names = [p.casefold() for p in parts]
        if len(set(names)) != len(names):
            raise ValidationError("Case-colliding paths are not portable and are refused.")
        result: dict[str, bytes] = {}
        for name, data in sorted(parts.items()):
            if name.endswith(".json") or name == "definition.pbir":
                value = json_loads(data)
                if not isinstance(value, dict):
                    raise ValidationError("Report JSON parts must contain objects.")
                result[name] = canonical(_numeric_normalize(value))
            else:
                result[name] = data
        return cls(result)

    def json(self, path: str) -> dict[str, Any]:
        value = json_loads(self.parts[path])
        if not isinstance(value, dict):
            raise ValidationError("Report JSON parts must contain objects.")
        return value

    def bind(self, semantic_model_id: str) -> Artifact:
        identifier = uuid_value(semantic_model_id, "semantic_model_id")
        parts = dict(self.parts)
        document = copy.deepcopy(self.json("definition.pbir"))
        document["datasetReference"] = {"byConnection": {"connectionString": f"semanticmodelid={identifier}"}}
        parts["definition.pbir"] = canonical(document)
        return Artifact(parts)

    @property
    def model_id(self) -> str:
        return model_binding(self.json("definition.pbir"))

    def validate(self) -> None:
        if not isinstance(self.parts, dict) or not 1 <= len(self.parts) <= MAX_PARTS:
            raise ValidationError("Invalid artifact part collection.")
        total = 0
        seen: set[str] = set()
        for path, payload in self.parts.items():
            safe_part_path(path)
            if path.casefold() in seen:
                raise ValidationError("Case-colliding artifact paths are not supported.")
            seen.add(path.casefold())
            if not isinstance(payload, bytes) or len(payload) > MAX_FILE:
                raise ValidationError("Artifact payload must be bounded bytes.")
            total += len(payload)
            if total > MAX_TOTAL:
                raise ValidationError("Artifact exceeds the total size limit.")
        for path in self.parts:
            if not _allowed(safe_part_path(path)):
                raise ValidationError("Unsupported report part; nothing is silently dropped.")
        if not REQUIRED <= self.parts.keys():
            raise ValidationError("Enhanced PBIR is missing required definition files.")
        binding = self.json("definition.pbir")
        reference = binding.get("datasetReference")
        if not isinstance(reference, dict) or set(reference) not in ({"byPath"}, {"byConnection"}):
            raise ValidationError("Report must have exactly one dataset reference.")
        if "byConnection" in reference:
            model_binding(binding)
        elif (not isinstance(reference["byPath"], dict)
              or not isinstance(reference["byPath"].get("path"), str)):
            raise ValidationError("Invalid local model reference.")
        for name in self.parts:
            if name.startswith("definition/") or name == "definition.pbir":
                schema = self.json(name).get("$schema")
                if not isinstance(schema, str) or not schema.startswith(SCHEMA_PREFIX):
                    raise ValidationError("PBIR definition part is missing its Microsoft schema URL.")
                role = _schema_role(name)
                if role and not re.fullmatch(re.escape(SCHEMA_PREFIX + role) + r"/\d+\.\d+\.\d+/schema.json", schema):
                    raise ValidationError("PBIR file declares the wrong schema role for its path.")
        page_names: set[str] = set()
        visual_count = 0
        for name in self.parts:
            match = re.fullmatch(r"definition/pages/([^/]+)/page.json", name)
            if not match:
                continue
            page = self.json(name)
            identifier = safe_identifier(page.get("name"))
            if match.group(1) != identifier or identifier in page_names:
                raise ValidationError("Page identity does not match its path.")
            page_names.add(identifier)
            if not isinstance(page.get("displayName"), str) or not page["displayName"].strip():
                raise ValidationError("Page displayName is required.")
            for dimension in ("width", "height"):
                value = page.get(dimension)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                    raise ValidationError("Pages require positive dimensions.")
            tabs: set[float] = set()
            for visual_path in self.parts:
                visual_match = re.fullmatch(r"definition/pages/" + re.escape(identifier)
                                            + r"/visuals/([^/]+)/visual.json", visual_path)
                if not visual_match:
                    continue
                visual = self.json(visual_path)
                if safe_identifier(visual.get("name")) != visual_match.group(1):
                    raise ValidationError("Visual identity does not match its path.")
                configuration = visual.get("visual", {})
                if not isinstance(configuration, dict):
                    raise ValidationError("Visual configuration must be an object.")
                if (not isinstance(configuration.get("visualType"), str)
                        or configuration["visualType"] not in VISUAL_TYPES):
                    raise ValidationError("Unsupported visual type; this release supports ordinary built-in charts/cards/tables.")
                query = configuration.get("query", {})
                query_state = query.get("queryState", {}) if isinstance(query, dict) else {}
                if not isinstance(query_state, dict) or not query_state:
                    raise ValidationError("Supported visuals must declare queryState projections.")
                references: set[str] = set()
                for projection_state in query_state.values():
                    projections = projection_state.get("projections") if isinstance(projection_state, dict) else None
                    if not isinstance(projections, list) or not projections:
                        raise ValidationError("Visual projection roles cannot be empty.")
                    for projection in projections:
                        if not isinstance(projection, dict) or not isinstance(projection.get("field"), dict):
                            raise ValidationError("Visual projections require explicit fields.")
                        query_ref = projection.get("queryRef")
                        if not isinstance(query_ref, str) or not query_ref or query_ref in references:
                            raise ValidationError("Visual queryRef values must be nonempty and unique.")
                        references.add(query_ref)
                position = visual.get("position", {})
                if not isinstance(position, dict):
                    raise ValidationError("Visual position must be an object.")
                if any(type(position.get(k)) not in {int, float} for k in ("x", "y", "width", "height", "tabOrder")):
                    raise ValidationError("Visual position and keyboard tab order are required.")
                if (position["x"] < 0 or position["y"] < 0 or position["width"] <= 0
                        or position["height"] <= 0 or position["x"] + position["width"] > page["width"]
                        or position["y"] + position["height"] > page["height"]):
                    raise ValidationError("Visual is outside the page canvas.")
                if position["tabOrder"] in tabs:
                    raise ValidationError("Duplicate visual tab order on a page.")
                tabs.add(position["tabOrder"])
                visual_count += 1
        if not page_names or not visual_count:
            raise ValidationError("At least one page and one supported visual are required.")
        for path in self.parts:
            match = re.match(r"definition/pages/([^/]+)/", path)
            if match and match.group(1) not in page_names:
                raise ValidationError("Orphaned page/visual definition.")
        order = self.json("definition/pages/pages.json")
        page_order = order.get("pageOrder")
        if (not isinstance(page_order, list) or len(page_order) != len(page_names)
                or any(not isinstance(n, str) for n in page_order) or set(page_order) != page_names
                or not isinstance(order.get("activePageName"), str)
                or order["activePageName"] not in page_names):
            raise ValidationError("Page ordering must name each page once and select an existing active page.")

    def definition(self) -> dict[str, Any]:
        return {"format": "PBIR", "parts": [
            {"path": path, "payload": base64.b64encode(data).decode("ascii"), "payloadType": "InlineBase64"}
            for path, data in sorted(self.parts.items())
        ]}

    def manifest(self) -> dict[str, Any]:
        parts = []
        for path, data in sorted(self.parts.items()):
            # The service can expand a binding connection string. Compare model identity,
            # not server-added connection-string spelling; preserve all other JSON fields.
            if path == "definition.pbir" and "byConnection" in self.json(path)["datasetReference"]:
                document = copy.deepcopy(self.json(path))
                document["datasetReference"]["byConnection"]["connectionString"] = f"semanticmodelid={self.model_id}"
                data = canonical(document)
            parts.append({"path": path, "sha256": digest(data), "bytes": len(data)})
        return {"format": "PBIR", "parts": parts, "sha256": json_digest(parts)}

    @property
    def fingerprint(self) -> str:
        return self.manifest()["sha256"]

    def difference(self, previous: Artifact) -> dict[str, list[str]]:
        before = {p["path"]: p["sha256"] for p in previous.manifest()["parts"]}
        after = {p["path"]: p["sha256"] for p in self.manifest()["parts"]}
        return {"added": sorted(after.keys() - before.keys()),
                "removed": sorted(before.keys() - after.keys()),
                "changed": sorted(k for k in before.keys() & after.keys() if before[k] != after[k])}
