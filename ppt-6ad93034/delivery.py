"""Initialize a case result and check the evidence and artifacts of one final deck."""

import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def read_json(path):
    def bad_constant(value):
        raise ValueError(f"invalid JSON constant {value}")
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream, parse_constant=bad_constant)


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def digest(path):
    with path.open("rb") as stream:
        check = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            check.update(block)
    return check.hexdigest()


TYPES = {"string": str, "integer": int, "number": (int, float), "object": dict,
         "array": list, "boolean": bool, "null": type(None)}
ALIASES = {"str": "string", "bool": "boolean", "int": "integer", "dict": "object",
           "float": "number", "list": "array"}


def fields(items):
    if isinstance(items, dict):
        return {key: descriptor(value) for key, value in items.items()}
    if not isinstance(items, list):
        raise ValueError("field declarations must be a list or object")
    declared = {}
    for entry in items:
        if isinstance(entry, str):
            key, spec = entry, {}
        elif isinstance(entry, dict):
            key = next((entry[k] for k in ("name", "field", "key", "id") if k in entry), None)
            spec = descriptor({k: v for k, v in entry.items() if k not in ("name", "field", "key", "id")})
        else:
            raise ValueError("unrecognized field-list entry")
        if not isinstance(key, str) or not key or key in declared:
            raise ValueError(f"invalid or duplicate contract field {key!r}")
        declared[key] = spec
    return declared


def descriptor(raw):
    if isinstance(raw, str):
        kind = ALIASES.get(raw.lower(), raw.lower())
        return {"type": kind} if kind in TYPES else {"description": raw}
    if isinstance(raw, list):
        return {"type": "array", "items": descriptor(raw[0])} if len(raw) == 1 else {"type": "array"}
    if not isinstance(raw, dict) or not raw:
        return {}
    if "fields" in raw and isinstance(raw["fields"], (dict, list)) and "properties" not in raw:
        inner = fields(raw["fields"])
        return {"type": "object", "properties": inner, "required": list(inner)}
    if any(k in raw for k in ("type", "properties", "enum", "const", "$ref", "$schema", "allOf",
                              "oneOf", "anyOf", "description", "items", "required", "additionalProperties")):
        result = dict(raw)
        if isinstance(raw.get("type"), str):
            result["type"] = ALIASES.get(raw["type"], raw["type"])
        return result
    inner = fields(raw)
    return {"type": "object", "properties": inner, "required": list(inner)}


def is_schema(raw):
    return isinstance(raw, dict) and (isinstance(raw.get("properties"), dict)
                                      or raw.get("type") == "object" or "$schema" in raw)


def contract(raw):
    if is_schema(raw):
        return raw
    extra = {}
    if isinstance(raw, dict):
        for key in ("fields", "required_fields"):
            if isinstance(raw.get(key), (dict, list)):
                extra = {k: raw[k] for k in ("additionalProperties",) if k in raw}
                raw = raw[key]
                break
    props = fields(raw)
    if not props:
        raise ValueError("empty output_contract")
    return {"type": "object", "properties": props, "required": list(props), **extra}


def skeleton(schema):
    if isinstance(schema, dict) and (schema.get("type") == "object" or "properties" in schema):
        props = schema.get("properties", {})
        return {key: skeleton(props.get(key, {})) for key in schema.get("required", [])}
    return None


def patch_object(base, patch):
    for key, value in patch.items():
        if isinstance(base.get(key), dict) and isinstance(value, dict):
            patch_object(base[key], value)
        else:
            base[key] = value


def status_key_allowed(schema):
    return "status" in schema.get("properties", {}) or schema.get("additionalProperties") is not False


