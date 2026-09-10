"""Validate declared column/measure references against a TMSL metadata contract.

This checks existence and column types. It does not execute DAX, check RLS, validate
business meaning, or prove that a visual renders correctly.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Iterator

from .artifacts import Artifact
from .errors import ValidationError
from .util import MAX_FILE, json_digest, json_loads, object_keys, read_json

TYPES = {"string", "int64", "double", "decimal", "dateTime", "boolean", "binary"}


def nodes(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


class ModelContract:
    def __init__(self, document: Any) -> None:
        object_keys(document, {"version", "tables"})
        if type(document["version"]) is not int or document["version"] != 1 or not isinstance(document["tables"], dict) or not document["tables"]:
            raise ValidationError("Model contract requires version 1 and nonempty tables.")
        self.document = document
        for table, metadata in document["tables"].items():
            if not isinstance(table, str) or not table:
                raise ValidationError("Contract table names cannot be empty.")
            object_keys(metadata, {"columns", "measures"})
            if not isinstance(metadata["columns"], dict) or not isinstance(metadata["measures"], list):
                raise ValidationError("Invalid contract column or measure collection.")
            if any(not isinstance(k, str) or not k or not isinstance(v, str) or v not in TYPES for k, v in metadata["columns"].items()):
                raise ValidationError("Unsupported contract column type or name.")
            measures = metadata["measures"]
            if any(not isinstance(m, str) or not m for m in measures) or len(set(measures)) != len(measures):
                raise ValidationError("Invalid or duplicate contract measures.")

    @classmethod
    def load(cls, path: Path) -> ModelContract:
        return cls(read_json(path))

    @property
    def fingerprint(self) -> str:
        return json_digest(self.document)

    @classmethod
    def from_model_definition(cls, definition: Any) -> ModelContract:
        if not isinstance(definition, dict) or not isinstance(definition.get("parts"), list):
            raise ValidationError("Semantic model did not return a TMSL definition.")
        parts = [p for p in definition["parts"] if isinstance(p, dict) and p.get("path") == "model.bim"]
        if len(parts) != 1 or parts[0].get("payloadType") != "InlineBase64":
            raise ValidationError("Exactly one InlineBase64 model.bim part is required.")
        encoded = parts[0].get("payload")
        if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_FILE + 2) // 3):
            raise ValidationError("TMSL model payload is oversized or invalid.")
        try:
            database = json_loads(base64.b64decode(encoded, validate=True))
            tables = database["model"]["tables"]
            result: dict[str, Any] = {}
            for table in tables:
                name = table["name"]
                if name in result:
                    raise ValidationError("Duplicate TMSL table.")
                columns: dict[str, str] = {}
                for column in table.get("columns", []):
                    if column["name"] in columns:
                        raise ValidationError("Duplicate TMSL column.")
                    columns[column["name"]] = column["dataType"]
                result[name] = {"columns": columns, "measures": [m["name"] for m in table.get("measures", [])]}
            return cls({"version": 1, "tables": result})
        except (ValueError, KeyError, TypeError):
            raise ValidationError("TMSL metadata cannot be interpreted safely.") from None

    def check_model(self, actual: ModelContract) -> None:
        for table, expected in self.document["tables"].items():
            found = actual.document["tables"].get(table)
            if found is None:
                raise ValidationError("A required table is absent from the target semantic model.")
            if any(found["columns"].get(name) != kind for name, kind in expected["columns"].items()):
                raise ValidationError("A required column is absent or its data type changed.")
            if not set(expected["measures"]) <= set(found["measures"]):
                raise ValidationError("A required measure is absent from the target semantic model.")

    def check_report(self, artifact: Artifact) -> None:
        references = 0
        for path in artifact.parts:
            if not path.startswith("definition/"):
                continue
            for node in nodes(artifact.json(path)):
                if any(key in node for key in {"Hierarchy", "HierarchyLevel", "VisualCalculation", "VariationSource"}):
                    raise ValidationError("Hierarchy, variation and visual-calculation references are outside this release's profile.")
                for kind, collection in (("Column", "columns"), ("Measure", "measures")):
                    if kind not in node:
                        continue
                    try:
                        expression = node[kind]
                        table = expression["Expression"]["SourceRef"]["Entity"]
                        name = expression["Property"]
                        available = self.document["tables"][table][collection]
                        if name not in available:
                            raise KeyError(name)
                    except (KeyError, TypeError):
                        raise ValidationError("Report field is not declared in the model contract; aliases/hierarchies are unsupported.") from None
                    references += 1
        if not references:
            raise ValidationError("Report contains no supported column or measure references.")
