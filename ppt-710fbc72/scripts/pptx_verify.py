"""Check the actual editable deck, source mapping and high-risk numeric claims."""
import argparse
from collections import defaultdict
import re
from pathlib import Path
from xml.etree import ElementTree as XML
from zipfile import ZipFile

from common import DRAWING, dump, load, print_json, shape_box, text_of, text_records
from layout_budget import check_notes

NUMBER = re.compile(r"\d+(?:\.\d+)?\s*%|\d+\.\d+|\d+(?:\.\d+)?\s*(?:x|×|倍|万|亿|GB|MB|ms|s|h|K|k)")


def raw_parse(path):
    with ZipFile(path) as package:
        parts = sorted((part for part in package.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", part)),
                       key=lambda part: int(re.search(r"\d+", part).group()))
        result = []
        tag = f"{{{DRAWING}}}t"
        for number, part in enumerate(parts, 1):
            root = XML.fromstring(package.read(part))
            note = f"ppt/notesSlides/notesSlide{number}.xml"
            notes = ""
            if note in package.namelist():
                notes = " ".join(t.text or "" for t in XML.fromstring(package.read(note)).iter(tag)).strip()
            result.append(dict(texts=[t.text.strip() for t in root.iter(tag) if (t.text or "").strip()],
                               images=sum(node.tag.endswith("}pic") for node in root.iter()),
                               notes=notes, boxes_in=[]))
        return result


def open_pptx(path):
    try:
        from pptx import Presentation
        result = []
        for slide in Presentation(path).slides:
            frames = [shape for shape in slide.shapes if shape.has_text_frame]
            text = [shape.text_frame.text.strip() for shape in frames]
            notes = slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide else ""
            images = sum(shape.shape_type == 13 or getattr(shape, "image", None) is not None for shape in slide.shapes)
            result.append(dict(texts=list(filter(None, text)), images=images, notes=notes,
                               boxes_in=[shape_box(shape, 2) for shape in frames]))
        return result, "python-pptx"
    except Exception:
        return raw_parse(path), "raw-xml"


def condensed(value):
    return re.sub(r"\s+", "", str(value or ""))


def numeric_tokens(text):
    return list(dict.fromkeys(condensed(token) for token in NUMBER.findall(str(text or ""))))


def plan_text(page):
    table = (page.get("table") or {}).get("rows") or page.get("rows") or []
    figures = page.get("figure") or {}
    return " ".join([page.get("title") or "",
                     *(text_of(item) for item in page.get("bullets") or []),
                     *(text_of(item) for col in page.get("columns") or [] for item in col or []),
                     *(str(cell) for row in table for cell in row),
                     figures.get("caption") or ""])


def check_slide_coverage(deck, evidence):
    grouped = defaultdict(list)
    for row in evidence:
        if row.get("slide_no") is not None:
            grouped[row["slide_no"]].append(row)
    result = []
    for page in (deck or {}).get("slides", []):
        source = grouped[page.get("no")]
        tokens = numeric_tokens(plan_text(page))
        text = condensed(" ".join(row.get("quote") or "" for row in source))
        absent = [value for value in tokens if value not in text]
        result.append(dict(slide_no=page.get("no"), role=page.get("role"), evidence_rows=len(source),
                           has_locator=bool(source) and all(bool((row.get("locator") or "").strip()) for row in source),
                           notes_chars=len(page.get("notes") or ""), numeric_tokens=tokens,
                           numeric_unbacked=absent, verdict="fail" if not source else ("warn" if absent else "pass")))
    return result


def verify_slides(actual, planned):
    details = []
    fail = warn = 0
    for page, (slide, plan) in enumerate(zip(actual, planned), 1):
        kind = plan.get("layout", "bullets") if plan else "?"
        text = " ".join(slide["texts"])
        sent = len(slide["texts"]) > 0
        has_title = bool(re.search(r"\S", text)) if kind in ("title", "section", "closing") else sent
        data = dict(has_text=sent, title=has_title)
        for key, missing in (("has_text", not sent), ("title", not has_title and kind not in ("figure", "blank"))):
            if missing:
                data[key + "_verdict"] = "fail"
                fail += 1
        count = sum(map(len, slide["texts"]))
        data["body_density"] = dict(chars=count, over_limit=count > 700)
        if count > 700:
            data["body_density"]["verdict"] = "warn"
            warn += 1
        note = check_notes({"notes": slide["notes"]}, text)
        if not note["ok"]:
            note["verdict"] = "fail"
            fail += 1
        data["notes"] = note
        planned_figure = bool(plan.get("figure"))
        image = dict(planned=planned_figure, embedded_images=slide["images"], ok=not planned_figure or slide["images"] >= 1)
        if not image["ok"]:
            image["verdict"] = "fail"
            fail += 1
        data["figure"] = image
        inside = all(x >= -0.05 and y >= -0.05 and x + w <= 13.4 and y + h <= 7.6
                     for x, y, w, h in slide.get("boxes_in", []))
        data["geometry_in_bounds"] = inside
        fail += not inside
        details.append(dict(no=page, checks=data))
    return details, fail, warn


def report_for(filename, plan, evidence):
    actual, engine = open_pptx(filename)
    planned = plan.get("slides", [])
    identical_count = len(actual) == len(planned)
    checked, fail, warn = verify_slides(actual, planned)
    fail += not identical_count
    coverage = check_slide_coverage(plan, evidence) if evidence else []
    positions = sorted({row.get("slide_no") for row in evidence})
    complete = bool(evidence) and positions and positions[0] == 1 and positions[-1] == len(actual) and len(positions) >= len(actual)
    missing = [row["slide_no"] for row in coverage if row["verdict"] == "fail"]
    unverified = sum(row["verdict"] == "warn" for row in coverage)
    if evidence:
        gate = dict(status="enforced", fail_slides=len(missing), warn_slides=unverified)
        fail += len(missing)
        warn += unverified + (not complete)
    else:
        gate = dict(status="skipped_no_evidence",
                    note="未提供 --evidence：证据覆盖与数字对账未执行，须在 uncertainty 登记")
        warn += 1
    return dict(pptx=filename, engine=engine,
                slide_count=dict(planned=len(planned), actual=len(actual), match=identical_count),
                slides=checked, fail=fail, warn=warn,
                evidence_map=dict(rows=len(evidence), slides_covered=positions, covers_all=complete),
                coverage_gate=gate, slide_coverage=coverage,
                summary=dict(fail=fail, warn=warn, verdict="fail" if fail else "pass",
                             numeric_unbacked={row["slide_no"]: row["numeric_unbacked"] for row in coverage
                                               if row["numeric_unbacked"]}, coverage_fail_slides=missing))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("deck")
    parser.add_argument("--evidence")
    parser.add_argument("--out")
    args = parser.parse_args()
    report = report_for(args.pptx, load(args.deck), text_records(args.evidence))
    output = args.out or str(Path(args.pptx).with_suffix(".verify_report.json"))
    dump(report, output)
    print("verify:", report["summary"], "->", output)
    for row in report["slides"]:
        for name, item in row["checks"].items():
            if item is False or (isinstance(item, dict) and (item.get("verdict") == "fail" or not item.get("ok", True))):
                print("  slide", row["no"], name, end=" ")
                print_json(item)
    return int(bool(report["fail"]))


if __name__ == "__main__":
    raise SystemExit(main())
