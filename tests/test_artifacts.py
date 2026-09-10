import base64
import copy
import csv
import hashlib
import importlib.util
import io
import json
import shutil

import pytest

from fabric_report_deployer.artifacts import Artifact, model_binding
from fabric_report_deployer.config import Target
from fabric_report_deployer.contract import ModelContract
from fabric_report_deployer.errors import ValidationError
from fabric_report_deployer.util import canonical, json_loads, safe_part_path, uuid_value

from conftest import IDS, ROOT, changed


@pytest.mark.parametrize("payload", [b'{"a":1,"a":2}', b'{"v":NaN}', b'{"v":Infinity}', b'\xff', b'{bad'])
def test_strict_json_rejects(payload):
    with pytest.raises(ValidationError):
        json_loads(payload)


@pytest.mark.parametrize("path", ["../secret", "/tmp/file", "a/../file", "a\\file", "a//file", "a/%2e/file", "C:file", "a/./b", "a\nfile"])
def test_unsafe_parts(path):
    with pytest.raises(ValidationError):
        safe_part_path(path)


@pytest.mark.parametrize("value", ["YOUR_WORKSPACE_ID", "00000000-0000-0000-0000-000000000000", "", None, 123])
def test_placeholder_uuid(value):
    with pytest.raises(ValidationError):
        uuid_value(value, "workspace")


def test_example_has_three_pages_nine_visuals(artifact):
    assert len([n for n in artifact.parts if n.endswith("/page.json")]) == 3
    assert len([n for n in artifact.parts if n.endswith("/visual.json")]) == 9
    assert len(artifact.parts) == 17


def test_bind_is_pure_and_deterministic(artifact):
    before = copy.deepcopy(artifact.parts)
    a = artifact.bind(IDS["model"])
    b = artifact.bind(IDS["model"])
    assert a.fingerprint == b.fingerprint
    assert a.model_id == IDS["model"]
    assert artifact.parts == before
    assert "byPath" in artifact.json("definition.pbir")["datasetReference"]


def test_definition_roundtrip(artifact):
    assert Artifact.from_definition(artifact.definition()).fingerprint == artifact.fingerprint


def test_metadata_is_not_uploaded(artifact):
    definition = artifact.definition()
    definition["parts"].append({"path": ".platform", "payloadType": "InlineBase64", "payload": base64.b64encode(b'{}').decode()})
    loaded = Artifact.from_definition(definition)
    assert loaded.fingerprint == artifact.fingerprint
    assert not any(p["path"] == ".platform" for p in loaded.definition()["parts"])


def test_duplicate_parts_rejected(artifact):
    definition = artifact.definition()
    definition["parts"].append(definition["parts"][0])
    with pytest.raises(ValidationError):
        Artifact.from_definition(definition)


@pytest.mark.parametrize("changes", [{"payload": "not base64!"}, {"payloadType": "ExternalLink"}, {"path": "../bad"}, {"path": "report.json"}])
def test_invalid_remote_parts(artifact, changes):
    definition = artifact.definition()
    definition["parts"][0].update(changes)
    with pytest.raises(ValidationError):
        Artifact.from_definition(definition)


def test_legacy_format_rejected(artifact):
    definition = artifact.definition()
    definition["format"] = "PBIR-Legacy"
    with pytest.raises(ValidationError):
        Artifact.from_definition(definition)


def test_empty_source(tmp_path):
    with pytest.raises(ValidationError):
        Artifact.from_directory(tmp_path)