def set_state(result, schema, state):
    if not status_key_allowed(schema):
        return True
    spec = schema.get("properties", {}).get("status", {})
    if not isinstance(spec, dict):
        return False
    tokens = {
        "complete": ("complete", "completed", "success", "succeeded", "ok", "verified", "done", "完成", "成功"),
        "partial": ("partial", "incomplete", "blocked", "pending", "in_progress", "failed", "failure", "部分完成", "失败"),
        "failed": ("failed", "failure", "blocked", "partial", "incomplete", "失败", "部分完成"),
    }[state]
    allowed = spec.get("enum", [spec["const"]] if "const" in spec else None)
    if allowed is None:
        kind = spec.get("type", "string")
        if kind != "string" and not (isinstance(kind, list) and "string" in kind):
            return False
        result["status"] = tokens[0]
        return True
    for token in tokens:
        for item in allowed:
            if isinstance(item, str) and item.casefold() == token:
                result["status"] = item
                return True
    # No vocabulary can express the observed state. Drop an earlier success
    # assertion; the separate audit records the incompatibility.
    result["status"] = None
    return False


def missing_fields(shape, value, path, errors):
    if not isinstance(shape, dict) or not isinstance(value, dict):
        return
    for key, subschema in shape.get("properties", {}).items():
        here = f"{path}.{key}"
        if key not in value:
            errors.append(f"missing contract field {here}")
        elif value[key] is None:
            schema_type = subschema.get("type") if isinstance(subschema, dict) else None
            nullable = schema_type == "null" or (isinstance(schema_type, list) and "null" in schema_type)
            if not nullable:
                errors.append(f"unfilled contract field {here}")
        elif isinstance(value[key], str) and not value[key].strip():
            errors.append(f"empty contract field {here}")
        elif isinstance(value[key], dict):
            missing_fields(subschema, value[key], here, errors)
        elif isinstance(value[key], list) and isinstance(subschema, dict):
            for i, elem in enumerate(value[key]):
                missing_fields(subschema.get("items", {}), elem, f"{here}[{i}]", errors)


def fallback_schema(spec, value, name, errors):
    if not isinstance(spec, dict):
        if spec is False:
            errors.append(f"{name} forbidden by schema")
        return
    allowed = {"description", "title", "type", "properties", "required", "additionalProperties", "items",
               "enum", "const", "$comment", "$schema", "examples", "default"}
    unknown = set(spec) - allowed
    if unknown:
        errors.append(f"{name}: jsonschema needed for {sorted(unknown)}")
    kinds = spec.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(k in TYPES and isinstance(value, TYPES[k])
                         and not (k in ("integer", "number") and isinstance(value, bool)) for k in kinds):
        errors.append(f"{name}: expected {kinds}")
        return
    def equal(candidate):
        if isinstance(candidate, bool) != isinstance(value, bool):
            return False
        return candidate == value
    if ("enum" in spec and not any(map(equal, spec["enum"]))) or ("const" in spec and not equal(spec["const"])):
        errors.append(f"{name}: value outside allowed choices")
    if isinstance(value, dict):
        props = spec.get("properties", {})
        for key in spec.get("required", []):
            if key not in value:
                errors.append(f"{name}: required field missing {key}")
        for key, item in value.items():
            fallback_schema(props.get(key, spec.get("additionalProperties", {})), item, f"{name}.{key}", errors)
    if isinstance(value, list) and "items" in spec:
        for i, item in enumerate(value):
            fallback_schema(spec["items"], item, f"{name}[{i}]", errors)


def remote_ref(node):
    if isinstance(node, list):
        return any(map(remote_ref, node))
    if isinstance(node, dict):
        return any((key in ("$ref", "$dynamicRef", "$recursiveRef") and isinstance(val, str)
                    and not val.startswith("#")) or remote_ref(val) for key, val in node.items())
    return False


def validate(schema, result, errors, field_map=False):
    if field_map:
        missing_fields(schema, result, "$", errors)
    if remote_ref(schema):
        errors.append("contract contains a nonlocal schema reference; manual validation required")
        return
    try:
        import jsonschema
    except ImportError:
        fallback_schema(schema, result, "$", errors)
        return
    validator = jsonschema.validators.validator_for(schema)
    validator.check_schema(schema)
    for error in validator(schema).iter_errors(result):
        errors.append(f"contract {error.json_path}: {error.message}")


