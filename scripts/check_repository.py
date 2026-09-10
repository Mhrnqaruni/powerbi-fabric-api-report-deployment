"""Check public source/package hygiene. This is not a full secret or history audit."""
from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Iterator

SKIP = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
        ".ruff_cache", "build", "dist", ".fabric-report", ".package-smoke", "htmlcov"}
OBSOLETE = {"NVDA.csv", "PowerBI-CLI.md", "Correct-PowerBI-CLI.md",
            "old-approach/create_report.py", "old-approach/push_to_powerbi.js",
            "new-approach/config.py", "new-approach/push_data.py", "new-approach/deploy_report.py"}
PRIVATE_DIRS = {".azure", ".aws", ".pbi", ".fabric-report", ".local", ".powerbi-cli"}
PRIVATE_NAMES = {"credentials", "credentials.json", "accesstokens.json", "msal_token_cache.json",
                 "msal_token_cache.bin", "id_rsa", "id_ed25519", "target.json", "backup.json",
                 "journal.json", "online-plan.json", "candidate.json"}
PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{50,}"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),
]
MAX_PUBLIC = 2 * 1024 * 1024


def _skip(name: str) -> bool:
    return name in SKIP or name.startswith(".schema-cache") or name.endswith(".egg-info")


def files(root: Path) -> Iterator[Path]:
    """Prune private working directories without following symlink directories."""
    for directory, dirs, names in os.walk(root, followlinks=False):
        parent = Path(directory)
        for name in sorted(dirs):
            path = parent / name
            if path.is_symlink():
                yield path
        dirs[:] = sorted(name for name in dirs if not _skip(name)
                         and not (parent / name).is_symlink())
        for name in sorted(names):
            if name not in {".coverage", "coverage.xml", "coverage.json"}:
                yield parent / name


def _private(relative: Path) -> bool:
    name = relative.name.lower()
    return (any(part.lower() in PRIVATE_DIRS or part.startswith(".schema-cache")
                for part in relative.parts)
            or name in PRIVATE_NAMES
            or (name == ".env" or name.startswith(".env."))
            and name not in {".env.example", ".env.sample"}
            or name.endswith((".local.json", ".local.toml")))


def check(root: Path, *, tracked: bool = False) -> list[str]:
    root = root.resolve()
    errors: list[str] = []
    if tracked:
        try:
            result = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                                    capture_output=True, check=True, timeout=20)
            paths = [root / name for name in result.stdout.decode("utf-8").split("\0") if name]
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return ["Cannot enumerate tracked files. Run --tracked inside a Git checkout."]
    else:
        paths = list(files(root))
    for path in paths:
        relative = path.relative_to(root)
        name = relative.as_posix()
        if (name in OBSOLETE or _private(relative)
                or path.suffix.lower() in {".pbix", ".pbit", ".pem", ".pfx", ".p12", ".key"}):
            errors.append("Disallowed public/private file: " + name)
        if path.is_symlink():
            errors.append("Symlink in public tree: " + name)
            continue
        try:
            if not path.is_file() or path.stat().st_size > MAX_PUBLIC:
                errors.append("Missing or oversized public file: " + name)
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            errors.append("Unreadable or unexpected binary public file: " + name)
            continue
        if any(pattern.search(text) for pattern in PATTERNS):
            # Report the location only, never the matching secret.
            errors.append("Potential credential pattern; inspect privately: " + name)
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=name)
            except SyntaxError as error:
                errors.append(f"Invalid Python syntax: {name}, line {error.lineno}")
        if path.suffix == ".md":
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if "://" in target or target.startswith(("#", "mailto:")):
                    continue
                local = target.split("#", 1)[0]
                if local and not (path.parent / local).exists():
                    errors.append("Broken local documentation link in " + name + ": " + local)
    return errors


def check_wheel(path: Path) -> list[str]:
    errors = []
    with zipfile.ZipFile(path) as wheel:
        for name in wheel.namelist():
            if not (name.startswith("fabric_report_deployer/") or ".dist-info/" in name):
                errors.append("Unexpected wheel member: " + name)
            if any(x in name for x in (".fabric-report", ".schema-cache", "NVDA", "__pycache__", "tests/")):
                errors.append("Private/test content in wheel: " + name)
            if ".." in Path(name).parts or name.startswith("/"):
                errors.append("Unsafe wheel path: " + name)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--tracked", action="store_true",
                        help="Check every tracked working-tree file, including ignored/private paths.")
    args = parser.parse_args(argv)
    errors = check_wheel(args.wheel) if args.wheel else check(args.root, tracked=args.tracked)
    for message in errors:
        print(message, file=sys.stderr)
    print("Repository/package policy: " + ("FAILED" if errors else "passed")
          + ". Not a full secret/history audit; staged contents require separate review.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
