"""Build a searchable paper index and verify physical-page anchors in the active case."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata


def normalize(text):
    text = unicodedata.normalize("NFC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def input_path(root, raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("missing source path")
    path = Path(raw)
    if raw.startswith("/input/"):
        path = Path(raw[7:])
    dest = (root / path).resolve()
    if not dest.is_relative_to(root) or not dest.is_file():
        raise ValueError("unavailable file under input")
    return dest


def pages(path):
    if path.suffix.lower() in {".txt", ".md"}:
        return [(part, part) for part in path.read_text(encoding="utf-8-sig").split("\f")]
    if path.suffix.lower() != ".pdf":
        raise ValueError("unsupported document format")
    import fitz
    with fitz.open(path) as document:
        if document.needs_pass:
            raise ValueError("encrypted PDF")
        return [(page.get_text(), page.get_text(sort=True)) for page in document]


def locate(records, quote, given):
    """Require a complete span, retaining signs, exponents, unit case and internal digits."""
    text = normalize(quote)
    if not text:
        return [], "empty quotation"
    # Whitespace may differ around CJK glyphs, never join adjacent digit groups.
    text = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", text)
    left = r"(?<![a-zA-Z0-9])" if text[0].isascii() and text[0].isalnum() else ""
    right = r"(?![a-zA-Z0-9])" if text[-1].isascii() and text[-1].isalnum() else ""
    if text[0].isdigit():
        left += r"(?<![.,+\-−])"
    if text[-1].isdigit():
        right += r"(?![.,]\d|%)"
    pattern = re.compile(left + re.escape(text) + right)
    matches = []
    for number, variants in enumerate(records, 1):
        for full in variants:
            body = re.sub(r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])", "", full)
            hit = pattern.search(body)
            if hit:
                matches.append((number, body[max(hit.start()-55, 0):hit.end()+55]))
                break
    if any(n == given for n, _ in matches):
        return matches, "located"
    if not matches:
        return [], "no literal match in the specified source"
    if len(matches) > 1:
        return matches, "ambiguous physical page"
    if len(text) < 12 or len(set(text)) < 5:
        return matches, "too short to move automatically"
    return matches, "relocate"


def save_atomic(path, payload):
    data = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
    try:
        with handle:
            handle.write(data)
        os.replace(handle.name, path)
    finally:
        Path(handle.name).unlink(missing_ok=True)


def verify(doc, root, work):
    issues, locations, changes = [], [], []
    sources, cache = {}, {}
    for source in doc["sources"]:
        key = source.get("source_id")
        if not key or key in sources:
            issues.append(f"missing or duplicate source_id {key}")
        else:
            sources[key] = source
    evidence = {e["evidence_id"]: e for e in doc["evidence"]}
    if len(evidence) != len(doc["evidence"]):
        issues.append("duplicate evidence_id")
    if not evidence and doc.get("status") == "success":
        issues.append("empty evidence")
    for key, item in evidence.items():
        if item.get("kind") == "inferred":
            parents = item.get("depends_on")
            if not isinstance(parents, list) or not parents or not item.get("reasoning"):
                issues.append(f"{key}: explain inference and cite direct reported evidence")
            elif any(evidence.get(p, {}).get("kind") != "reported" for p in parents):
                issues.append(f"{key}: inference needs direct reported parents")
            continue
        sid = item.get("source_id")
        source = sources.get(sid)
        if not source or source.get("type") not in {"paper", "supplement"} or source.get("readable") is False:
            issues.append(f"{key}: no readable primary source for {sid}")
            continue
        anchor = item.get("anchor")
        if not isinstance(anchor, dict) or not isinstance(anchor.get("quote"), str):
            issues.append(f"{key}: provide an exact quotation or review manually")
            continue
        try:
            path = input_path(root, source.get("path"))
            if path not in cache:
                cache[path] = [tuple(normalize(t) for t in variants) for variants in pages(path)]
            given = anchor.get("page")
            if isinstance(given, str) and given.isdecimal():
                given = int(given)
            if type(given) is not int:
                given = None
            matches, reason = locate(cache[path], anchor["quote"], given)
        except (OSError, ValueError, RuntimeError, ImportError) as exc:
            issues.append(f"{key}: {type(exc).__name__} reading {sid} — check the original")
            continue
        locations.append({"evidence_id": key, "source": sid, "given": given,
                          "matches": matches[:6], "decision": reason})
        if reason == "located":
            continue
        if reason != "relocate":
            issues.append(f"{key}: {reason}")
            continue
        number = matches[0][0]
        # An explicit conflicting figure/table on the same page requires author review.
        page = " ".join(cache[path][number-1])
        conflict = False
        for field, label in (("figure", r"(?:Fig(?:ure)?\.?|图)"), ("table", r"(?:Table|表)")):
            if not anchor.get(field):
                continue
            tag = re.search(r"[A-Za-z]?\d+", str(anchor[field]))
            if tag and not re.search(label + r"\s*" + re.escape(tag.group()) + r"(?!\d)", page, re.I):
                conflict = True
        if conflict:
            issues.append(f"{key}: confirm conflicting figure/table before relocating")
            continue
        changes.append((key, anchor, number))
    if not issues:
        for key, anchor, number in changes:
            old = anchor.get("page")
            anchor["page"] = number
            doc["change_record"].append({"step": "source_page",
                                         "reason": f"{key}: physical page {old} → {number}; unique same-source quotation"})
    save_atomic(work / "locations.json", {"locations": locations, "issues": issues,
                                          "applied": [] if issues else [c[0] for c in changes]})
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    root = args.case.resolve().parent
    try:
        case = json.loads(args.case.read_text(encoding="utf-8-sig"))
        if not args.result:
            paths = sorted(p for p in root.rglob("*") if p.suffix.lower() in {".pdf", ".txt", ".md"}
                           and p.name.lower() != "task.md" and p.is_file() and p.resolve().is_relative_to(root))
            index = []
            for path in paths:
                name = path.relative_to(root).as_posix()
                try:
                    for number, (raw, ordered) in enumerate(pages(path), 1):
                        index.append({"file": name, "page": number, "text": raw, "reading_order": ordered})
                except (ImportError, OSError, RuntimeError, ValueError) as exc:
                    index.append({"file": name, "error": type(exc).__name__})
            save_atomic(args.work / "source-index.json", index)
            print(f"Source index: {len(index)} entries. Read the paper and review extraction gaps.")
            return 0 if any(row.get("text", "").strip() for row in index) else 2
        doc = json.loads(args.result.read_text(encoding="utf-8-sig"))
        if doc.get("case_id") != case.get("case_id") or not case.get("case_id"):
            raise ValueError("case ID mismatch")
        issues = verify(doc, root, args.work)
        if issues:
            msg = "Evidence review required: " + " | ".join(issues[:8])
            if doc.get("status") == "success":
                doc["status"] = "partial"
            if msg not in str(doc.get("status_reason") or ""):
                doc["status_reason"] = (str(doc.get("status_reason") or "") + " " + msg).strip()
                doc["uncertainty"]["uncertain"].append(msg)
            print(msg)
        save_atomic(args.result, doc)
        return int(bool(issues))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        print(f"Review input before grounding: {type(exc).__name__}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