def expected_pages(case, count, errors):
    # These names express page constraints directly. Additional case-specific
    # instructions remain in the actual task and require Agent judgment.
    for location in (case, case.get("spec", {}), case.get("constraints", {})):
        if not isinstance(location, dict):
            continue
        for name, op in (("required_slides", "eq"), ("slide_count", "eq"), ("max_slides", "max"),
                         ("min_slides", "min")):
            bound = location.get(name)
            if type(bound) is int and ((op == "eq" and count != bound) or (op == "min" and count < bound)
                                       or (op == "max" and count > bound)):
                errors.append(f"actual slide count {count} violates {name}={bound}")


def actual_deck(deck, case, errors):
    from pptx import Presentation
    presentation = Presentation(deck)
    count = len(presentation.slides)
    if not count:
        errors.append("editable deck has no slides")
    expected_pages(case, count, errors)
    for number, slide in enumerate(presentation.slides, 1):
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        lines = [] if frame is None else [line.strip() for line in frame.text.splitlines()]
        spoken = [line for line in lines if line and not line.isdigit()
                  and not re.match(r"^(sources?|evidence|来源|证据)\s*[:：]", line, flags=re.I)]
        if not spoken:
            errors.append(f"page {number} has no speaker notes")
    return count


def report_file(report, value, out):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing artifact path in render report")
    name = Path(value)
    if name.is_absolute():
        dest = name.resolve()
    else:
        options = [p.resolve() for p in (report.parent / name, out / name)]
        dest = next((p for p in options if p.is_file()), options[0])
    if not dest.is_relative_to(out):
        raise ValueError(f"rendered output outside delivery directory: {dest.name}")
    return dest


def pdf_count(path):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            try:
                from pypdf import PdfReader
            except ImportError:
                from PyPDF2 import PdfReader
            return len(PdfReader(path).pages)
    with fitz.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError("unreadable PDF preview")
        return len(doc)


def preview_record(file, out, doc, deck_sha, count, errors):
    from PIL import Image
    if doc.get("presentation_sha256") != deck_sha or doc.get("status") != "rendered_pending_visual_review":
        errors.append("render report does not confirm successful export of this final PPTX")
    if doc.get("error"):
        errors.append("renderer: " + str(doc["error"]))
    hashes = doc.get("artifact_sha256") or {}
    pngs = doc.get("pngs")
    if not isinstance(pngs, list) or len(pngs) != count:
        errors.append("PNG count differs from deck")
    saved = {}
    for i, entry in enumerate([doc.get("pdf")] + (pngs if isinstance(pngs, list) else [])):
        try:
            path = report_file(file, entry, out)
            actual = digest(path)
            if hashes.get(path.name) != actual:
                errors.append(f"rendered file digest mismatch: {path.name}")
            if not i:
                if pdf_count(path) != count:
                    errors.append("PDF page count differs from deck")
            else:
                index = re.search(r"(\d+)\.png$", path.name, flags=re.I)
                if not index or int(index[1]) != i:
                    errors.append(f"PNG entry {i} has wrong page number ({path.name})")
                with Image.open(path) as bitmap:
                    if bitmap.format != "PNG":
                        raise ValueError(f"not a PNG: {path.name}")
                    bitmap.load()
            saved[i] = {"path": str(path.relative_to(out)), "sha256": actual}
        except Exception as exc:
            errors.append(f"preview {i or 'PDF'}: {exc}")
    return saved


def check_review(path, sha, count, previews, errors):
    review = read_json(path)
    if review.get("deck_sha256") != sha:
        errors.append("visual review refers to a different deck")
    entries = review.get("pages", [])
    if not isinstance(entries, list) or [r.get("page") for r in entries] != list(range(1, count + 1)):
        errors.append("visual review must cover each slide in presentation order")
        return
    for i, entry in enumerate(entries, 1):
        if (entry.get("checked") is not True or entry.get("issues") != []
                or not isinstance(entry.get("observation"), str) or not entry["observation"].strip()
                or not previews.get(i) or entry.get("png_sha256") != previews[i]["sha256"]):
            errors.append(f"page {i}: missing, stale, or unresolved visual review")


