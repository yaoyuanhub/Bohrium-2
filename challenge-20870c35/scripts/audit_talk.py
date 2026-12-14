"""Initialize a case result and audit the final editable talk delivery."""

import argparse
import os
import posixpath
import re
import struct
import sys
import zipfile
import zlib
from decimal import InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as XML

from common import REVIEW_CHECKS, binding, decimal, items, load, normalized, parse, present, sha256, write_json
from editorial import VISUAL_FIELDS, build_matrix, narrative_audit, number_index, select_numbers, title_of, validate_plan

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
OBLIGATIONS = ("presentation.pptx", "presentation.pdf", "source_inventory.json", "evidence_ledger.json",
               "evidence_map.json", "evidence_matrix.json", "talk_plan.json", "editorial_decisions.md",
               "speaker_notes.md", "qa.json", "qa.md", "backup_slides.md", "render_report.json",
               "versions/change_log.jsonl")
EDITORIAL_GROUPS = ("action_titles", "audience_goal_fit", "evidence_coverage", "non_paper_section_order",
                    "inclusion_exclusion", "qa_backup_answerability")


class InputError(Exception):
    pass


def read_json(path):
    try:
        return load(path)
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc


def specifications(contract):
    if isinstance(contract, dict):
        return contract.get("properties", contract)
    if isinstance(contract, list):
        output = {}
        for row in contract:
            if isinstance(row, str):
                output[row] = None
            elif isinstance(row, dict) and present(row.get("name", row.get("field"))):
                output[row.get("name", row.get("field"))] = row
            else:
                raise InputError("output_contract entry is missing a field name")
        return output
    raise InputError("output_contract must be an object or array")


def placeholder(spec):
    if not isinstance(spec, dict):
        return None
    nested = spec.get("properties", spec.get("fields"))
    if isinstance(nested, dict):
        return {key: placeholder(child) for key, child in nested.items()}
    kind = spec.get("type")
    if isinstance(kind, list):
        kind = next((v for v in kind if v != "null"), None)
    return {"string": "", "array": [], "object": {}}.get(kind) if isinstance(kind, str) else None


def add_missing(obj, fields):
    if isinstance(obj, dict) and isinstance(fields, dict):
        for key, value in fields.items():
            if key not in obj:
                obj[key] = value
            else:
                add_missing(obj[key], value)


def case_contract(case):
    if not isinstance(case, dict) or type(case.get("case_id")) not in (str, int) or "output_contract" not in case:
        raise InputError("case.json must have case_id and output_contract")
    specs = specifications(case["output_contract"])
    if not isinstance(specs, dict):
        raise InputError("output_contract properties must be an object")
    return specs


def command_init(args):
    case = read_json(args.case)
    specs = case_contract(case)
    required = {name: placeholder(spec) for name, spec in specs.items()}
    if args.output.exists():
        value = read_json(args.output)
        if not isinstance(value, dict) or value.get("case_id") != case["case_id"]:
            raise InputError("existing result.json has a different case_id or is not an object")
        add_missing(value, required)
        if "status" in required and not value["status"]:
            value["status"] = "partial"
    else:
        value = {"case_id": case["case_id"], **required}
        for key in ("status", "state"):
            if key in value:
                value[key] = "partial"
    value["case_id"] = case["case_id"]
    try:
        write_json(args.output, value)
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot initialize {args.output}: {exc}") from exc
    print(f"wrote {args.output} with {len(required)} contract fields")
    return 0


