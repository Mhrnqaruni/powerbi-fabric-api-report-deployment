"""Strict JSON, bounded input, safe paths and private atomic state files."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Iterator
from uuid import UUID

from .errors import ConflictError, ValidationError

MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_PARTS = 2000


def uuid_value(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be a UUID string.")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        raise ValidationError(f"{label} must be a UUID, not a placeholder.") from None
    if parsed.int == 0 or str(parsed) != value.lower():
        raise ValidationError(f"{label} must be a canonical, nonzero UUID.")
    return str(parsed)


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError("Duplicate JSON object key.")
        result[key] = value
    return result


def _constant(value: str) -> Any:
    raise ValidationError("Non-finite JSON numbers are not allowed.")


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValidationError("Non-finite JSON numbers are not allowed.")
    return result


def _check_unicode(value: Any) -> None:
    if isinstance(value, str):
        value.encode("utf-8", errors="strict")
    elif isinstance(value, dict):
        for key, child in value.items():
            _check_unicode(key)
            _check_unicode(child)
    elif isinstance(value, list):
        for child in value:
            _check_unicode(child)


def json_loads(data: bytes | str) -> Any:
    try:
        # json.loads(bytes) auto-detects UTF-16/32; the public artifact contract is UTF-8.
        text = data.decode("utf-8", errors="strict") if isinstance(data, bytes) else data
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant,
                           parse_float=_finite_float)
        _check_unicode(value)
        return value
    except (ValueError, UnicodeError, RecursionError):
        raise ValidationError("Invalid UTF-8 JSON, Unicode string, excessive nesting, or non-finite number.") from None


def canonical(value: Any) -> bytes:
    try:
        return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ValidationError("Value cannot be represented as canonical JSON.") from None


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_digest(value: Any) -> str:
    return digest(canonical(value))


def no_symlink(path: Path) -> None:
    # Check components before resolve() so a symlink is not silently hidden.
    absolute = path.absolute()
    if any(p.is_symlink() for p in (absolute, *absolute.parents)):
        raise ValidationError("Symlink paths are not allowed.")


def read_bytes(path: Path, limit: int = MAX_FILE) -> bytes:
    no_symlink(path)
    try:
        if not path.is_file() or path.stat().st_size > limit:
            raise ValidationError("Input is missing, not a file, or exceeds the size limit.")
        with path.open("rb") as stream:
            result = stream.read(limit + 1)
    except OSError:
        raise ValidationError("Input file cannot be read.") from None
    if len(result) > limit:
        raise ValidationError("Input exceeds the size limit.")
    return result


def read_json(path: Path, limit: int = MAX_FILE) -> Any:
    return json_loads(read_bytes(path, limit))


def object_keys(obj: Any, required: set[str], optional: set[str] | None = None) -> None:
    if not isinstance(obj, dict) or not required <= obj.keys():
        raise ValidationError("JSON object is missing required fields.")
    if obj.keys() - required - (optional or set()):
        raise ValidationError("JSON object contains unknown fields.")


def safe_part_path(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 240:
        raise ValidationError("Invalid report part path.")
    p = PurePosixPath(value)
    if (p.is_absolute() or str(p) != value or "\\" in value or ":" in value
            or "%" in value or any(ord(c) < 32 for c in value)
            or any(x in {".", "..", ""} for x in p.parts)):
        raise ValidationError("Unsafe report part path.")
    return value


def safe_identifier(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,50}", value):
        raise ValidationError("Invalid page or visual identifier.")
    return value


def private_dir(path: Path) -> None:
    no_symlink(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    # chmod is best-effort protection on Windows; use a private user-owned directory.
    if os.name != "nt":
        path.chmod(0o700)


def write_json(path: Path, value: Any, *, replace: bool = False) -> None:
    no_symlink(path)
    private_dir(path.parent)
    payload = canonical(value)
    if not replace:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise ConflictError("Output exists; choose a new state/plan path.") from None
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        return
    fd, temp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


@contextmanager
def target_lock(state_dir: Path, identity: str) -> Iterator[None]:
    private_dir(state_dir)
    lock = state_dir / (digest(identity.encode()) + ".lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ConflictError("Target is locked. Confirm no deployment is running before recovery.") from None
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)