def check_evidence(doc, count, errors):
    def checksum(value):
        return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) is not None

    def located(citation):
        if not isinstance(citation, dict):
            return False
        loc = [citation[k] for k in ("page", "row", "line") if k in citation]
        pointer = citation.get("pointer")
        valid = (not loc and isinstance(pointer, str) and (pointer == "" or pointer.startswith("/"))
                 and not re.search(r"~(?![01])", pointer)) if "pointer" in citation else (
                     len(loc) == 1 and type(loc[0]) is int and loc[0] > 0)
        return (isinstance(citation.get("source"), str) and bool(citation["source"].strip())
                and checksum(citation.get("sha256")) and valid
                and isinstance(citation.get("quote"), str) and bool(citation["quote"].strip()))

    if doc.get("status") != "verified" or doc.get("issues") != [] or not checksum(doc.get("plan_sha256")):
        errors.append("evidence report lacks a verified plan digest or has unresolved issues")
    pages = doc.get("pages")
    if not isinstance(pages, list) or len(pages) != count:
        errors.append("page evidence does not cover each slide")
        return
    for index, row in enumerate(pages, 1):
        if (not isinstance(row, dict) or type(row.get("page")) is not int or row["page"] != index
                or row.get("status") != "verified" or row.get("issues") != []):
            errors.append(f"page {index}: missing explicit, verified page evidence")
            continue
        citations = row.get("citations")
        if (not isinstance(citations, dict) or not citations
                or any(not cid.strip() or not located(cite) for cid, cite in citations.items())):
            errors.append(f"page {index}: missing a source digest, quotation or location")
            continue
        expected, verified = row.get("expected_numeric_objects"), row.get("verified_numeric_objects")
        bound = row.get("bindings")
        if (type(expected) is not int or type(verified) is not int or expected < 0 or expected != verified
                or not isinstance(bound, list) or len(bound) != expected
                or any(not isinstance(b, dict) or b.get("citation") not in citations for b in bound)):
            errors.append(f"page {index}: incomplete numeric object binding coverage")


def planned_timing(plan_file, case, count, facts, errors):
    limits = []
    for where in (case, case.get("spec"), case.get("constraints")):
        if not isinstance(where, dict):
            continue
        for unit, factor in (("seconds", 1), ("minutes", 60)):
            for prefix, op in (("duration", "max"), ("max_duration", "max"), ("min_duration", "min"),
                               ("required_duration", "eq"), ("exact_duration", "eq")):
                key = prefix + "_" + unit
                value = where.get(key)
                if type(value) in (int, float):
                    limits.append((key, op, Decimal(str(value)) * factor))
    if plan_file is None:
        if limits:
            errors.append("numeric speaking-time constraint is present; supply --plan to verify its page budgets")
        return
    raw = Path(plan_file).read_bytes()
    facts["plan_sha256"] = hashlib.sha256(raw).hexdigest()
    if not limits:
        return
    pages = json.loads(raw)["slides"]
    if (not isinstance(pages, list) or len(pages) != count
            or any(not isinstance(p, dict) or type(p.get("seconds")) not in (int, float)
                   or not Decimal(str(p["seconds"])).is_finite() or p["seconds"] <= 0 for p in pages)):
        errors.append("speaking plan must give positive finite seconds for every actual slide")
        return
    total = sum(Decimal(str(page["seconds"])) for page in pages)
    facts["planned_seconds"] = float(total)
    facts["timing_basis"] = "sum of planned page seconds; not a measured speaking time"
    for key, op, value in limits:
        if ((op == "max" and total > value) or (op == "min" and total < value)
                or (op == "eq" and total != value)):
            errors.append(f"planned {total} seconds violates {key} ({value} seconds)")


