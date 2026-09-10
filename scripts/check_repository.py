"""Small source/package policy check. Not a comprehensive or history-aware secret scan."""
from __future__ import annotations

import argparse
import ast
import re
import sys
import zipfile
from pathlib import Path

SKIP = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "build", "dist", ".fabric-report", ".package-smoke"}
OBSOLETE = {"NVDA.csv", "PowerBI-CLI.md", "Correct-PowerBI-CLI.md", "old-approach/create_report.py",
            "old-approach/push_to_powerbi.js", "new-approach/config.py", "new-approach/push_data.py",
            "new-approach/deploy_report.py"}
PATTERNS = [re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
            re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
            re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}")]


def files(root: Path):
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in SKIP or part.startswith(".schema-cache") or part.endswith(".egg-info") for part in relative.parts):
            continue
        if path.is_file() and path.name not in {".coverage", "coverage.xml", "coverage.json"}:
            yield path


def check(root: Path) -> list[str]:
    errors = []
    for path in files(root):
        name = path.relative_to(root).as_posix()
        if name in OBSOLETE or path.suffix.lower() in {".pbix", ".pem", ".pfx", ".p12", ".key"}:
            errors.append("Disallowed release file: " + name)
        if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
            errors.append("Symlink or oversized public file: " + name)
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeError:
            errors.append("Unexpected binary public file: " + name)
            continue
        if any(pattern.search(text) for pattern in PATTERNS):
            errors.append("Potential credential pattern; inspect privately: " + name)
        if path.suffix == ".py":
            ast.parse(text, filename=name)
        if path.suffix == ".md":
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if "://" in target or target.startswith("#") or target.startswith("mailto:"):
                    continue
                relative_target = target.split("#", 1)[0]
                if relative_target and not (path.parent / relative_target).exists():
                    errors.append("Broken local documentation link in " + name + ": " + relative_target)
    for path in (root / ".github/workflows").glob("*.yml"):
        text = path.read_text()
        if "pull_request_target" in text:
            errors.append("Unsafe PR trigger in " + path.name)
        for action in re.findall(r"uses:\s*([^\s#]+)", text):
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", action):
                errors.append("Action must be pinned by full commit SHA: " + action)
    return errors


def check_wheel(path: Path) -> list[str]:
    errors = []
    with zipfile.ZipFile(path) as wheel:
        for name in wheel.namelist():
            if not (name.startswith("fabric_report_deployer/") or ".dist-info/" in name):
                errors.append("Unexpected wheel member: " + name)
            if any(x in name for x in (".fabric-report", ".schema-cache", "NVDA", "__pycache__", "tests/")):
                errors.append("Private/test content in wheel: " + name)
    return errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args(argv)
    errors = check_wheel(args.wheel) if args.wheel else check(args.root)
    for message in errors:
        print(message, file=sys.stderr)
    print("Repository/package policy: " + ("FAILED" if errors else "passed") + ". Not a full secret/history audit.")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
