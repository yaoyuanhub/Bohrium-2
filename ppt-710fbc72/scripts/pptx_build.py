"""Build the editable deck and record each layout decision."""
import argparse
from pathlib import Path

import layout_budget as budget
from common import BUILD_LAYOUTS, DRAWING, dump, failure, load, match_layout, placeholder_type, print_json, text_of

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt
except Exception:
    Presentation = None


def make_catalog(presentation):
    catalog = []
    for layout in presentation.slide_layouts:
        slots = []
        try:
            for slot in layout.placeholders:
                slots.append(placeholder_type(slot))
        except Exception:
            pass
        catalog.append(dict(name=layout.name, layout=layout, slots=slots))
    return catalog


def select_layout(catalog, kind):
    terms = BUILD_LAYOUTS.get(kind, BUILD_LAYOUTS["bullets"])
    return match_layout(catalog, terms) or next(
        (row for row in catalog if {"title", "ctrTitle"} & set(row["slots"])),
        catalog[-1] if catalog else None)


def theme_accent(report):
    try:
        raw = next(value for value in (report or {}).get("theme_colors", []) if value and len(value) == 6)
        return RGBColor.from_string(raw)
    except Exception:
        return None


class Page:
    def __init__(self, slide, fonts):
        self.slide = slide
        self.latin, self.east_asian = fonts

    def style(self, run, size, color=None, bold=None, italic=None, use_fonts=True):
        run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold
        if italic is not None:
            run.font.italic = italic
        if color is not None:
            run.font.color.rgb = color
        if use_fonts and self.latin:
            run.font.name = self.latin
        if use_fonts and self.east_asian:
            props = run._r.get_or_add_rPr()
            key = f"{{{DRAWING}}}ea"
            child = props.find(key)
            if child is None:
                child = props.makeelement(key, {})
                props.append(child)
            child.set("typeface", self.east_asian)

    def textbox(self, box, wrap=True):
        shape = self.slide.shapes.add_textbox(*map(Inches, box))
        frame = shape.text_frame
        frame.word_wrap = wrap
        try:
            frame.auto_size = None
        except (ValueError, AttributeError):
            pass
        return frame

    def write(self, frame, lines, size, *, color=None, bold=None, italic=None, align=None, placeholder=False):
        if placeholder:
            frame.clear()
        for index, item in enumerate(lines):
            p = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            if align is not None:
                p.alignment = align
            if not placeholder:
                p.space_after = Pt(6)
            if isinstance(item, dict):
                word, points = item.get("text", ""), item.get("size", size)
                strong, ink = item.get("bold", False), item.get("color", color)
            else:
                word, points, strong, ink = str(item), size, bold, color
            run = p.add_run()
            run.text = word
            self.style(run, points, ink, strong, italic)

    def field(self, slot, box, lines, size, *, color, bold=False, align=None):
        if slot is None:
            self.write(self.textbox(box), lines, size, color=color, bold=bold, italic=False, align=align)
        else:
            self.write(slot.text_frame, lines, size, color=color, bold=True if bold else None, placeholder=True)

    def image(self, item, kind, caption_color):
        from PIL import Image

        x, y, width, height = (1.2, 1.35, 10.9, 5.0) if kind == "figure" else (8.35, 1.45, 4.35, 4.6)
        with Image.open(item["path"]) as source:
            iw, ih = source.size
        scale = min(width / (iw / 96.0), height / (ih / 96.0))
        w, h = iw / 96.0 * scale, ih / 96.0 * scale
        self.slide.shapes.add_picture(item["path"], Inches(x + (width - w) / 2),
                                      Inches(y + (height - h) / 2), Inches(w), Inches(h))
        if item.get("caption"):
            frame = self.textbox((x, min(y + height + 0.08, 6.9), width, 0.5))
            self.write(frame, [item["caption"]], 10, color=caption_color, bold=False, italic=True,
                       align=PP_ALIGN.CENTER if kind == "figure" else None)

    def table(self, rows, size, body):
        count = len(rows)
        width = max(map(len, rows))
        grid = self.slide.shapes.add_table(count, width, Inches(0.7), Inches(1.5),
                                           Inches(11.9), Inches(min(0.5 * count, 5.2))).table
        for row, cells in enumerate(rows):
            for col in range(width):
                cell = grid.cell(row, col)
                cell.text = str(cells[col]) if col < len(cells) else ""
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        self.style(run, size, body, bold=row == 0, italic=False, use_fonts=False)