def check_reports(args, case, out, errors):
    deck = Path(args.deck).resolve()
    if not deck.is_relative_to(out):
        errors.append("final PPTX is outside the output directory")
    sha = digest(deck)
    count = actual_deck(deck, case, errors)
    facts = {"deck": str(deck), "deck_sha256": sha, "slide_count": count}
    try:
        planned_timing(args.plan, case, count, facts, errors)
    except Exception as exc:
        errors.append(f"speaking plan: {exc}")
    for name in ("evidence", "audit", "render"):
        file = Path(getattr(args, name + "_report")).resolve()
        try:
            doc = read_json(file)
            if name == "render":
                facts["previews"] = preview_record(file, out, doc, sha, count, errors)
                continue
            if doc.get("deck_sha256") != sha:
                errors.append(f"{name} report does not match the final PPTX digest")
            if name == "audit":
                if doc.get("ok") is not True or doc.get("hard_defects") != [] or doc.get("slides") != count:
                    errors.append(f"structural audit incomplete or failed: {doc.get('hard_defects')}")
            else:
                check_evidence(doc, count, errors)
                if args.plan and doc.get("plan_sha256") != facts.get("plan_sha256"):
                    errors.append("evidence report came from a different plan")
        except Exception as exc:
            errors.append(f"{name} report: {exc}")
    if args.review:
        try:
            check_review(args.review, sha, count, facts.get("previews", {}), errors)
        except Exception as exc:
            errors.append(f"visual review: {exc}")
    else:
        errors.append("no per-page visual review supplied")
    return facts


def output_references(result, out, facts, errors):
    """Match only explicitly named artifact roles. Other case-specific fields belong to the contract."""
    records = facts.get("previews", {})
    expected = {".pptx": [Path(facts["deck"]).resolve()],
                ".pdf": [(out / records[0]["path"]).resolve()] if 0 in records else [],
                ".png": [(out / records[i]["path"]).resolve() for i in sorted(records) if i > 0]}
    aliases = {
        ".pptx": {"editable_pptx", "editable_presentation", "editable_deck_path", "editable_presentation_path",
                  "final_pptx", "pptx_path", "output_pptx"},
        ".pdf": {"preview_pdf", "preview_pdf_path", "rendered_pdf", "pdf_preview"},
        ".png": {"preview_pngs", "preview_png_paths", "rendered_pngs", "png_previews"},
    }
    inputs = {"source", "sources", "input", "inputs", "template", "templates", "baseline", "original",
              "evidence", "parent", "starting_deck", "versions", "history", "change_history", "change_record"}
    preview_groups = {"previews", "preview", "rendered_outputs", "render", "exports", "rendered"}

    def check_value(value, suffix, names):
        items = value if suffix == ".png" else [value]
        resolved = []
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    item = item.get("path")
                if (not isinstance(item, str) or len(item) > 4096 or not item.strip()
                        or any(c in item for c in ("\n", "\x00")) or Path(item).suffix.lower() != suffix):
                    break
                resolved.append((out / item).resolve())
            else:
                if resolved and resolved == expected[suffix]:
                    return
        errors.append(f"{'.'.join(names)} references an unverified final artifact or incorrect page sequence")

    def walk(node, path):
        if isinstance(node, list):
            for child in node:
                walk(child, path)
        if not isinstance(node, dict):
            return
        for key, item in node.items():
            name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key).casefold()
            if name in inputs or name.startswith(("source_", "input_", "template_", "baseline_", "original_", "parent_")):
                continue
            names = path + [name]
            suffix = next((s for s, keys in aliases.items() if name in keys), None)
            if not suffix and path and path[-1] in preview_groups:
                suffix = {"pdf": ".pdf", "pngs": ".png"}.get(name)
            if not suffix and path and path[-1] == "deck" and name in {"editable", "pptx"}:
                suffix = ".pptx"
            if suffix:
                check_value(item, suffix, names)
            else:
                walk(item, names)
    walk(result, [])


