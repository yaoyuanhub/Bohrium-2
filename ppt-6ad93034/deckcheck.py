"""Audit a deck's geometry and typography. Run with a PPTX and a report directory."""

import json
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.util import Emu

TOLERANCE = Emu(9525)
MIN_TYPE_PT = 8.0
EMU_PER_INCH = 914400
MAX_PICTURE_DISTORTION = 0.05


def page_numbers_present(slides):
    def looks_numbered(shape):
        if not shape.has_text_frame:
            return False
        label = shape.text_frame.text.strip()
        return len(label) <= 3 and label.isdigit()
    return sum(any(looks_numbered(shape) for shape in page.shapes) for page in slides)


def _has_title_slot(shape):
    if shape.is_placeholder:
        try:
            return shape.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
        except (ValueError, KeyError):
            pass
    return False


def _distortion(shape):
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            width, height = shape.image.size
            if height and shape.height:
                visible_w = 1 - shape.crop_left - shape.crop_right
                visible_h = 1 - shape.crop_top - shape.crop_bottom
                if min(visible_w, visible_h) <= 0:
                    return None
                native = width * visible_w / (height * visible_h)
                return abs(shape.width / shape.height - native) / native
        except (ValueError, AttributeError):
            pass
    return None


def _page(slide, number, width, height, hard, soft):
    outside, pictures, sizes = [], [], []
    title = False
    text_count = 0
    for shape in slide.shapes:
        try:
            x, y, w, h = shape.left, shape.top, shape.width, shape.height
        except (AttributeError, ValueError, KeyError):
            x = y = w = h = None
        if None in (x, y, w, h):
            soft.append(f"slide {number}: unresolved geometry for {shape.name}")
        elif min(x, y) < -TOLERANCE or x + w > width + TOLERANCE or y + h > height + TOLERANCE:
            outside.append(shape.name)
        if shape.has_text_frame and shape.text_frame.text.strip():
            text_count += 1
            sizes.extend(run.font.size.pt for para in shape.text_frame.paragraphs for run in para.runs
                         if run.font.size is not None)
        if _has_title_slot(shape):
            title = True
        error = _distortion(shape)
        if error is not None:
            pictures.append(dict(name=shape.name, distortion=round(error, 4)))
            if error > MAX_PICTURE_DISTORTION:
                hard.append(f'slide {number}: picture "{shape.name}" stretched {error:.1%}')
    minimum = min(sizes, default=None)
    if outside:
        hard.append(f"slide {number}: {len(outside)} shape(s) outside the canvas: {outside[:4]}")
    if minimum is not None and minimum < MIN_TYPE_PT:
        hard.append(f"slide {number}: smallest type {minimum} pt (floor {MIN_TYPE_PT})")
    if not title:
        soft.append(f"slide {number}: no title placeholder")
    return dict(page=number, shapes=len(slide.shapes), text_runs=text_count, min_pt=minimum,
                title_slot=title, overflow=outside, pictures=pictures)


def audit(deck_path, report_dir):
    path, target = Path(deck_path), Path(report_dir)
    target.mkdir(parents=True, exist_ok=True)
    deck = Presentation(path)
    width, height = deck.slide_width, deck.slide_height
    slides = list(deck.slides)
    hard, warnings = [], []
    pages = [_page(s, i, width, height, hard, warnings) for i, s in enumerate(slides, 1)]
    numbered = page_numbers_present(slides)
    if len(pages) >= 3 and numbered < len(pages) - 1:
        warnings.append(f"page numbers found on {numbered}/{len(pages)} slides")
    if not pages:
        hard.append("deck has no slides")
    report = dict(deck=str(path), deck_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  slides=len(pages), size_inch=[round(n / EMU_PER_INCH, 2) for n in (width, height)],
                  masters=len(deck.slide_masters), layout_count=sum(len(m.slide_layouts) for m in deck.slide_masters),
                  page_number_slides=numbered, hard_defects=hard, warnings=warnings, ok=not hard, pages=pages)
    (target / "deck-audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {k: report[k] for k in ("ok", "slides", "hard_defects", "warnings")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return report


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: python deckcheck.py deck.pptx report-dir")
    report = audit(*sys.argv[1:])
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
