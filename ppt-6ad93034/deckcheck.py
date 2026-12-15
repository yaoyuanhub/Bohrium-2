"""Check the saved file independently. This is a structural screen, not acceptance."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from deckio import dump, distinct


def examine(deck, slide, number, hard, warnings):
    overflow, pictures, sizes = [], [], []
    title = numbered = False
    count = 0
    for shape in slide.shapes:
        x, y, w, h = (value or 0 for value in
                      (shape.left, shape.top, shape.width, shape.height))
        if (x < -9525 or y < -9525 or x + w > deck.slide_width + 9525
                or y + h > deck.slide_height + 9525):
            overflow.append(shape.name)
        if shape.is_placeholder:
            try:
                if shape.placeholder_format.type in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
                    title = True
            except (KeyError, ValueError):
                pass
        if shape.has_text_frame and shape.text.strip():
            count += 1
            label = shape.text.strip()
            if label.isdigit() and len(label) <= 3:
                numbered = True
            for p in shape.text_frame.paragraphs:
                for run in p.runs:
                    size = run.font.size
                    if size is not None:
                        sizes.append(size.pt)
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and h:
            try:
                dx, dy = shape.image.size
                if not dx or not dy:
                    continue
                ratio = dx / dy
                distortion = abs(w / h - ratio) / ratio
            except (AttributeError, ValueError):
                continue
            pictures.append(dict(name=shape.name, distortion=round(distortion, 4)))
            if distortion > .05:
                hard.append(f"Page {number}: picture {shape.name} distortion {distortion:.1%} > 5%")
    if overflow:
        hard.append(f"Page {number}: {len(overflow)} objects outside by >9525 EMU: "
                    + ", ".join(overflow[:4]))
    minimum = min(sizes, default=None)
    if minimum is not None and minimum < 8:
        hard.append(f"Page {number}: minimum explicit text size {minimum:g} pt < 8 pt")
    if not title:
        warnings.append(f"Page {number}: no title placeholder")
    return dict(page=number, shapes=len(slide.shapes), text_runs=count, min_pt=minimum,
                title_slot=title, overflow=overflow, pictures=pictures), numbered


def audit(source, folder):
    folder.mkdir(exist_ok=True, parents=True)
    target = folder / "deck-audit.json"
    distinct(target, source)
    deck = Presentation(source)
    hard, warnings, pages = [], [], []
    n = len(deck.slides)
    hits = 0
    if not n:
        hard.append("No slides")
    for i, slide in enumerate(deck.slides, 1):
        entry, numbered = examine(deck, slide, i, hard, warnings)
        hits += numbered
        pages.append(entry)
    if n >= 3 and hits < n - 1:
        warnings.append(f"Possible missing page numbers: {hits}/{n} slides have short digit labels")
    result = dict(deck=source, checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  slides=n, size_inch=[round(x / 914400, 2) for x in (deck.slide_width, deck.slide_height)],
                  masters=len(deck.slide_masters),
                  layout_count=sum(len(m.slide_layouts) for m in deck.slide_masters),
                  page_number_slides=hits, hard_defects=hard, warnings=warnings, ok=not hard, pages=pages)
    dump(target, result)
    return dict(ok=not hard, slides=n, hard_defects=len(hard), warnings=len(warnings))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        summary = audit(args.source, args.folder)
        print(json.dumps(summary, ensure_ascii=False))
        return 0 if summary["ok"] else 1
    except Exception as error:
        print(f"audit: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