def validate_contract(result, specs, errors, parent=""):
    if not isinstance(result, dict):
        errors.append(f"output_contract value {parent or 'result'} must be an object")
        return
    allowed = {"string": (str,), "array": (list,), "object": (dict,), "number": (int, float),
               "boolean": (bool,), "integer": (int,), "null": (type(None),)}
    for key, spec in specs.items():
        label = f"{parent}.{key}" if parent else key
        if key not in result:
            errors.append(f"missing output_contract field {label}")
            continue
        if not isinstance(spec, dict):
            continue
        value = result[key]
        children = spec.get("properties", spec.get("fields"))
        if isinstance(children, dict):
            validate_contract(value, children, errors, label)
        elif not spec.get("type") and isinstance(value, dict):
            explicit = {name: child for name, child in spec.items() if name in value}
            validate_contract(value, explicit, errors, label)
        expected = spec.get("type")
        if value is None or not expected:
            continue
        choices = expected if isinstance(expected, list) else [expected]
        if not any(type(value) in allowed.get(kind, ()) for kind in choices):
            errors.append(f"output_contract field {label} expects type {expected!r}, got {type(value).__name__}")


def pptx_notes_and_text(path):
    def part(parent, target):
        if target.startswith("/"):
            return target.lstrip("/")
        return posixpath.normpath(posixpath.join(posixpath.dirname(parent), target))

    def relationships(package, node):
        rel = posixpath.join(posixpath.dirname(node), "_rels", posixpath.basename(node) + ".rels")
        try:
            root = XML.fromstring(package.read(rel))
        except KeyError:
            return {}
        return {entry.attrib["Id"]: entry.attrib for entry in root}

    def texts(root):
        return " ".join(node.text or "" for node in root.findall(".//a:t", NS)).strip()

    output = []
    with zipfile.ZipFile(path) as archive:
        failure = archive.testzip()
        if failure:
            raise InputError(f"PPTX CRC failure in {failure}")
        main = "ppt/presentation.xml"
        presentation = XML.fromstring(archive.read(main))
        rels = relationships(archive, main)
        for slide in presentation.findall("./p:sldIdLst/p:sldId", NS):
            key = slide.get("{" + NS["r"] + "}id")
            edge = rels.get(key, {})
            if not edge.get("Type", "").endswith("/slide") or edge.get("TargetMode") == "External":
                raise InputError(f"slide relationship {key!r} is invalid")
            path = part(main, edge["Target"])
            text = texts(XML.fromstring(archive.read(path)))
            note_bodies = []
            for link in relationships(archive, path).values():
                if not link.get("Type", "").endswith("/notesSlide") or link.get("TargetMode") == "External":
                    continue
                node = XML.fromstring(archive.read(part(path, link["Target"])))
                for shape in node.findall(".//p:sp", NS):
                    ph = shape.find("./p:nvSpPr/p:nvPr/p:ph", NS)
                    if ph is not None and ph.get("type", "body") == "body":
                        note_bodies.append(texts(shape))
                break
            output.append(dict(text=text, notes=" ".join(note_bodies).strip()))
    return {"slides": output, "slide_count": len(output)}


def pdf_page_count(path):
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise InputError("PDF header or end marker missing")
    count = len(re.findall(rb"/Type\s*/Page\b", data))
    if count:
        return count
    raise InputError("PDF page objects absent or compressed beyond the standard-library check")


def png_dimensions(path):
    data = memoryview(path.read_bytes())
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise InputError(f"invalid PNG signature in {path}")
    offset, dimensions = 8, None
    while offset + 12 <= len(data):
        length, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + length + 12
        if end > len(data):
            raise InputError(f"truncated PNG {path}")
        crc = struct.unpack_from(">I", data, end - 4)[0]
        if zlib.crc32(data[offset + 4:end - 4]) != crc:
            raise InputError(f"PNG CRC mismatch in {path} for {tag}")
        if tag == b"IHDR":
            if dimensions is not None or length != 13:
                raise InputError(f"invalid PNG header in {path}")
            dimensions = struct.unpack_from(">II", data, offset + 8)
        if tag == b"IEND" and dimensions and min(dimensions) > 0 and end == len(data):
            return dimensions
        offset = end
    raise InputError(f"PNG has missing or invalid IHDR/IEND in {path}")


