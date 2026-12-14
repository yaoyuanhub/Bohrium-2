"""Estimate line counts with the CJK and Latin width model."""
import json
import math
import re
import sys

from common import text_of

LINE_SPACING = 1.32
PARA_SPACING_PT = 6.0
LADDER = [18, 16, 14, 12, 11, 10]
MIN_FLOOR = 10
EAST_ASIAN = re.compile(r"[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF\u3000-\u303F]")


def text_em_width(text, font_pt):
    wide = len(EAST_ASIAN.findall(text))
    return wide * font_pt + (len(text) - wide) * font_pt * 0.55


def measure_lines(text, box_width_in, font_pt):
    width = text_em_width(text, font_pt)
    return max(1, math.ceil(width / (72 * box_width_in))) if width > 0 else 1


def budget_slide(slide, box_w_in, box_h_in, ladder=None, floor=None):
    sizes = ladder or LADDER
    floor = floor or MIN_FLOOR
    bullets = list(slide.get("bullets") or [])
    for column in slide.get("columns") or []:
        bullets.extend(column)
    text = [text_of(item) for item in bullets]
    table = (slide.get("table") or {}).get("rows") or []
    available = box_h_in * 72.0
    result = None
    for size in sizes:
        if size < floor:
            break
        lines = sum(measure_lines(item, box_w_in, size) for item in text)
        lines += sum(measure_lines(" ".join(row), box_w_in, size) for row in table)
        height = lines * size * LINE_SPACING + max(0, len(text) - 1) * PARA_SPACING_PT
        fits = height <= available
        action = ("ok" if size == sizes[0] else "shrunk") if fits else "trim"
        result = dict(font_pt=size, fits=fits, lines_total=lines, height_needed_pt=round(height, 1),
                      height_avail_pt=round(available, 1), action=action)
        if fits:
            return result
    if result is None:
        lines = sum(measure_lines(item, box_w_in, floor) for item in text)
        result = dict(font_pt=floor, fits=False, lines_total=lines, height_needed_pt=None,
                      height_avail_pt=available, action="trim")
    return result


def budget_title(slide, box_w_in, font_pt, max_lines=2):
    count = measure_lines(slide.get("title", ""), box_w_in, font_pt)
    return {"lines": count, "fits": count <= max_lines}


def check_notes(slide, body_text):
    note = (slide.get("notes") or "").strip()
    if not note:
        return {"ok": False, "reason": "notes_missing"}
    if len(note) < 40 or len(note) > 800:
        return dict(ok=False, reason="notes_too_short" if len(note) < 40 else "notes_too_long", len=len(note))
    body = "".join((body_text or "").split())
    condensed = "".join(note.split())
    if body and condensed.startswith(body):
        return {"ok": False, "reason": "notes_duplicate_body"}
    alphabet, spoken = set(body), set(condensed)
    score = len(alphabet & spoken) / max(1, len(alphabet | spoken))
    if body and score > 0.85:
        return {"ok": False, "reason": "notes_near_duplicate", "jaccard": round(score, 2)}
    return {"ok": True, "len": len(note)}


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as source:
        for number, row in enumerate(json.load(source).get("slides", []), 1):
            print(number, budget_slide(row, 11.5, 5.0))