def place_page(page, row, slots, palette, number, log):
    title_slot, body_slot = slots
    heading, body, gray, accent = palette
    layout = row.get("layout", "bullets")
    title_size = row.get("title_size", 28)
    body_size = row.get("body_size", 18) or 18
    title = [row.get("title", "")]
    if title_slot is None and body_slot is None:
        footer = page.textbox((12.4, 7.05, 0.7, 0.35), wrap=False)
        page.write(footer, [str(number)], 10, color=RGBColor.from_string("808080"),
                   bold=False, italic=False, align=PP_ALIGN.RIGHT)
    if layout in ("title", "closing"):
        page.field(title_slot, (1, 2.7, 11.33, 1.3), title, title_size + 8,
                   color=heading, bold=True, align=PP_ALIGN.CENTER)
        subtitle = row.get("subtitle")
        if subtitle:
            lines = subtitle if isinstance(subtitle, list) else [subtitle]
            page.field(body_slot, (1, 4, 11.33, 1.4), lines, 16, color=gray, align=PP_ALIGN.CENTER)
        return
    if layout == "section":
        page.field(title_slot, (1, 3, 11.33, 1.5), title, 34,
                   color=accent, bold=True, align=PP_ALIGN.CENTER)
        return

    page.field(title_slot, (0.6, 0.35, 12.13, 0.9), title, title_size, color=heading, bold=True)
    image = row.get("figure") or {}
    text_width = 12.13
    if image.get("path") and Path(image["path"]).exists():
        if layout != "figure":
            text_width = 7.5
        try:
            page.image(image, layout, gray)
        except Exception as exc:
            if log is not None:
                log.setdefault("warnings", []).append(dict(slide=number, issue="figure_embed_failed", detail=str(exc)))
    if layout == "table":
        rows = row.get("table", {}).get("rows") or row.get("rows") or []
        if rows:
            page.table(rows, row.get("body_size", 13), body)
    elif layout == "two-col":
        for index, items in enumerate(row.get("columns", [[], []])[:2]):
            text = [text_of(item) for item in items]
            lines = [item if item.startswith("• ") else "• " + item for item in text]
            page.write(page.textbox((0.6 + index * (5.85 + 0.35), 1.45, 5.85, 5.3)),
                       lines, body_size, color=body, bold=False, italic=False)
    elif body_slot is not None and layout != "bullets+figure":
        page.write(body_slot.text_frame, ["• " + text_of(item) for item in row.get("bullets", [])],
                   body_size, placeholder=True)
    else:
        page.write(page.textbox((0.6, 1.45, text_width, 5.3)), row.get("bullets", []), body_size,
                   color=body, bold=False, italic=False)


def build_with_pythonpptx(spec, out_path, template_path=None, log=None, report=None):
    try:
        prs = Presentation(template_path) if template_path else Presentation()
    except Exception as exc:
        if log is not None:
            log["warnings"].append(dict(issue="template_unusable", detail=failure(exc), fallback="academic_default_layout"))
        template_path = None
        prs = Presentation()
    if not template_path:
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    layouts = list(prs.slide_layouts)
    blank = next((lay for lay in layouts if lay.name.lower() in ("blank", "空白")),
                 layouts[6] if len(layouts) > 6 else layouts[-1])
    catalog = make_catalog(prs) if template_path else []
    meta = spec.get("deck_meta", {})
    inherit = bool(template_path and not (meta.get("font_latin") or meta.get("font_ea")))
    fonts = (None, None) if inherit else (meta.get("font_latin", "Arial"), meta.get("font_ea", "Noto Sans CJK SC"))
    accent = theme_accent(report) if template_path else None
    palette = (None if template_path else RGBColor.from_string("2B3A55"),
               RGBColor.from_string("1A1A1A"), RGBColor.from_string("555555"),
               accent or RGBColor.from_string("2B5BA8"))
    if log is not None:
        log.update(font_mode="theme_inherit" if inherit else "explicit",
                   accent_color=str(accent) if accent else None)

    for number, row in enumerate(spec.get("slides", []), 1):
        entry = select_layout(catalog, row.get("layout", "bullets"))
        slide = prs.slides.add_slide(entry["layout"] if entry else blank)
        ph_pairs = [(placeholder_type(slot), slot) for slot in slide.placeholders] if entry else []
        slots = tuple(next((slot for tag, slot in ph_pairs if tag in wanted), None)
                      for wanted in (("title", "ctrTitle"), ("body", "subTitle", "objText")))
        used = [slot.placeholder_format.idx for slot in slots if slot is not None]
        if log is not None:
            log_rows = log.setdefault("slides", [])
            record = next((item for item in log_rows if item.get("no") == number), None)
            if record is None:
                record = dict(no=number)
                log_rows.append(record)
            record.update(template_layout=entry["name"] if entry else None, placeholders_used=used,
                          inheritance="real" if used else "standalone")
        place_page(Page(slide, fonts), row, slots, palette, number, log)
        if row.get("notes"):
            slide.notes_slide.notes_text_frame.text = row["notes"]
    prs.save(out_path)
    return out_path


