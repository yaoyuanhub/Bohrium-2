"""Lay out a containment tree as editable SVG objects with a location map."""

import argparse
import math
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from matplotlib.font_manager import FontProperties, findfont
from PIL import ImageFont

from _common import SVG_NS, read_json, run_script, write_json

PADDING = 16
GAP = 12
FONT_SIZE = 15
LINE_HEIGHT = 21


@dataclass
class Box:
    node: dict
    lines: list[str]
    width: int
    height: int
    children: list = field(default_factory=list)


def element(parent, kind, attributes=None, text=None):
    attrs = {key: str(value) for key, value in (attributes or {}).items()}
    child = etree.SubElement(parent, f"{{{SVG_NS}}}{kind}", attrs)
    child.text = text
    return child


def measure(node, font, used, parent=None):
    identifier, label, source = node["id"], node["label"].strip(), node["source"].strip()
    if not identifier or any(ch.isspace() for ch in identifier) or identifier in used or not label or not source:
        raise ValueError("Object needs a unique ID, a label and a supporting locator")
    if parent is not None and not node.get("membership_source", "").strip():
        raise ValueError(f"Membership locator missing for {identifier}")
    used.add(identifier)
    lines = label.splitlines()
    title_width = math.ceil(max(font.getlength(line) for line in lines)) + 2 * PADDING
    title_height = PADDING + LINE_HEIGHT * len(lines)
    children = node.get("members", [])
    if not children:
        return Box(node, lines, max(108, title_width), title_height + PADDING)

    count = node.get("columns", min(2, len(children)))
    if type(count) is not int or not 1 <= count <= len(children):
        raise ValueError("Columns must fit the number of immediate members")
    boxes = [measure(child, font, used, identifier) for child in children]
    row_max = []
    for start in range(0, len(boxes), count):
        row_max.append(max(box.height for box in boxes[start:start + count]))
    col_max = [max(box.width for box in boxes[index::count]) for index in range(count)]
    grid_width = sum(col_max) + (count - 1) * GAP
    grid_height = sum(row_max) + (len(row_max) - 1) * GAP
    result = Box(node, lines, max(title_width, 2 * PADDING + grid_width), title_height + GAP + grid_height + PADDING)
    for index, child in enumerate(boxes):
        row, col = divmod(index, count)
        x = PADDING + sum(col_max[:col]) + GAP * col
        y = title_height + GAP + sum(row_max[:row]) + GAP * row
        result.children.append((child, x, y))
    return result


def draw(box, parent, offset, canvas, depth, parent_id, ledger):
    node = box.node
    identifier = node["id"]
    x, y = offset
    group = element(parent, "g", {"id": identifier, "transform": f"translate({x} {y})"})
    element(group, "title", text=node["label"])
    element(group, "desc", text=node["source"])
    fill = "#ffffff"
    if box.children:
        fill = ("#eff5f7", "#e5efec")[depth % 2]
    element(group, "rect", {
        "width": box.width, "height": box.height, "rx": 8,
        "stroke": "#476774", "fill": node.get("fill", fill),
    })
    heading = element(group, "text", {
        "x": PADDING, "y": PADDING + FONT_SIZE, "font-size": FONT_SIZE, "fill": "#203d4b",
    })
    for i, line in enumerate(box.lines):
        element(heading, "tspan", {"x": PADDING, "dy": LINE_HEIGHT if i else 0}, line)
    abs_x, abs_y = canvas
    ledger[identifier] = {
        "parent": parent_id, "label": node["label"], "source": node["source"],
        "membership_source": node.get("membership_source"),
        "box_viewbox": [abs_x, abs_y, box.width, box.height],
    }
    for child, cx, cy in box.children:
        draw(child, group, (cx, cy), (abs_x + cx, abs_y + cy), depth + 1, identifier, ledger)


def render(spec, output):
    family = spec.get("font", "DejaVu Sans")
    font_path = findfont(FontProperties(family=family))
    font = ImageFont.truetype(font_path, FONT_SIZE)
    box = measure(spec["root"], font, set())
    width, height = box.width + 24, box.height + 24
    svg = etree.Element(f"{{{SVG_NS}}}svg", nsmap={None: SVG_NS}, attrib={
        "width": str(width), "height": str(height),
        "viewBox": f"0 0 {width} {height}", "font-family": family,
    })
    title = spec.get("title", box.node["label"])
    element(svg, "title", text=title)
    element(svg, "desc", text="Nested boxes encode documented membership. Geometry is not a physical scale.")
    objects = {}
    draw(box, svg, (12, 12), (12, 12), 0, None, objects)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "hierarchy.svg"
    etree.ElementTree(svg).write(str(path), encoding="UTF-8", xml_declaration=True)
    write_json(output / "hierarchy-map.json", {"figure": title, "objects": objects})
    run_script("svg_proof.py", path, output, "--dpi", spec.get("dpi", 180))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("structure", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    render(read_json(args.structure), args.out)


if __name__ == "__main__":
    main()
