from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", [".env", ".env.production", "credentials.json", "target.json",
                                  "backup.json", ".azure/cache.json", "id_ed25519"])
def test_policy_rejects_private_files(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not a real credential")
    assert script("check_repository").check(tmp_path)


def test_policy_reports_secret_location_not_value(tmp_path):
    fake = "github_pat_" + "x" * 60
    (tmp_path / "notes.txt").write_text(fake)
    result = script("check_repository").check(tmp_path)
    assert any("notes.txt" in error for error in result)
    assert all(fake not in error for error in result)


def test_policy_ignores_private_untracked_working_state(tmp_path):
    path = tmp_path / ".fabric-report" / "journal.json"
    path.parent.mkdir()
    path.write_text("private local state")
    assert script("check_repository").check(tmp_path) == []


def test_policy_tracked_scan_does_not_hide_ignored_secrets(tmp_path, monkeypatch):
    from types import SimpleNamespace
    module = script("check_repository")
    path = tmp_path / ".fabric-report" / "journal.json"
    path.parent.mkdir()
    path.write_text("{}")
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=b".fabric-report/journal.json\0"))
    assert module.check(tmp_path, tracked=True)


def test_policy_syntax_failure_does_not_print_source(tmp_path):
    (tmp_path / "invalid.py").write_text("def confidential(")
    errors = script("check_repository").check(tmp_path)
    assert any("Invalid Python syntax" in error for error in errors)
    assert all("confidential" not in error for error in errors)


def test_local_checks_do_not_use_github_or_cloud_commands():
    commands = script("verify_local").commands()
    assert {name for name, _ in commands} >= {"offline-tests", "package-build", "repository-policy"}
    assert all("deploy" not in command and "az" not in command for _, command in commands)
    assert not any("pip_audit" in command for _, command in commands)


def test_audit_is_an_explicit_opt_in():
    commands = script("verify_local").commands(audit=True)
    assert any("pip_audit" in command for _, command in commands)
