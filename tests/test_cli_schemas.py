from __future__ import annotations

import json
from dataclasses import replace

import pytest

from conftest import IDS, ROOT, QueueTransport
from fabric_report_deployer import cli
from fabric_report_deployer.artifacts import Artifact
from fabric_report_deployer.errors import ValidationError
from fabric_report_deployer.http import Response
from fabric_report_deployer.schemas import PREFIX, fetch_schemas, roots, schema_url, validate_upstream
from fabric_report_deployer.util import canonical, digest, read_json, write_json

BASE_ARGS = ["--source", str(ROOT / "examples/Synthetic.Report"),
             "--contract", str(ROOT / "examples/model-contract.json")]


@pytest.fixture
def no_auth(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Offline CLI paths must not create a cloud client.")
    monkeypatch.setattr(cli, "_client", forbidden)


def test_help_does_not_authenticate(no_auth, capsys):
    assert cli.main([]) == 0
    assert "plan" in capsys.readouterr().out


def test_offline_validate(no_auth, capsys):
    assert cli.main(["validate", *BASE_ARGS]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["valid"] and body["part_count"] == 17
    assert body["validation"] == "structural-and-contract"
    assert not body["rendering_verified"]


def test_offline_plan(no_auth, capsys, tmp_path):
    path = tmp_path / "plan.json"
    assert cli.main(["plan", *BASE_ARGS, "--out", str(path)]) == 0
    plan = read_json(path)
    assert plan["mode"] == "offline"
    assert plan["plan_sha256"] in capsys.readouterr().out


def test_build_and_refuse_overwrite(no_auth, capsys, tmp_path):
    path = tmp_path / "build.json"
    args = ["build", *BASE_ARGS, "--out", str(path)]
    assert cli.main(args) == 0
    assert read_json(path)["definition"]["format"] == "PBIR"
    assert cli.main(args) != 0
    assert "Output exists" in capsys.readouterr().err


def test_online_plan_requires_target(no_auth, tmp_path):
    assert cli.main(["plan", *BASE_ARGS, "--online", "--out", str(tmp_path / "p")]) == 2


def test_placeholder_target_fails_before_auth(no_auth, tmp_path):
    path = tmp_path / "target.json"
    write_json(path, {"tenant_id": "YOUR_TENANT_ID", "workspace_id": "YOUR_WORKSPACE_ID",
                      "semantic_model_id": "YOUR_MODEL_ID", "environment": "test", "display_name": "Demo"})
    assert cli.main(["plan", *BASE_ARGS, "--target", str(path), "--out", str(tmp_path / "p")]) == 2


def test_inspect_requires_exact_report(no_auth, target, tmp_path):
    path = tmp_path / "target.json"
    write_json(path, target.public_dict())
    assert cli.main(["inspect", "--target", str(path)]) == 2


def test_cli_verify_uses_readonly_client(monkeypatch, memory, client, artifact, target, tmp_path, capsys):
    target = replace(target, report_id=IDS["report"])
    memory.reports[target.report_id] = {"displayName": target.display_name,
                                      "definition": artifact.bind(target.semantic_model_id).definition()}
    path = tmp_path / "target.json"
    write_json(path, target.public_dict())
    client.write_enabled = False
    monkeypatch.setattr(cli, "_client", lambda selected, write=False: client)
    assert cli.main(["verify", *BASE_ARGS, "--target", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["matches"]
    assert not memory.writes


def cache_for(artifact, directory, *, rejecting=False, external=False):
    """Tiny test schemas, explicitly NOT Microsoft's production schemas."""
    entries = {}
    for url in roots(artifact):
        schema = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}
        if rejecting:
            schema["required"] = ["nonexistent_test_property"]
        if external:
            schema["$ref"] = PREFIX + "missing-test-schema.json"
        filename = digest(url.encode()) + ".json"
        write_json(directory / filename, schema)
        entries[url] = {"file": filename, "sha256": digest(canonical(schema))}
    write_json(directory / "manifest.json", {"version": 1, "entries": entries})


def test_offline_schema_cache_validation(artifact, tmp_path):
    cache_for(artifact, tmp_path)
    assert len(validate_upstream(artifact, tmp_path)) == 64


def test_schema_validation_reports_failure_without_instance_data(artifact, tmp_path):
    cache_for(artifact, tmp_path, rejecting=True)
    with pytest.raises(ValidationError, match="Microsoft schema validation failed") as error:
        validate_upstream(artifact, tmp_path)
    assert "synthetic" not in str(error.value).lower()


def test_missing_reference_never_downloads(artifact, tmp_path):
    cache_for(artifact, tmp_path, external=True)
    with pytest.raises(ValidationError, match="referenced schema is unavailable"):
        validate_upstream(artifact, tmp_path)


def test_schema_manifest_tampering(artifact, tmp_path):
    cache_for(artifact, tmp_path)
    entry = next(iter(read_json(tmp_path / "manifest.json")["entries"].values()))
    (tmp_path / entry["file"]).write_bytes(b"{}")
    with pytest.raises(ValidationError, match="checksum"):
        validate_upstream(artifact, tmp_path)


def test_missing_schema(artifact, tmp_path):
    write_json(tmp_path / "manifest.json", {"version": 1, "entries": {}})
    with pytest.raises(ValidationError, match="not present"):
        validate_upstream(artifact, tmp_path)


@pytest.mark.parametrize("url", ["http://developer.microsoft.com/json-schemas/fabric/a.json",
    "https://evil.example/a.json", PREFIX + "a.json?token=secret", PREFIX + "a.json#part",
    PREFIX + "%2e%2e/a.json", PREFIX + "a.txt"])
def test_schema_host_and_path_restrictions(url):
    with pytest.raises(ValidationError):
        schema_url(url)


def test_schema_fetch_is_unauthenticated_and_hash_locked(artifact, tmp_path):
    schema = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}
    transport = QueueTransport([Response(200, {}, canonical(schema)) for _ in roots(artifact)])
    result = fetch_schemas(artifact, tmp_path, transport=transport)
    assert result == validate_upstream(artifact, tmp_path)
    assert all(call[0] == "GET" and "Authorization" not in call[2] for call in transport.calls)
    with pytest.raises(ValidationError, match="exists"):
        fetch_schemas(artifact, tmp_path, transport=transport)


def test_schema_fetch_follows_graph(artifact, tmp_path):
    root_urls = sorted(roots(artifact))
    schema = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object",
              "$ref": PREFIX + "shared-test.json"}
    leaf = {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}
    transport = QueueTransport([Response(200, {}, canonical(schema)) for _ in root_urls]
                               + [Response(200, {}, canonical(leaf))])
    fetch_schemas(artifact, tmp_path, transport=transport)
    assert len(transport.calls) == len(root_urls) + 1
    validate_upstream(artifact, tmp_path)


def test_declared_schema_role_cannot_be_substituted(artifact):
    parts = dict(artifact.parts)
    page_path = "definition/pages/price_overview/page.json"
    page = artifact.json(page_path)
    page["$schema"] = artifact.json("definition/version.json")["$schema"]
    parts[page_path] = canonical(page)
    with pytest.raises(ValidationError, match="schema role"):
        Artifact(parts).validate()


def test_duplicate_query_refs_are_rejected(artifact):
    parts = dict(artifact.parts)
    path = "definition/pages/price_overview/visuals/close_trend/visual.json"
    visual = artifact.json(path)
    state = visual["visual"]["query"]["queryState"]
    roles = list(state.values())
    roles[1]["projections"][0]["queryRef"] = roles[0]["projections"][0]["queryRef"]
    parts[path] = canonical(visual)
    with pytest.raises(ValidationError, match="queryRef"):
        Artifact(parts).validate()


def test_live_script_refuses_missing_approval_before_auth(tmp_path, target, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_smoke", ROOT / "scripts/live_smoke.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target_path = tmp_path / "target.json"
    write_json(target_path, target.public_dict())
    monkeypatch.setattr(module, "AzureCliTokenProvider", lambda *_: pytest.fail("Not authorized to authenticate"))
    with pytest.raises(ValidationError, match="approval"):
        module.main(["--target", str(target_path), "--schema-cache", str(tmp_path / "cache"),
                     "--expected-workspace", target.workspace_id, "--candidate-sha", "a" * 40])


def test_module_entrypoint_help_is_offline(tmp_path):
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    run = subprocess.run([sys.executable, "-m", "fabric_report_deployer"], cwd=tmp_path,
                         env=env, capture_output=True, text=True, timeout=10, check=True)
    assert "plan" in run.stdout
    assert not list(tmp_path.iterdir())
