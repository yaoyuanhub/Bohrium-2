"""Common contracts and styles for the graphical abstract tools."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
VERSION = "1.0.0"
FONT = "Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', sans-serif"
CONFIG = json.loads((Path(__file__).resolve().parents[1] / "references" / "ga_presets.json").read_text(encoding="utf-8"))
PALETTE = [color for name, color in CONFIG["palettes"]["okabe_ito_grayscale_safe"].items() if name != "charcoal"]
PRESETS = {
    key: tuple(style[field] for field in ("width_mm", "max_height_mm", "min_dpi", "min_font_pt", "min_stroke_pt"))
    for key, style in CONFIG["journal_presets"].items()
}
THEMES = {
    key: tuple(style[field].lstrip("#") for field in ("fill", "stroke", "header_bg", "text"))
    for key, style in CONFIG["panel_themes"].items()
}
ENTITIES = {
    key: (style["shape"], style["fill"].lstrip("#"), style["stroke"].lstrip("#"))
    for key, style in CONFIG["entity_styles"].items()
}
RELATIONS = {
    key: (style["stroke"].lstrip("#"), style["marker_end"],
          "" if style["dasharray"] == "none" else style["dasharray"], style["width"], style["label_hint"])
    for key, style in CONFIG["relation_styles"].items()
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8") if isinstance(content, str) else content
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(data)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def report(value, path=""):
    message = json.dumps(value, ensure_ascii=False, indent=2)
    if path:
        save(path, message.replace("\n", os.linesep))
    return message


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(str(value).strip().replace(",", ""))
    except (ValueError, TypeError):
        return None
    return value if math.isfinite(value) else None


def rows_from(file, sheet=None):
    path = Path(file)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t" if suffix == ".tsv" else ",")
            return reader.fieldnames or [], list(reader)
    if suffix == ".json":
        data = read_json(path)
        if isinstance(data, dict):
            data = data.get("rows", data.get("data", []))
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise ValueError("Expected a JSON record array, or an object with rows/data")
        return list(dict.fromkeys(key for row in data for key in row)), data
    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            tab = book[sheet] if sheet else book.active
            values = tab.values
            columns = [str(x) if x is not None else "" for x in next(values, ())]
            return columns, [dict(zip(columns, row)) for row in values]
        finally:
            book.close()
    raise ValueError(f"Unsupported table type: {suffix}")


def parts(spec):
    return (
        spec.get("panels") or spec.get("stages") or spec.get("compartments") or [],
        spec.get("nodes") or spec.get("entities") or [],
        spec.get("edges") or spec.get("relations") or [],
    )


def owner(node, default=""):
    return node.get("panel") or node.get("stage") or node.get("compartment") or default


def relation(record):
    return str(record.get("relation_type") or record.get("flow_type") or "causal").lower().strip()


def safe_id(value):
    identifier = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(value).strip())
    if not re.match("[a-zA-Z]", identifier):
        return "el_" + identifier
    return identifier


def local(tag):
    return tag.rsplit("}", 1)[-1]


def fmt(value):
    return f"{value:.4f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def svg(parent, tag, text=None, **attributes):
    attrs = {k.rstrip("_").replace("_", "-"): fmt(v) for k, v in attributes.items() if v is not None}
    name = f"{{{SVG}}}{tag}"
    element = ET.Element(name, attrs) if parent is None else ET.SubElement(parent, name, attrs)
    if text is not None:
        element.text = str(text)
    return element


def write_svg(path, root):
    save(path, ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")


def source_attrs(record):
    ref = record.get("source_ref")
    return json.dumps(ref, ensure_ascii=False) if ref else ""


def svg_length(value, unit="px"):
    m = re.fullmatch(r"\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*(px|mm|cm|in|pt|pc)?\s*",
                     value or "", flags=re.I)
    if not m:
        return None
    factors = {"px": 1, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "pt": 96 / 72, "pc": 16}
    return float(m[1]) * factors[(m[2] or "px").lower()] / factors[unit]


def viewbox(root):
    try:
        values = [float(x) for x in re.split(r"[\s,]+", root.get("viewBox", "").strip())]
    except ValueError:
        values = []
    if len(values) == 4 and all(map(math.isfinite, values)) and min(values[2:]) > 0:
        return tuple(values)
    width = svg_length(root.get("width"))
    height = svg_length(root.get("height"))
    if not width or not height or min(width, height) <= 0:
        raise ValueError("SVG requires a nonempty viewBox or positive width and height")
    return 0, 0, width, height
