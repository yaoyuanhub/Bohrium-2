"""Read-only snapshots and UTF-8 reports. Shape indices are local to each level."""
from hashlib import sha256
from pathlib import Path
import json

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
                          + "\n", encoding="utf-8")


def distinct(target, *inputs):
    dest = Path(target).resolve()
    for source in inputs:
        if source is not None:
            src = Path(source).resolve()
            if src == dest or (dest.exists() and src.exists() and src.samefile(dest)):
                raise ValueError(f"output would overwrite input: {src}")


def box(shape, places):
    return [round((v or 0) / 914400, places)
            for v in (shape.left, shape.top, shape.width, shape.height)]


def categories(chart):
    return [value.label for value in chart.plots[0].categories]


def series(chart):
    return [dict(name=s.name, values=list(s.values)) for s in chart.series]


def snapshot(index, shape):
    entry = dict(index=index, name=shape.name, type=str(shape.shape_type), box=box(shape, 3))
    if shape.has_text_frame:
        entry.update(text=shape.text, runs=[])
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                f = r.font
                entry["runs"].append(dict(text=r.text, font=f.name,
                                          size=None if f.size is None else f.size.pt,
                                          bold=f.bold))
    if shape.has_table:
        entry["rows"] = [[c.text for c in row.cells] for row in shape.table.rows]
    if shape.has_chart:
        chart = shape.chart
        entry["chart_type"] = str(chart.chart_type)
        try:
            entry["categories"] = categories(chart)
            entry["series"] = []
            for s in chart.series:
                entry["series"].append(dict(name=s.name, values=list(s.values)))
        except (AttributeError, IndexError, TypeError) as error:
            entry["chart_data"] = f"unreadable by python-pptx: {type(error).__name__}: {error}"
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        entry["children"] = [snapshot(i, child) for i, child in enumerate(shape.shapes)]
    return entry


def inspect(source, report):
    distinct(report, source)
    deck = Presentation(str(source))
    layouts, pages = [], []
    for idx, layout in enumerate(deck.slide_layouts):
        slots = [dict(idx=p.placeholder_format.idx, name=p.name,
                      type=str(p.placeholder_format.type), box=box(p, 2))
                 for p in layout.placeholders]
        layouts.append(dict(index=idx, name=layout.name, placeholders=slots))
    for n, page in enumerate(deck.slides, 1):
        frame = page.notes_slide.notes_text_frame if page.has_notes_slide else None
        pages.append(dict(page=n, layout=page.slide_layout.name,
                          notes=frame.text if frame is not None else "",
                          shapes=[snapshot(i, s) for i, s in enumerate(page.shapes)]))
    dump(report, dict(source_sha256=digest(source),
                      slide_size_inches=[deck.slide_width / 914400, deck.slide_height / 914400],
                      masters=len(deck.slide_masters), layouts=layouts, slides=pages))
    return dict(layouts=len(layouts), slides=len(pages))