def preflight(spec, log):
    widths = {"two-col": 5.7, "bullets+figure": 7.4}
    for number, row in enumerate(spec.get("slides", []), 1):
        layout = row.get("layout", "bullets")
        if layout in ("title", "closing", "section"):
            check = dict(font_pt=row.get("title_size", 28), action="ok")
        elif layout == "figure":
            check = dict(font_pt=row.get("body_size", 18), action="ok")
        else:
            check = budget.budget_slide(row, widths.get(layout, 11.5), 5.1)
        row.setdefault("body_size", check["font_pt"])
        if check["action"] == "shrunk":
            row["body_size"] = check["font_pt"]
        if check["action"] == "trim" and row.get("bullets"):
            row["body_size"] = max(check["font_pt"], budget.MIN_FLOOR)
            log["warnings"].append(dict(slide=number, issue="content_exceeds_page",
                                        detail=f"even {check['font_pt']}pt overflows; trim content"))
        title = budget.budget_title(row, 12.0, row.get("title_size", 28))
        if not title["fits"]:
            row["title_size"] = 24
            log["warnings"].append(dict(slide=number, issue="title_too_long",
                                        detail=f"{title['lines']} lines at 28pt; title reduced to 24pt"))
        notes = budget.check_notes(row, " ".join(text_of(item) for item in row.get("bullets") or []))
        log["slides"].append(dict(no=number, layout=layout, body_font_pt=row.get("body_size"),
                                  title_font_pt=row.get("title_size"), notes=notes,
                                  budget={key: check[key] for key in ("font_pt", "action")}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("deck")
    parser.add_argument("out")
    parser.add_argument("template", nargs="?")
    parser.add_argument("--log")
    parser.add_argument("--report")
    args = parser.parse_args()
    spec = load(args.deck)
    try:
        report = load(args.report) if args.report else None
    except (OSError, ValueError):
        report = None
    log = dict(builder=None, template=args.template, slides=[], warnings=[])
    preflight(spec, log)
    template = args.template if args.template and Path(args.template).exists() else None
    if template is None and args.template:
        log["warnings"].append(dict(issue="template_not_found", detail=args.template))
    if Presentation is not None:
        log["builder"] = "python-pptx"
        build_with_pythonpptx(spec, args.out, template, log, report)
    else:
        from pptx_minimal import build
        log["builder"] = "pptx_minimal(fallback, stdlib-only)"
        build(spec, args.out)
        for row in log["slides"]:
            row["inheritance"] = "standalone_minimal_fallback"
        if template:
            log["warnings"].append(dict(issue="template_requires_pythonpptx",
                                        detail="python-pptx unavailable; built standalone deck"))
    filename = args.log or str(Path(args.out).with_suffix(".layout_log.json"))
    dump(log, filename)
    print("pptx:", args.out)
    print("log :", filename)
    print("builder:", log["builder"], "| warnings:", len(log["warnings"]))
    for warning in log["warnings"]:
        print("  warn:", end=" ")
        print_json(warning)


if __name__ == "__main__":
    main()
