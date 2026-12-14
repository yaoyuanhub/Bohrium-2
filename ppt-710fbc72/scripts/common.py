"""Shared report I/O and template vocabulary."""
import json
from pathlib import Path

DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"
PRESENTATION = "http://schemas.openxmlformats.org/presentationml/2006/main"
RELATIONSHIPS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
EMU = 914400

PROBE_LAYOUTS = {
    "title": ("title slide", "标题", "title"),
    "section": ("section", "节"),
    "bullets": ("title and content", "标题和内容", "title only", "仅标题"),
    "bullets+figure": ("two content", "两栏", "title and content"),
    "two-col": ("two content", "两栏"),
    "table": ("title only", "仅标题"),
    "figure": ("picture", "图片", "title only"),
    "blank": ("blank", "空白"),
}
BUILD_LAYOUTS = {
    "title": ("title slide", "标题幻灯片", "title", "标题"),
    "closing": ("title slide", "thank", "title", "标题"),
    "section": ("section header", "节标题", "title", "标题"),
    "bullets": ("title and content", "标题和内容", "1 title and content", "title only", "标题"),
    "bullets+figure": ("two content", "两栏内容", "title and content", "title only", "标题"),
    "two-col": ("two content", "两栏内容", "title only"),
    "table": ("title only", "仅标题", "title and content", "blank"),
    "figure": ("title only", "仅标题", "picture", "title and content", "blank"),
    "blank": ("blank", "空白"),
}


def dump(value, filename):
    with open(filename, "w", encoding="utf-8") as dest:
        json.dump(value, dest, ensure_ascii=False, indent=1, default=str)


def load(filename):
    with open(filename, encoding="utf-8") as source:
        return json.load(source)


def failure(exc):
    return f"{type(exc).__name__}: {exc}"


def print_json(value):
    print(json.dumps(value, ensure_ascii=False))


def match_layout(layouts, terms):
    return next((row for term in terms for row in layouts
                 if term in row["name"].lower()), None)


def placeholder_type(shape):
    tag = shape._element.find(f"{{{PRESENTATION}}}nvSpPr/{{{PRESENTATION}}}nvPr/{{{PRESENTATION}}}ph")
    return "body" if tag is None else tag.get("type", "body") or "body"


def shape_box(shape, places):
    return [round(value / EMU, places)
            for value in (shape.left, shape.top, shape.width, shape.height)]


def text_of(bullet):
    return bullet.get("text", "") if isinstance(bullet, dict) else str(bullet)


def text_records(path):
    if not path or not Path(path).is_file():
        return []
    output = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            output.append(json.loads(line))
        except ValueError:
            continue
    return output