def audit_files(output, count, errors, warnings):
    for name in OBLIGATIONS:
        path = output / name
        if not path.is_file() or not path.stat().st_size:
            errors.append(f"missing or empty required artifact {name}")
    slides = []
    try:
        result = pptx_notes_and_text(output / "presentation.pptx")
        slides = result["slides"]
        if len(slides) != count:
            errors.append(f"PPTX has {len(slides)} slides instead of {count}")
    except (OSError, InputError, zipfile.BadZipFile, XML.ParseError, KeyError) as exc:
        errors.append(f"PPTX check failed: {exc}")
    try:
        pages = pdf_page_count(output / "presentation.pdf")
        if pages != count:
            errors.append(f"PDF has {pages} pages instead of {count}")
    except (OSError, InputError) as exc:
        errors.append(f"PDF check failed: {exc}")
    previews = output / "previews"
    expected = [f"slide-{i:03d}.png" for i in range(1, count + 1)]
    if expected != sorted(path.name for path in previews.glob("*.png")):
        errors.append("PNG preview names/count do not match the fixed slide count")
    sizes = set()
    for name in expected:
        try:
            sizes.add(png_dimensions(previews / name))
        except (OSError, InputError) as exc:
            errors.append(str(exc))
    if len(sizes) > 1:
        warnings.append("PNG preview sizes differ")
    return slides


def load_companion(output, name):
    value = read_json(output / name)
    if not isinstance(value, dict):
        raise InputError(f"{name} must contain a JSON object")
    return value


def audit_render(output, count, errors):
    report = load_companion(output, "render_report.json")
    if not report.get("commands"):
        errors.append("render_report has no recorded operations")
    for suffix in ("pptx", "pdf"):
        artifact = output / f"presentation.{suffix}"
        if artifact.is_file() and report.get(f"{suffix}_sha256") != sha256(artifact):
            errors.append(f"render_report.{suffix}_sha256 does not match the final deck or PDF")
    reviews = report.get("slides")
    if not isinstance(reviews, list):
        errors.append("render_report.slides must be an array")
        return
    if [row.get("slide") if isinstance(row, dict) else None for row in reviews] != list(range(1, count + 1)):
        errors.append("render_report must review every final slide in order")
    for number, row in enumerate(reviews, 1):
        if not isinstance(row, dict):
            errors.append(f"review slide {number} is not a record")
            continue
        if row.get("status") != "pass":
            errors.append(f"review slide {number} did not pass")
        if not present(row.get("observations")):
            errors.append(f"review slide {number} has no inspection observations")
        reviewed = row.get("checks")
        if not isinstance(reviewed, dict):
            errors.append(f"review slide {number} has no check mapping")
            continue
        for name in REVIEW_CHECKS:
            if reviewed.get(name) not in {"pass", "not_applicable"}:
                errors.append(f"review slide {number} {name} is missing or has not passed")


def audit_sources(inventory, ledger, errors):
    ids = set()
    raw_sources = inventory.get("sources")
    if not isinstance(raw_sources, list):
        errors.append("source_inventory.sources must be an array")
    for source in items(raw_sources):
        if not isinstance(source, dict) or not present(source.get("source_id")):
            errors.append("source inventory entry lacks source_id")
            continue
        key = source["source_id"]
        if key in ids:
            errors.append(f"duplicate source_id {key}")
        if not present(source.get("path")) or not re.fullmatch("[0-9a-f]{64}", str(source.get("sha256"))):
            errors.append(f"source {key} needs a file path and SHA-256")
        ids.add(key)
    for key, row in ledger.items():
        if row.get("source_id") not in ids:
            errors.append(f"ledger entry {key} references unknown source_id")


