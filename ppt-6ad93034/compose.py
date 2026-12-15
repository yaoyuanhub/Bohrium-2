"""Build one page per author-supplied plan entry. No content inference."""
from copy import deepcopy
from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt
from deckio import digest, distinct, dump, load


def shape_box(values):
    x, y, w, h = [Inches(n) for n in values]
    if min(x, y) < 0 or min(w, h) <= 0:
        raise ValueError(f"invalid box in inches {values}")
    return x, y, w, h


def choose(layouts, item):
    if "layout_index" in item:
        return layouts[int(item["layout_index"])]
    if item.get("role", "body").lower() in ("cover", "title"):
        terms = ("title", "cover")
    elif item.get("visual"):
        terms = ("two content", "picture")
    else:
        terms = ("title and content", "content")
    for term in (*terms, "blank"):
        for layout in layouts:
            if term in layout.name.lower():
                return layout
    return layouts[-1]


def slot(slide, *terms):
    choices = (p for p in slide.placeholders if any(
        term in str(p.placeholder_format.type) for term in terms))
    return max(choices, key=lambda p: (p.width or 0) * (p.height or 0), default=None)


def write_frame(frame, text, size=None, bold=None):
    first = frame.paragraphs[0]
    p_style = deepcopy(first._p.pPr)
    r_style = deepcopy(first.runs[0]._r.rPr) if first.runs else None
    frame.clear()
    frame.word_wrap = True
    for i, line in enumerate(text.split("\n")):
        para = frame.add_paragraph() if i else frame.paragraphs[0]
        if i and p_style is not None:
            para._p.insert(0, deepcopy(p_style))
        run = para.add_run()
        if r_style is not None:
            run._r.insert(0, deepcopy(r_style))
        run.text = line
        if size is not None:
            run.font.size = Pt(size)
        if bold is not None:
            run.font.bold = bold


def text_parts(slide, item, W, H, template):
    title = item["title"]
    top = slot(slide, "TITLE", "CENTER_TITLE")
    inherit = template and top is not None
    if top is None:
        top = slide.shapes.add_textbox(*shape_box([.55, .30, W - 1.10, .75]))
    write_frame(top.text_frame, title, None if inherit else (26 if len(title) < 48 else 22),
                None if inherit else True)

    body = item.get("body", "")
    if isinstance(body, list):
        body = "\n".join(map(str, body))
    if not body:
        return False
    if item.get("role") in ("cover", "title"):
        target = slot(slide, "SUBTITLE")
    else:
        target = slot(slide, "BODY", "OBJECT", "CONTENT", "TEXT")
    independent = target is not None and target._element is not top._element
    visual = item.get("visual")
    if not independent:
        target = slide.shapes.add_textbox(*shape_box(
            [.65, 1.45, (.42 if visual else .85) * W, H - 2.0]))
    elif visual and (target.width or 0) / 914400 > .58 * W:
        target.width = Inches(.42 * W)
    area = (target.width or 0) / 914400 * ((target.height or 0) / 914400)
    size = None if template and independent else max(15, min(22, int(16 + area / 7 - len(body) / 95)))
    write_frame(target.text_frame, body, size)
    return True


def table(slide, box, rows):
    obj = slide.shapes.add_table(len(rows), max(map(len, rows)), *box).table
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            write_frame(obj.cell(i, j).text_frame, str(value), 15 if not i else 13, i == 0)


def chart_data(spec):
    data = CategoryChartData()
    data.categories = spec["categories"]
    for series in spec["series"]:
        data.add_series(series["name"], series["values"])
    return data


def chart(slide, box, kind, spec):
    style = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS}[kind]
    obj = slide.shapes.add_chart(style, *box, chart_data(spec)).chart
    obj.has_legend = len(spec["series"]) > 1
    if obj.has_legend:
        obj.legend.include_in_layout = False
    obj.value_axis.has_major_gridlines = True


def image(slide, box, path):
    x, y, w, h = box
    with Image.open(path) as im:
        ratio = im.width / im.height
    if w / h > ratio:
        width = h * ratio
        x, w = x + int((w - width) / 2), int(width)
    else:
        height = w / ratio
        y, h = y + int((h - height) / 2), int(height)
    slide.shapes.add_picture(str(path), x, y, w, h)


def add_visual(slide, visual, folder, has_body, W, H):
    default = ([.50 * W, 1.45, .43 * W, H - 2.25] if has_body
               else [.85, 1.35, W - 1.70, H - 2.10])
    box = shape_box(visual.get("box") or default)
    kind = visual["type"]
    if kind == "image":
        image(slide, box, folder / visual["path"])
    elif kind == "table":
        table(slide, box, visual["rows"])
    elif kind in ("bar", "line"):
        chart(slide, box, kind, visual)
    else:
        raise ValueError(f"unknown visual type {kind}")
    if visual.get("caption"):
        x, y, w, h = box
        frame = slide.shapes.add_textbox(x, y + h + Inches(.04), w, Inches(.35))
        write_frame(frame.text_frame, visual["caption"], 10)


def add_notes(slide, item):
    notes, sources, segue = (item.get(k) for k in ("notes", "evidence", "transition"))
    if notes or sources:
        lines = [notes] if notes else []
        if sources:
            lines.append("Sources: " + ", ".join(sources))
        if segue:
            lines.append("Transition: " + segue)
        slide.notes_slide.notes_text_frame.text = "\n".join(lines)


def build(plan, output, template=None):
    spec = load(plan)
    pages = spec["slides"]
    if not isinstance(pages, list) or not pages:
        raise ValueError("slides must be a nonempty array")
    if spec.get("required_slides") and spec["required_slides"] != len(pages):
        raise ValueError(f"required_slides={spec['required_slides']!r}, received {len(pages)}")
    report = Path(str(output) + ".report.json")
    for dest in (output, report):
        distinct(dest, plan, template)
    if template is not None:
        deck = Presentation(str(template))
        ids = deck.slides._sldIdLst
        for node in list(ids):
            deck.part.drop_rel(node.rId)
            ids.remove(node)
    else:
        deck = Presentation()
        deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    W, H = deck.slide_width / 914400, deck.slide_height / 914400
    results = []
    for n, item in enumerate(pages, 1):
        try:
            layout = choose(deck.slide_layouts, item)
            slide = deck.slides.add_slide(layout)
            has_body = text_parts(slide, item, W, H, template is not None)
            visual = item.get("visual")
            if visual:
                add_visual(slide, visual, plan.parent, has_body, W, H)
            add_notes(slide, item)
            results.append(dict(page=n, role=item.get("role"), title=item["title"],
                                layout=layout.name, evidence=item.get("evidence", []),
                                seconds=item.get("seconds"), visual_type=(visual or {}).get("type")))
        except Exception as error:
            raise ValueError(f"page {n}: {type(error).__name__}: {error}") from error
    output.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(output))
    dump(report, dict(plan_sha256=digest(plan), template_sha256=digest(template) if template else None,
                      pages=results, deck_sha256=digest(output)))
    return dict(status="built", slides=len(pages), output=str(output))