def run(args):
    out = Path(args.out).resolve()
    case = read_json(args.case)
    case_id = case["case_id"]
    if case_id in (None, ""):
        raise ValueError("case_id is empty")
    result_path = out / "result.json"
    previous = {}
    if result_path.exists():
        previous = read_json(result_path)
        if previous.get("case_id") != case_id:
            raise ValueError("refused to overwrite a result for another case")
    try:
        schema = contract(case["output_contract"])
    except (ValueError, TypeError, KeyError) as exc:
        blockers = ["invalid output_contract: " + str(exc)]
        previous.update(case_id=case_id, status="partial")
        atomic_json(result_path, previous)
        atomic_json(out / "delivery-audit.json", dict(case_id=case_id, status="partial", blockers=blockers))
        print(json.dumps({"status": "partial", "blockers": blockers}))
        return 2
    result = skeleton(schema) or {}
    result["case_id"] = case_id
    patch_object(result, previous)
    if args.mode == "init":
        if not result_path.exists() or args.refresh:
            blockers = ["case initialized; artifact checks pending" if not args.refresh else
                        "current artifacts are being rechecked; earlier success is not current"]
            if not set_state(result, schema, "partial"):
                blockers.append("status vocabulary cannot express the current partial state")
            if isinstance(result.get("delivery_check"), dict) and "delivery_check" not in schema.get("properties", {}):
                result["delivery_check"] = {"status": "partial", "report": "delivery-audit.json", "blockers": blockers}
            atomic_json(result_path, result)
            atomic_json(out / "delivery-audit.json", dict(case_id=case_id, status="partial", blockers=blockers))
        elif result != previous:
            atomic_json(result_path, result)
        print(json.dumps({"initialized": True, "result": str(result_path)}))
        return 0

    errors, facts, draft = [], {}, {}
    if args.draft:
        try:
            draft = read_json(args.draft)
            if not isinstance(draft, dict) or draft.get("case_id", case_id) != case_id:
                errors.append("draft case_id or root type is invalid")
            else:
                patch_object(result, draft)
        except Exception as exc:
            errors.append(f"draft: {exc}")
    result["case_id"] = case_id
    try:
        facts = check_reports(args, case, out, errors)
        from record import record
        record(args, case, out, facts, result, draft, errors, atomic_json)
        output_references(result, out, facts, errors)
    except Exception as exc:
        errors.append(f"deck verification: {exc}")
    state = "partial" if errors else "complete"
    if not facts:
        state = "failed"
    if not set_state(result, schema, state):
        errors.append(f"status vocabulary/shape cannot represent {state}; consult the case contract")
    try:
        validate(schema, result, errors, field_map=not is_schema(case["output_contract"]))
    except Exception as exc:
        errors.append(f"contract validation: {exc}")
    if errors:
        state = "partial" if facts else "failed"
        set_state(result, schema, state)
    # Keep diagnostic evidence in a named sidecar even with a closed schema.
    # For an open result also make its reason for an incomplete delivery visible.
    raw = case["output_contract"]
    plain_map = not isinstance(raw, dict) or not any(k in raw for k in ("$schema", "properties", "type", "additionalProperties"))
    if plain_map and not isinstance(raw,list) and "delivery_check" not in schema.get("properties", {}):
        result["delivery_check"] = {"status": state, "report": "delivery-audit.json", "blockers": errors}
    audit = {"case_id": case_id, "status": state, "blockers": errors, "verified_artifacts": facts}
    atomic_json(result_path, result)
    audit["result_sha256"] = digest(result_path)
    atomic_json(out / "delivery-audit.json", audit)
    print(json.dumps({"status": state, "blockers": errors}, ensure_ascii=True))
    return 0 if state == "complete" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("init", "audit"):
        sub = modes.add_parser(name)
        sub.add_argument("case")
        sub.add_argument("out")
        if name == "init":
            sub.add_argument("--refresh", action="store_true", help="invalidate any previous success before rechecking")
        else:
            for key in ("deck", "render-report", "audit-report", "evidence-report"):
                sub.add_argument("--" + key, required=True)
            sub.add_argument("--draft")
            sub.add_argument("--review")
            sub.add_argument("--plan", help="actual page plan for verifying its hash and explicit timing constraints")
    args = parser.parse_args()
    try:
        return run(args)
    except Exception as exc:
        print(json.dumps({"status": "failed", "blockers": [str(exc)]}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