def test_symlink_source_rejected(tmp_path):
    root = tmp_path / "report"
    try:
        root.symlink_to(ROOT / "examples/Synthetic.Report", target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation is unavailable on this host.")
    with pytest.raises(ValidationError):
        Artifact.from_directory(root)


def test_arbitrary_file_is_never_uploaded(tmp_path):
    root = tmp_path / "report"
    shutil.copytree(ROOT / "examples/Synthetic.Report", root)
    (root / "credentials.json").write_text('{}')
    with pytest.raises(ValidationError):
        Artifact.from_directory(root)


def test_legacy_root_layout_rejected(tmp_path):
    root = tmp_path / "report"
    shutil.copytree(ROOT / "examples/Synthetic.Report", root)
    (root / "report.json").write_text('{}')
    with pytest.raises(ValidationError):
        Artifact.from_directory(root)


def test_server_binding_spelling_normalized(artifact):
    a = artifact.bind(IDS["model"])
    document = a.json("definition.pbir")
    document["datasetReference"]["byConnection"]["connectionString"] = "Data Source=example; SemanticModelId=" + IDS["model"].upper() + ";"
    b = Artifact({**a.parts, "definition.pbir": canonical(document)})
    assert a.fingerprint == b.fingerprint


def test_duplicate_model_binding_refused():
    with pytest.raises(ValidationError):
        model_binding({"datasetReference": {"byConnection": {"connectionString": f"semanticmodelid={IDS['model']};semanticmodelid={IDS['other']}"}}})


def test_visible_change_has_small_diff(artifact):
    difference = changed(artifact).difference(artifact)
    assert difference == {"added": [], "removed": [], "changed": ["definition/pages/price_overview/page.json"]}


@pytest.mark.parametrize("change", ["position", "name", "visual_type"])
def test_visual_checks(artifact, change):
    parts = dict(artifact.parts)
    path = "definition/pages/price_overview/visuals/close_trend/visual.json"
    visual = artifact.json(path)
    if change == "position":
        visual["position"]["width"] = 9000
    elif change == "name":
        visual["name"] = "different_name"
    else:
        visual["visual"]["visualType"] = "unreviewedCustomVisual"
    parts[path] = canonical(visual)
    with pytest.raises(ValidationError):
        Artifact(parts).validate()


def test_duplicate_page_order(artifact):
    path = "definition/pages/pages.json"
    order = artifact.json(path)
    order["pageOrder"][1] = order["pageOrder"][0]
    with pytest.raises(ValidationError):
        Artifact({**artifact.parts, path: canonical(order)}).validate()


def test_contract_matches_example(contract, artifact):
    contract.check_report(artifact)
    database = (ROOT / "examples/Synthetic.SemanticModel/model.bim").read_bytes()
    actual = ModelContract.from_model_definition({"parts": [{"path": "model.bim", "payloadType": "InlineBase64", "payload": base64.b64encode(database).decode()}]})
    contract.check_model(actual)


@pytest.mark.parametrize("kind", ["table", "column", "measure", "type"])
def test_model_contract_detects_drift(contract, kind):
    document = copy.deepcopy(contract.document)
    if kind == "table":
        document["tables"] = {"Unrelated": document["tables"]["Prices"]}
    elif kind == "column":
        document["tables"]["Prices"]["columns"].pop("Close")
    elif kind == "measure":
        document["tables"]["Prices"]["measures"].remove("Daily Close")
    else:
        document["tables"]["Prices"]["columns"]["Close"] = "string"
    with pytest.raises(ValidationError):
        contract.check_model(ModelContract(document))


def test_uncontracted_report_field(contract, artifact):
    path = "definition/pages/price_overview/visuals/close_trend/visual.json"
    visual = artifact.json(path)
    visual["visual"]["query"]["queryState"]["Y"]["projections"][0]["field"]["Measure"]["Property"] = "Missing measure"
    with pytest.raises(ValidationError):
        contract.check_report(Artifact({**artifact.parts, path: canonical(visual)}))


def test_contract_rejects_non_tmsl():
    with pytest.raises(ValidationError):
        ModelContract.from_model_definition({"parts": [{"path": "definition/model.tmdl", "payloadType": "InlineBase64", "payload": ""}]})


def test_target_refuses_production(target):
    document = target.public_dict()
    document["environment"] = "production"
    with pytest.raises(ValidationError):
        Target.from_dict(document)


def test_target_refuses_unknown_keys(target):
    with pytest.raises(ValidationError):
        Target.from_dict({**target.public_dict(), "workspace": IDS["workspace"]})


def test_generator_is_reproducible_and_has_honest_data():
    spec = importlib.util.spec_from_file_location("generate_example", ROOT / "scripts/generate_example.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    first = module.generate_files()
    assert first == module.generate_files()
    for path, data in first.items():
        assert data == (ROOT / "examples" / path).read_bytes()
    manifest = json.loads(first["data/manifest.json"])
    csv_data = first["data/synthetic_ohlcv.csv"]
    assert hashlib.sha256(csv_data).hexdigest() == manifest["sha256"]
    rows = list(csv.DictReader(io.StringIO(csv_data.decode())))
    assert len(rows) == 120
    assert rows[0]["Return"] == ""
    assert [r["Date"] for r in rows] == sorted(r["Date"] for r in rows)
    for row in rows:
        assert float(row["High"]) >= max(float(row["Open"]), float(row["Close"]))
        assert float(row["Low"]) <= min(float(row["Open"]), float(row["Close"]))
    assert max(float(r["Close"]) for r in rows) == manifest["expected"]["highest_close"]