def audit_map(plan, ledger, evidence_map, native, count, errors):
    mapped = items(evidence_map.get("slides"))
    if [row.get("slide") if isinstance(row, dict) else None for row in mapped] != list(range(1, count + 1)):
        errors.append("evidence_map does not cover the fixed ordered slides")
    numbers = number_index(ledger, errors)
    for index, (page, row) in enumerate(zip(items(plan.get("slides")), mapped), 1):
        if not isinstance(page, dict) or not isinstance(row, dict):
            errors.append(f"evidence_map slide {index} is invalid")
            continue
        label = f"evidence_map slide {index}"
        for key in ("claim", "story_role", "evidence_strength"):
            if row.get(key) != page.get(key):
                errors.append(f"{label}.{key} differs from talk_plan")
        if row.get("kind", "evidence") != page.get("kind", "evidence"):
            errors.append(f"{label}.kind differs from talk_plan")
        try:
            if decimal(row.get("planned_seconds")) != decimal(page.get("planned_seconds")):
                errors.append(f"{label} time differs from talk_plan")
        except InvalidOperation:
            errors.append(f"{label} time is not finite")
        if row.get("action_title") != title_of(page):
            errors.append(f"{label}.action_title differs from plan")
        plan_visual, map_visual = page.get("visual") or {}, row.get("visual") or {}
        if not isinstance(plan_visual, dict) or not isinstance(map_visual, dict):
            errors.append(f"{label}.visual is invalid")
        elif any(plan_visual.get(key) != map_visual.get(key) for key in VISUAL_FIELDS):
            errors.append(f"{label}.visual differs from talk_plan")
        bindings = items(row.get("evidence"))
        if not isinstance(row.get("evidence"), list):
            errors.append(f"{label}.evidence must be an array")
        mapped_ids = []
        for entry in bindings:
            if not isinstance(entry, dict) or not isinstance(entry.get("evidence_id"), str):
                errors.append(f"{label} contains an invalid ledger binding")
                continue
            identifier = entry["evidence_id"]
            mapped_ids.append(identifier)
            if identifier not in ledger or binding(entry) != binding(ledger[identifier]):
                errors.append(f"{label} source/locator does not exactly match ledger evidence {identifier}")
        if mapped_ids != page.get("evidence_ids"):
            errors.append(f"{label} ordered evidence IDs differ from plan")
        _, chosen = select_numbers(page, numbers)
        selected = [numbers[key] for key in items(chosen) if isinstance(key, str) and key in numbers]
        mapped_numbers = row.get("key_numbers")
        if not isinstance(mapped_numbers, list) or len(mapped_numbers) != len(selected) or any(number not in mapped_numbers for number in selected):
            errors.append(f"{label} key numbers or their fields differ from the ledger")
        if not present(row.get("uncertainty")) or not present(row.get("speaker_notes")):
            errors.append(f"{label} lacks uncertainty or speaker notes")
        if index <= len(native):
            text, notes = native[index - 1]["text"], native[index - 1]["notes"]
            if not notes or normalized(row.get("speaker_notes")) not in normalized(notes) or normalized(notes) == normalized(text):
                errors.append(f"PPTX slide {index} lacks additive evidence-map notes")
            if page.get("kind") != "administrative" and not text:
                errors.append(f"PPTX slide {index} lacks editable text")
            for number in selected:
                if present(number.get("display")) and number["display"] not in text:
                    errors.append(f"PPTX slide {index} omits visible key number {number['number_id']}")
    return mapped


def audit_matrix(plan, ledger, qa, mapped, matrix, errors):
    if matrix.get("slides") != mapped:
        errors.append("evidence_matrix.slides differs from evidence_map")
    try:
        expected = build_matrix(plan, ledger, qa, mapped)["evidence_coverage"]
    except (TypeError, KeyError, AttributeError) as exc:
        errors.append(f"cannot recompute reverse evidence coverage: {exc}")
        return
    recorded = matrix.get("evidence_coverage")
    if not isinstance(recorded, dict) or set(recorded) != set(expected):
        errors.append("evidence_matrix coverage keys differ from ledger")
        return
    for key, row in expected.items():
        current = recorded[key]
        if not isinstance(current, dict) or any(current.get(field) != value for field, value in row.items() if field != "excerpt"):
            errors.append(f"evidence_matrix reverse coverage differs for {key}")


