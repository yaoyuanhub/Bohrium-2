"""Reconcile actual slide notes, export an isolated PDF and read it back before publication."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata
from zipfile import BadZipFile


def tight(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or "")).replace("\u00ad", "")


def file_in(folder, name):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder) or path == folder:
        raise ValueError("file outside case or output directory")
    return path


def surface(slide):
    texts, tables, images, charts = [], [], [], []
    for obj in slide.shapes:
        if obj.has_text_frame:
            texts.append(obj.text)
        if obj.has_table:
            tables.append([[cell.text for cell in row.cells] for row in obj.table.rows])
        if obj.shape_type == 13:
            images.append(hashlib.sha256(obj.image.blob).hexdigest())
        if obj.has_chart:
            charts.append(hashlib.sha256(obj.chart.part.blob).hexdigest())
    return [slide.slide_id, slide.slide_layout.name, texts, tables, images, charts]


def check_starter(deck, case, root, protection, presenter):
    path = next((case[k] for k in ("starter_path", "starter_deck", "starter_deck_path", "starting_deck")
                 if isinstance(case.get(k), str) and case[k]), None)
    if not path and (root / "starter_deck.pptx").exists():
        path = "starter_deck.pptx"
    if not path:
        if protection:
            raise ValueError("fixed pages require an accessible original deck")
        return
    path = file_in(root, path.removeprefix("/input/"))
    original = presenter(path)
    for page in protection:
        if type(page) is not int or page < 1 or page > min(len(original.slides), len(deck.slides)):
            raise ValueError(f"invalid protected slide number {page}")
        before, after = original.slides[page-1], deck.slides[page-1]
        if before.element.xml != after.element.xml or surface(before) != surface(after):
            raise ValueError(f"slide {page}: protected starter content changed")


        for item in (before, after):
            if item.has_notes_slide and item.notes_slide.notes_text_frame is None:
                raise ValueError("cannot verify protected notes")
        old = before.notes_slide.notes_text_frame.text if before.has_notes_slide else ""
        new = after.notes_slide.notes_text_frame.text if after.has_notes_slide else ""
        if new != old:
            raise ValueError(f"slide {page}: protected notes changed")


def recover_geometry(deck, protected):
    restored = []
    for number, slide in enumerate(deck.slides, 1):
        title = slide.shapes.title
        if title is None or (title.height and title.width):
            continue
        if number in protected or not title.is_placeholder:
            raise ValueError(f"slide {number}: cannot change protected or non-placeholder geometry")
        idx = title.placeholder_format.idx
        layout = next((p for p in slide.slide_layout.placeholders if p.placeholder_format.idx == idx), None)
        if layout is None or not layout.height or not layout.width:
            raise ValueError(f"slide {number}: no usable inherited title bounds")
        y, height = layout.top, layout.height
        x, width = (title.left, title.width) if title.width else (layout.left, layout.width)
        if min(x,y) < 0 or x+width > deck.slide_width or y+height > deck.slide_height:
            raise ValueError(f"slide {number}: title outside the writable area")
        for item in slide.shapes:
            if item.shape_id == title.shape_id or not item.width or not item.height:
                continue
            overlap = x < item.left+item.width and x+width > item.left and y < item.top+item.height and y+height > item.top
            if overlap and (item.has_table or item.has_chart or item.shape_type == 13 or
                            (item.has_text_frame and item.text.strip())):
                raise ValueError(f"slide {number}: recovered title would collide with {item.name}")
        title.left, title.top, title.width, title.height = x, y, width, height
        restored.append(number)
    return restored


def prepare(deck, planned, markdown, protected):
    if len(deck.slides) != len(planned) or not planned:
        raise ValueError("slide count or empty plan")
    headings = list(re.finditer(r"^###\s+(S\d+)\b.*$", markdown, re.M))
    if [h.group(1) for h in headings] != [p["slide_id"] for p in planned]:
        raise ValueError("Markdown headings and plan are out of order")
    changed = []
    for i, (slide, spec) in enumerate(zip(deck.slides, planned)):
        sid = spec["slide_id"]
        title = tight(spec.get("title"))
        obj = slide.shapes.title
        options = [obj.text] if obj is not None and obj.text.strip() else [
            shape.text for shape in slide.shapes if shape.has_text_frame]
        if not title or title not in map(tight, options):
            raise ValueError(f"{sid}: actual editable title differs from plan")
        notes = spec.get("speaker_notes", "")
        start = headings[i].start()
        end = headings[i+1].start() if i+1 < len(headings) else len(markdown)
        section = re.sub(r"(?m)^\s*>\s?", "", markdown[start:end])
        if not notes.strip() or tight(notes) not in tight(section):
            raise ValueError(f"{sid}: confirm Markdown and JSON speaking cues")
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if frame is not None and tight(frame.text) == tight(notes):
            continue
        if i+1 in protected:
            raise ValueError(f"{sid}: protected notes need manual review")
        frame = slide.notes_slide.notes_text_frame
        if frame is None:
            raise ValueError(f"{sid}: no writable notes placeholder")
        frame.text = notes
        changed.append(sid)
    return changed


def render(source, folder):
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        raise RuntimeError("LibreOffice unavailable; no current PDF")
    # Windows Office profile directories can exceed MAX_PATH under a case root.
    with tempfile.TemporaryDirectory(dir=None if os.name == "nt" else folder,
                                     ignore_cleanup_errors=True) as config:
        profile = Path(config).resolve().as_uri()
        command = [binary, "-env:UserInstallation=" + profile, "--headless", "--convert-to",
                   "pdf:impress_pdf_Export", "--outdir", str(folder), str(source)]
        proc = subprocess.run(command, capture_output=True, timeout=90, check=False)
    pdf = folder / (source.stem + ".pdf")
    if proc.returncode or not pdf.is_file() or not pdf.stat().st_size:
        raise RuntimeError(f"export failed with code {proc.returncode}")
    return pdf


def inspect_preview(pdf, deck, slides, folder):
    import fitz
    stats = []
    with closing(fitz.open(pdf)) as document:
        if len(document) != len(slides):
            raise ValueError("exported page count differs from plan")
        for i, page in enumerate(document):
            text = tight(page.get_text())
            if tight(slides[i]["title"]) not in text:
                raise ValueError(f"page {i+1}: title not found in exported PDF")
            for shape in deck.slides[i].shapes:
                if shape.has_table:
                    cells = [c.text for r in shape.table.rows for c in r.cells]
                    if any(tight(c) and tight(c) not in text for c in cells):
                        raise ValueError(f"page {i+1}: inspect missing table text in PDF")
                if shape.has_text_frame and shape.text.strip():
                    for p in shape.text_frame.paragraphs:
                        line = tight(p.text)
                        if len(line) > 3 and line not in text:
                            raise ValueError(f"page {i+1}: check text wrapping or clipping in {shape.name}")
            pix = page.get_pixmap(dpi=150, alpha=False)
            pix.save(str(folder / f"page-{i+1:03d}.png"))
            stats.append({"page": i+1, "fonts": sorted({f[3].split("+")[-1] for f in page.get_fonts()}),
                          "dimensions": [pix.width, pix.height]})
    return stats


def replace_set(pairs):
    """Stage next to destinations, roll back earlier replacements on a later write error."""
    staged, restored = [], []
    try:
        for source, dest in pairs:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                tmp = Path(f.name)
            backup = tmp.with_suffix(".previous")
            staged.append((tmp, dest, backup))
            shutil.copyfile(source, tmp)
            if dest.exists():
                shutil.copyfile(dest, backup)
        for tmp, dest, backup in staged:
            os.replace(tmp, dest)
            restored.append((dest, backup))
    except OSError:
        for dest, backup in reversed(restored):
            if backup.is_file():
                os.replace(backup, dest)
            else:
                dest.unlink(missing_ok=True)
        raise
    finally:
        for tmp, _, backup in staged:
            tmp.unlink(missing_ok=True)
            backup.unlink(missing_ok=True)


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def publish(doc, case, root, output, work, protected, stage, result):
    from pptx import Presentation
    body = doc["result"]
    planned = body["slides"]
    maximum = case.get("max_slides")
    if isinstance(maximum, int) and len(planned) > maximum:
        raise ValueError("slide limit exceeded")
    if type(case.get("exact_slides")) is int and len(planned) != case["exact_slides"]:
        raise ValueError("required slide count differs")
    original = file_in(output, body["deck_file"])
    target = file_in(output, body.get("render_file") or "deck.pdf")
    if original.suffix.lower() != ".pptx" or target.suffix.lower() != ".pdf":
        raise ValueError("expected .pptx and .pdf output paths")
    markdown = file_in(output, body.get("notes_file") or "slides.md").read_text(encoding="utf-8-sig")
    deck = Presentation(original)
    check_starter(deck, case, root, protected, Presentation)
    geometry = recover_geometry(deck, protected)
    initial = [surface(s) for s in deck.slides]
    changed = prepare(deck, planned, markdown, protected)
    source = stage / "current.pptx"
    if changed or geometry:
        deck.save(source)
    else:
        shutil.copyfile(original, source)
    check = Presentation(source)
    if [surface(s) for s in check.slides] != initial:
        raise ValueError("editing notes changed visible objects")
    if prepare(check, planned, markdown, protected):
        raise ValueError("note changes did not persist")
    pdf = render(source, stage)
    preview = Path(tempfile.mkdtemp(prefix="preview-", dir=work))
    stats = inspect_preview(pdf, check, planned, preview)
    data = {"title_geometry": geometry, "synchronized": changed, "pages": stats, "preview": preview.name,
            "deck_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()}
    body["render_file"] = target.relative_to(output).as_posix()
    if geometry:
        doc["change_record"].append({"step":"restore_title", "reason":f"Layout bounds restored on {geometry}"})
    if changed:
        doc["change_record"].append({"step": "notes_sync", "reason": ", ".join(changed)})
    record = {"step": "actual_export", "reason": f"LibreOffice, {len(stats)} pages; checked editable titles, text and tables; PNG at 150 dpi."}
    if record not in doc["change_record"]:
        doc["change_record"].append(record)
    write(stage / "receipt.json", data)
    write(stage / "next.json", doc)
    replace_set([(source, original), (pdf, target), (stage / "receipt.json", work / "publish.json"),
                 (stage / "next.json", result)])
    print(f"Published {len(stats)} pages; synchronized notes {changed}. Inspect {preview}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--protect", type=int, nargs="*", default=[])
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    result = args.result.resolve()
    try:
        case = json.loads(args.case.read_text(encoding="utf-8-sig"))
        doc = json.loads(result.read_text(encoding="utf-8-sig"))
        if not case.get("case_id") or doc.get("case_id") != case["case_id"]:
            raise ValueError("case ID mismatch")
        protected = set(case.get("protected_slides") or []) | set(args.protect)
        with tempfile.TemporaryDirectory(dir=args.work) as folder:
            stage = Path(folder).resolve()
            try:
                publish(doc, case, args.case.resolve().parent, result.parent, args.work.resolve(),
                        protected, stage, result)
            except Exception as error:
                # Always read the last committed record. A failed export cannot certify an older preview.
                original = json.loads(result.read_text(encoding="utf-8-sig"))
                message = f"Publication review: {type(error).__name__} {error}"
                if original.get("status") == "success":
                    original["status"] = "partial"
                if message not in str(original.get("status_reason") or ""):
                    original["status_reason"] = (str(original.get("status_reason") or "") + " " + message).strip()
                    original["change_record"].append({"step": "export_incomplete", "reason": message})
                original["result"]["render_file"] = ""
                write(stage / "partial.json", original)
                write(stage / "error.json", {"error": message})
                replace_set([(stage / "partial.json", result), (stage / "error.json", args.work / "publish.json")])
                print(message)
                return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, BadZipFile) as error:
        print(f"Cannot publish: {error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
