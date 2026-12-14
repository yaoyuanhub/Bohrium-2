"""Shared readers, artifact transactions and evidence identifiers."""

import hashlib
import json
import os
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

REVIEW_CHECKS = ("claims_sources", "notes", "layout_text", "images_fonts", "export_consistency")
REVIEW_VALUES = frozenset(("pass", "fail", "unknown", "not_applicable"))


def parse(text):
    def make_mapping(items):
        mapping = dict(items)
        if len(mapping) != len(items):
            names = [key for key, _ in items]
            duplicates = sorted({key for key in names if names.count(key) > 1})
            raise ValueError(f"duplicate JSON fields {duplicates!r}")
        return mapping
    return json.loads(text, object_pairs_hook=make_mapping)


def load(path):
    return parse(Path(path).read_text(encoding="utf-8"))


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(text.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def publish(replacements, deletions=()):
    """Install staged files while keeping a rollback copy on the output volume."""
    operations = dict((final, staged) for staged, final in replacements)
    if len(operations) != len(replacements):
        raise ValueError("duplicate publication destination")
    operations.update((path, None) for path in deletions if path not in operations)
    if not operations:
        return
    parent = next(iter(operations)).parent
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".rollback-") as temporary:
        backup, installed = {}, []
        try:
            for index, (final, staged) in enumerate(operations.items()):
                if final.exists():
                    saved = Path(temporary) / str(index)
                    os.replace(final, saved)
                    backup[final] = saved
                if staged is not None:
                    final.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(staged, final)
                    installed.append(final)
        except Exception:
            for path in reversed(installed):
                path.unlink()
            for final, saved in backup.items():
                os.replace(saved, final)
            raise


def decimal(value):
    if type(value) not in (int, float, str):
        raise InvalidOperation
    result = Decimal(str(value))
    if not result.is_finite():
        raise InvalidOperation
    return result


def normalized(value):
    return " ".join(str(value or "").split())


def binding(value):
    return str(value.get("source_id", "")).strip(), normalized(value.get("locator"))


def present(value):
    return isinstance(value, str) and bool(value.strip())


def items(value):
    return value if isinstance(value, list) else []


def strings(value):
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_reviews(rows, count, require_pass=False):
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("review must be an array of slide records")
    if [row.get("slide") for row in rows] != list(range(1, count + 1)):
        raise ValueError("review must list every final slide in order")
    for row in rows:
        number, status, checks = row["slide"], row.get("status"), row.get("checks")
        if status not in {"pass", "fail", "unknown"} or not present(row.get("observations")):
            raise ValueError(f"review slide {number} needs a valid status and actual observations")
        if not isinstance(checks, dict) or set(checks) != set(REVIEW_CHECKS) or not set(checks.values()) <= REVIEW_VALUES:
            raise ValueError(f"review slide {number} needs exactly the required checks")
        if status == "pass" and set(checks.values()) - {"pass", "not_applicable"}:
            raise ValueError(f"review slide {number} claims pass with unresolved checks")
        if require_pass and status != "pass":
            raise ValueError(f"review slide {number} did not pass")