def audit_log(path, errors):
    try:
        entries = [parse(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (ValueError, OSError) as exc:
        errors.append(f"invalid versions/change_log.jsonl: {exc}")
        return
    if not entries:
        errors.append("version log must have at least one record")
    for number, row in enumerate(entries, 1):
        if not isinstance(row, dict) or any(row.get(key) in (None, "", []) for key in ("version", "change", "reason", "files", "status")):
            errors.append(f"version record {number} lacks required fields")


def command_audit(args):
    output = args.output
    case = read_json(args.case)
    contract = case_contract(case)
    result = load_companion(output, "result.json")
    errors, warnings = [], []
    if result.get("case_id") != case.get("case_id"):
        errors.append("result.case_id does not exactly match case.json")
    validate_contract(result, contract, errors)
    native = audit_files(output, args.expected_slides, errors, warnings)
    audit_render(output, args.expected_slides, errors)
    inventory = load_companion(output, "source_inventory.json")
    evidence = load_companion(output, "evidence_ledger.json")
    plan = load_companion(output, "talk_plan.json")
    qa = load_companion(output, "qa.json")
    issue, alerts, ledger = validate_plan(plan, evidence, qa, final=True)
    errors.extend(issue)
    warnings.extend(alerts)
    audit_sources(inventory, ledger, errors)
    if plan.get("case_id") != case.get("case_id"):
        errors.append("talk_plan.case_id does not exactly match case.json")
    limits = plan.get("constraints")
    if isinstance(limits, dict):
        if limits.get("slide_count") != args.expected_slides:
            errors.append("talk_plan slide count differs from fixed slide count")
        try:
            if decimal(limits.get("total_seconds")) != args.expected_seconds:
                errors.append("talk_plan total time differs from fixed seconds")
        except InvalidOperation:
            errors.append("talk_plan total seconds are invalid")
    mapped = audit_map(plan, ledger, load_companion(output, "evidence_map.json"), native, args.expected_slides, errors)
    audit_matrix(plan, ledger, qa, mapped, load_companion(output, "evidence_matrix.json"), errors)
    audit_log(output / "versions/change_log.jsonl", errors)
    if errors and str(result.get("status", "")).lower() in {"complete", "completed", "success", "succeeded"}:
        errors.append("result claims completion despite audit failures")
    checks = {}
    terms = (("action", "title"), ("audience", "rationale"), ("evidence", "number", "locator"),
             ("section",), ("included", "excluded", "inclusion"), ("qa.", "Q&A", "backup"))
    for key, keywords in zip(EDITORIAL_GROUPS, terms):
        checks[key] = "fail" if any(any(word in error for word in keywords) for error in issue) else "pass"
    report = dict(case_id=case["case_id"], status="fail" if errors else "pass", expected_slides=args.expected_slides,
                  expected_seconds=args.expected_seconds, errors=sorted(set(errors)), warnings=sorted(set(warnings)),
                  editorial_checks=checks, narrative_audit=narrative_audit(plan)[0],
                  scope="Technical and structural inspection. Scientific interpretation remains subject to source review.")
    write_json(args.report, report)
    for error in report["errors"]:
        print(f"FAIL: {error}", file=sys.stderr)
    if not errors:
        for warning in report["warnings"]:
            print(f"WARN: {warning}", file=sys.stderr)
    return int(bool(errors))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name, action in (("init-result", command_init), ("audit", command_audit)):
        sub = commands.add_parser(name)
        sub.add_argument("--case", required=True, type=Path)
        sub.add_argument("--output", required=True, type=Path)
        sub.set_defaults(action=action)
        if name == "audit":
            sub.add_argument("--expected-slides", required=True, type=int)
            sub.add_argument("--expected-seconds", required=True, type=int)
            sub.add_argument("--report", required=True, type=Path)
    args = cli.parse_args()
    if min(getattr(args, "expected_slides", 1), getattr(args, "expected_seconds", 1)) < 1:
        cli.error("expected slide count and seconds must be positive")
    try:
        return args.action(args)
    except (OSError, InputError, ValueError) as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
