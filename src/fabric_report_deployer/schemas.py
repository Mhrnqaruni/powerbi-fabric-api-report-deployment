"""Explicit schema acquisition followed by offline, hash-checked upstream validation.

Schema acquisition is unauthenticated and restricted to Microsoft's schema host.
Validation never retrieves a URL. A cache manifest must be reviewed as a dependency
snapshot; a hash proves integrity relative to the manifest, not publisher identity.
"""

from __future__ import annotations

import urllib.parse
from pathlib import Path
from typing import Any

from .artifacts import Artifact
from .contract import nodes
from .errors import ValidationError
from .http import Transport, TransportFailure, UrllibTransport
from .util import MAX_FILE, canonical, digest, json_digest, json_loads, private_dir, read_bytes, read_json, write_json

PREFIX = "https://developer.microsoft.com/json-schemas/fabric/"


def schema_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if (not value.startswith(PREFIX) or parsed.netloc != "developer.microsoft.com"
            or parsed.query or parsed.fragment or "%" in parsed.path or "\\" in value
            or any(ord(c) < 32 for c in value) or any(p in {".", ".."} for p in parsed.path.split("/"))
            or not parsed.path.endswith(".json")):
        raise ValidationError("Schema reference is outside the approved Microsoft schema namespace.")
    return value


def roots(artifact: Artifact) -> set[str]:
    result: set[str] = set()
    for path in artifact.parts:
        if path.startswith("definition/") or path == "definition.pbir":
            result.add(schema_url(artifact.json(path)["$schema"]))
    return result


def fetch_schemas(artifact: Artifact, destination: Path, *, transport: Transport | None = None) -> str:
    """Fetch a version-addressed dependency graph. Never overwrite an existing manifest."""
    transport = transport or UrllibTransport()
    private_dir(destination)
    if (destination / "manifest.json").exists():
        raise ValidationError("Schema cache exists. Use a new directory for a reviewed refresh.")
    pending = list(sorted(roots(artifact)))
    entries: dict[str, Any] = {}
    total = 0
    while pending:
        url = pending.pop(0)
        if url in entries:
            continue
        if len(entries) >= 128:
            raise ValidationError("Schema dependency graph exceeds the limit.")
        schema_url(url)
        try:
            response = transport.request("GET", url, {"Accept": "application/json"}, None, 30)
        except TransportFailure:
            raise ValidationError("Schema download failed. No validation or cloud deployment was attempted.") from None
        if response.status != 200 or len(response.body) > MAX_FILE:
            raise ValidationError("Schema download returned a non-200 response or exceeded limits.")
        document = json_loads(response.body)
        if not isinstance(document, dict):
            raise ValidationError("Schema document must be an object.")
        total += len(response.body)
        if total > 32 * 1024 * 1024:
            raise ValidationError("Schema dependency graph is too large.")
        payload = canonical(document)
        filename = digest(url.encode()) + ".json"
        write_json(destination / filename, document)
        entries[url] = {"file": filename, "sha256": digest(payload)}
        for node in nodes(document):
            reference = node.get("$ref")
            if not isinstance(reference, str) or reference.startswith("#"):
                continue
            resolved = urllib.parse.urldefrag(urllib.parse.urljoin(url, reference))[0]
            pending.append(schema_url(resolved))
    manifest = {"version": 1, "entries": entries}
    write_json(destination / "manifest.json", manifest)
    return json_digest(manifest)


def validate_upstream(artifact: Artifact, directory: Path) -> str:
    try:
        from jsonschema import validators
        from referencing import Registry, Resource
    except ImportError:
        raise ValidationError("Install the schema extra: python -m pip install -e '.[schema]'.") from None
    manifest = read_json(directory / "manifest.json")
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or not isinstance(manifest.get("entries"), dict):
        raise ValidationError("Invalid schema cache manifest.")
    documents: dict[str, Any] = {}
    registry: Any = Registry()  # No retrieve callback: network resolution is impossible.
    for url, entry in manifest["entries"].items():
        schema_url(url)
        filename = digest(url.encode()) + ".json"
        if not isinstance(entry, dict) or entry.get("file") != filename:
            raise ValidationError("Invalid schema cache path.")
        content = read_bytes(directory / filename)
        if digest(content) != entry.get("sha256"):
            raise ValidationError("Schema cache checksum mismatch.")
        document = json_loads(content)
        documents[url] = document
        try:
            resource = Resource.from_contents(document)
            registry = registry.with_resource(url, resource)
            if isinstance(document.get("$id"), str):
                registry = registry.with_resource(schema_url(document["$id"]), resource)
        except Exception:
            raise ValidationError("Cached JSON schema has invalid metadata.") from None
    for path in artifact.parts:
        if not (path.startswith("definition/") or path == "definition.pbir"):
            continue
        document = artifact.json(path)
        url = document.get("$schema")
        if url not in documents:
            raise ValidationError("A required Microsoft schema is not present in the cache.")
        try:
            schema = documents[url]
            validator_type = validators.validator_for(schema)
            validator_type.check_schema(schema)
            validator_type(schema, registry=registry).validate(document)
        except Exception:
            # Avoid echoing instance values: filters/bookmarks can contain private data.
            raise ValidationError("Microsoft schema validation failed or a referenced schema is unavailable: " + path) from None
    return json_digest(manifest)
