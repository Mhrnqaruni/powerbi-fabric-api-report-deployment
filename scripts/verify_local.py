"""Run local release checks. No GitHub Actions, cloud login, or deployment is required."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def commands(*, quality: bool = False, audit: bool = False) -> list[tuple[str, list[str]]]:
    """All commands are fixed argument arrays; network auditing is explicitly opt-in."""
    python = sys.executable
    result = [
        ("repository-policy", [python, "scripts/check_repository.py"]),
        ("generated-example", [python, "scripts/generate_example.py", "--check"]),
        ("offline-tests", [python, "-m", "pytest", "--cov=fabric_report_deployer",
                           "--cov-report=term-missing", "--cov-fail-under=80"]),
        ("package-build", [python, "scripts/build_distribution.py"]),
    ]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    wheel = f"dist/fabric_report_deployer-{version}-py3-none-any.whl"
    result.append(("wheel-policy", [python, "scripts/check_repository.py", "--wheel", wheel]))
    if quality:
        result.extend([
            ("ruff", [python, "-m", "ruff", "check", "src", "tests", "scripts"]),
            ("mypy", [python, "-m", "mypy"]),
        ])
    if audit:
        result.append(("dependency-audit", [python, "-m", "pip_audit", "--local", "--skip-editable"]))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quality", action="store_true", help="Also run installed Ruff and mypy.")
    parser.add_argument("--audit", action="store_true", help="Contact vulnerability services using pip-audit.")
    args = parser.parse_args(argv)
    output = ROOT / ".fabric-report" / "checks"
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    run = Path(tempfile.mkdtemp(prefix="local-", dir=output))
    phases = []
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
    for name, command in commands(quality=args.quality, audit=args.audit):
        print(f"\n=== {name} ===", flush=True)
        if name == "offline-tests":
            command = [*command, "--basetemp", str(run / "pytest-tmp")]
        started = time.monotonic()
        try:
            completed = subprocess.run(command, cwd=ROOT, env=env, shell=False,
                                       capture_output=True, text=True, timeout=180, check=False)
            code = completed.returncode
            log = completed.stdout + completed.stderr
        except subprocess.TimeoutExpired:
            code, log = 124, "Local check exceeded its execution budget. No success is claimed.\n"
        except OSError:
            code, log = 127, "Unable to start the local check.\n"
        (run / f"{name}.txt").write_text(log, encoding="utf-8")
        print(log, end="", flush=True)
        phases.append({"name": name, "exit_code": code,
                       "seconds": round(time.monotonic() - started, 3)})
    versions = {}
    for package in ("pytest", "pytest-cov", "jsonschema", "referencing", "setuptools"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "not installed"
    passed = all(phase["exit_code"] == 0 for phase in phases)
    report = {"passed": passed, "python": platform.python_version(), "platform": sys.platform,
              "installed_tools": versions, "checks": phases,
              "live_deployment_executed": False, "rendering_verified": False,
              "dependency_audit_requested": args.audit}
    (run / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nLocal checks {'passed' if passed else 'FAILED'}. Evidence: {run / 'report.json'}")
    print("Cloud deployment, visual rendering, and all-history secret review are separate checks.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
