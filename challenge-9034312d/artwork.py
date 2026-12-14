"""Editable SVG artwork for a positioned, evidence-linked graph."""

import hashlib
import math
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unicodedata
from xml.etree import ElementTree as ET


INK = "#26323b"
PALETTE = ("#e4efed", "#e9edf6", "#f4eadb", "#eee8f5", "#eaf0df")
COLORS = {
    "activation": "#17644c",
    "inhibition": "#a43849",
    "transport": "#12688a",
    "signal": "#865711",
    "sequence": "#46596b",
    "dependency": "#475572",
}
DIRECTED = {"activation", "transport", "signal", "sequence", "dependency"}
FONTS = "Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif"


def elem(parent, tag, **attrs):
    return ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def number(value):
    return format(float(value), ".9g")


def points_attr(coords):
    return " ".join(f"{number(x)},{number(y)}" for x, y in coords)


def text(parent, value, x, y, size, **attrs):
    item = elem(
        parent,
        "text",
        x=number(x),
        y=number(y),
        font_size=number(size),
        font_family=FONTS,
        fill=INK,
        **attrs,
    )
    item.text = str(value)
    return item


def advance(char):
    if unicodedata.combining(char):
        return 0
    if unicodedata.east_asian_width(char) in {"F", "W"}:
        return 1.05
    return 0.85 if char in "MW@%wm" else 0.64


def lines_for(value, max_width, size):
    """Wrap when necessary, preferring existing spaces and supporting unspaced CJK."""
    result = []
    for paragraph in str(value).splitlines() or [""]:
        line, width = "", 0
        for char in paragraph:
            unit = advance(char) * size
            if line and width + unit > max_width:
                cut = line.rfind(" ")
                if cut > len(line) // 2:
                    result.append(line[:cut])
                    line = line[cut + 1 :]
                else:
                    result.append(line)
                    line = ""
                width = sum(advance(c) for c in line) * size
            line += char
            width += unit
        result.append(line)
    return result


def terminal(parent, key, kind, coords, color):
    if kind not in DIRECTED and kind != "inhibition":
        return
    x, y = coords[-1]
    for sx, sy in reversed(coords[:-1]):
        length = math.hypot(x - sx, y - sy)
        if length:
            break
    else:
        raise ValueError(f"No terminal segment for {key}.")
    dx, dy = (x - sx) / length, (y - sy) / length
    nx, ny = -dy, dx
    if kind == "inhibition":
        elem(
            parent,
            "line",
            id=key,
            x1=number(x + 5 * nx),
            y1=number(y + 5 * ny),
            x2=number(x - 5 * nx),
            y2=number(y - 5 * ny),
            stroke=color,
            stroke_width=2.6,
        )
    else:
        depth = min(9, length * 0.85)
        hx, hy = x - depth * dx, y - depth * dy
        wing = min(4.2, depth * 0.5)
        elem(
            parent,
            "polygon",
            id=key,
            fill=color,
            points=points_attr(
                [(x, y), (hx + wing * nx, hy + wing * ny), (hx - wing * nx, hy - wing * ny)]
            ),
        )


def bounds_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def badge_position(path, blocked):
    for a, b in sorted(zip(path, path[1:]), key=lambda ab: -math.dist(*ab)):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 15:
            continue
        for t in (0.5, 0.3, 0.7):
            for distance in (13, -13, 23, -23):
                x = a[0] + t * dx - distance * dy / length
                y = a[1] + t * dy + distance * dx / length
                box = (x - 10, y - 8, x + 10, y + 8)
                if not any(bounds_overlap(box, item) for item in blocked):
                    return x, y, box
    return None


def make_svg(model, boxes, paths, labels):
    nodes, edges = model["nodes"], model.get("edges", [])
    if len(paths) != len(edges):
        raise ValueError("Every model edge must have one route.")
    extents = [(x, y, x + w, y + h) for x, y, w, h in boxes.values()]
    blocked = [(x - 3, y - 3, r + 3, b + 3) for x, y, r, b in extents]
    for path in paths:
        if len(path) < 2:
            raise ValueError("A route needs two endpoint coordinates.")
        for (x, y), (a, b) in zip(path, path[1:]):
            blocked.append((min(x, a) - 2, min(y, b) - 2, max(x, a) + 2, max(y, b) + 2))
        extents += [(x, y, x, y) for x, y in path]
    left = math.floor(min(q[0] for q in extents)) - 36
    right = max(math.ceil(max(q[2] for q in extents)) + 36, left + 420)
    width = right - left
    title_lines = lines_for(model.get("title") or "Source-linked drawing", width - 48, 21)
    top = math.floor(min(q[1] for q in extents)) - 46 - 27 * len(title_lines)
    legend_y = math.ceil(max(q[3] for q in extents)) + 49
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "version": "1.1"})
    elem(root, "title").text = str(model.get("title") or "Source-linked drawing")
    for i, line in enumerate(title_lines):
        text(root, line, left + 20, top + 30 + 27 * i, 21, font_weight="bold")
    bodies = elem(root, "g", id="nodes")
    groups = {}
    for i, node in enumerate(nodes, 1):
        key = node["id"]
        x, y, w, h = boxes[key]
        group = str(node.get("group") or "")
        color_idx = hashlib.sha256(group.encode("utf-8")).digest()[0] if group else 0
        fill = PALETTE[color_idx % len(PALETTE)]
        if group:
            groups.setdefault(group, (len(groups) + 1, fill))
        item = elem(
            bodies, "g", id=f"node-{i}", data_id=key, data_source=node["source"], data_group=group
        )
        elem(item, "title").text = str(node["label"]) + " · " + str(node["source"])
        elem(
            item,
            "rect",
            id=f"box-{i}",
            x=number(x),
            y=number(y),
            width=number(w),
            height=number(h),
            rx=0 if node.get("shape") == "square" else 6,
            fill=fill,
            stroke="#657783",
            stroke_width=1.3,
        )
        rows = labels[key]
        max_ems = max((sum(advance(ch) for ch in line) for line in rows), default=1)
        label_height = h - 18 if group else h
        size = min(15, (w - 12) / max(1, max_ems), (label_height - 7) / max(1, len(rows) * 1.23))
        pitch = size * 1.23
        base = y + label_height / 2 - (len(rows) - 1) * pitch / 2 + size * 0.34
        label_group = elem(item, "g", id=f"label-{i}")
        for j, line in enumerate(rows):
            text(
                label_group,
                line,
                x + w / 2,
                base + j * pitch,
                size,
                id=f"label-{i}-{j+1}",
                text_anchor="middle",
            )
        if group:
            index = groups[group][0]
            text(item, f"G{index}", x + w / 2, y + h - 8, 11,
                 id=f"node-group-{i}", text_anchor="middle", data_group=group)
    wires = elem(root, "g", id="edges")
    badges = elem(root, "g", id="edge-numbers")
    legend = elem(root, "g", id="legend")
    omitted = []
    node_labels = {row["id"]: str(row["label"]) for row in nodes}
    for i, (edge, path) in enumerate(zip(edges, paths), 1):
        kind = str(edge["kind"])
        color = COLORS.get(kind, "#5f6972")
        item = elem(
            wires,
            "g",
            id=f"edge-{i}",
            data_from=edge["from"],
            data_to=edge["to"],
            data_kind=kind,
            data_source=edge["source"],
        )
        elem(item, "title").text = f"{i}. {kind} · {edge['source']}"
        style = {"stroke_dasharray": "5 4"} if kind in {"association", "hypothesis"} else {}
        elem(
            item,
            "polyline",
            id=f"line-{i}",
            points=points_attr(path),
            fill="none",
            stroke=color,
            stroke_width=1.8,
            stroke_linejoin="round",
            **style,
        )
        terminal(item, f"head-{i}", kind, path, color)
        pos = badge_position(path, blocked)
        if pos:
            x, y, box = pos
            blocked.append(box)
            text(badges, i, x, y + 3.4, 10, id=f"badge-{i}", text_anchor="middle", font_weight="bold")
        else:
            omitted.append(i)
        sym = " → " if kind in DIRECTED else (" ⊣ " if kind == "inhibition" else " — ")
        caption = f"{i}. {node_labels[edge['from']]}{sym}{node_labels[edge['to']]} · {kind}"
        if edge.get("label"):
            caption += " · " + str(edge["label"])
        row = elem(legend, "g", id=f"legend-{i}", data_kind=kind, data_source=edge["source"])
        swatch = [(left + 20, legend_y - 4), (left + 51, legend_y - 4)]
        elem(
            row,
            "line",
            x1=swatch[0][0],
            x2=swatch[1][0],
            y1=swatch[0][1],
            y2=swatch[1][1],
            stroke=color,
            stroke_width=1.8,
            **style,
        )
        terminal(row, f"legend-head-{i}", kind, swatch, color)
        for line in lines_for(caption, width - 92, 12):
            text(row, line, left + 64, legend_y, 12)
            legend_y += 17
        legend_y += 3
    for name, (index, color) in groups.items():
        entry = elem(legend, "g", id=f"group-key-{index}", data_group=name)
        elem(
            entry,
            "rect",
            x=left + 20,
            y=legend_y - 10,
            width=14,
            height=10,
            fill=color,
            stroke="#657783",
        )
        for line in lines_for(f"G{index} · {name}", width - 78, 12):
            text(entry, line, left + 45, legend_y, 12)
            legend_y += 17
    height = max(1, legend_y + 15 - top)
    root.set("viewBox", f"{left} {top} {width} {height}")
    root.set("width", str(width))
    root.set("height", str(height))
    # A solid canvas produces the same white background in vector and raster viewers.
    root.insert(
        1,
        ET.Element(
            "rect",
            {
                "id": "canvas",
                "x": str(left),
                "y": str(top),
                "width": str(width),
                "height": str(height),
                "fill": "#ffffff",
            },
        ),
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), {
        "view_box": [left, top, width, height],
        "legend_only_edge_numbers": omitted,
    }


def mupdf_preview(svg_path):
    """Compensate for the fallback renderer's CSS-pixel units and missing SVG dashes."""
    root = ET.parse(svg_path).getroot()
    for dim in ("width", "height"):
        value = root.get(dim, "").strip()
        match = re.fullmatch(r"([+]?(?:\d+(?:\.\d*)?|\.\d+))(?:px)?", value)
        if match:
            root.set(dim, number(float(match.group(1)) * 72 / 96) + "pt")
    ns = "{http://www.w3.org/2000/svg}"
    for parent in root.iter():
        for i, shape in enumerate(list(parent)):
            # The renderer emits this exact line pattern for association and hypothesis.
            if shape.get("stroke-dasharray") != "5 4":
                continue
            if shape.tag == ns + "polyline":
                coords = [
                    tuple(map(float, pair.split(","))) for pair in shape.get("points", "").split()
                ]
            elif shape.tag == ns + "line":
                coords = [(float(shape.get("x" + j)), float(shape.get("y" + j))) for j in ("1", "2")]
            else:
                continue
            omit = {"x1", "x2", "y1", "y2", "points", "stroke-dasharray"}
            group = ET.Element(ns + "g", {k: v for k, v in shape.attrib.items() if k not in omit})
            elapsed = 0.0
            for (x, y), (tx, ty) in zip(coords, coords[1:]):
                span = math.hypot(tx - x, ty - y)
                if span == 0:
                    continue
                dx, dy = (tx - x) / span, (ty - y) / span
                # Dash intervals follow arclength across bends, as in the editable original.
                period = 9 * math.floor(elapsed / 9)
                while period < elapsed + span:
                    begin = max(0, period - elapsed)
                    end = min(span, period + 5 - elapsed)
                    if end > begin:
                        ET.SubElement(
                            group,
                            ns + "line",
                            {
                                "x1": number(x + dx * begin),
                                "y1": number(y + dy * begin),
                                "x2": number(x + dx * end),
                                "y2": number(y + dy * end),
                            },
                        )
                    period += 9
                elapsed += span
            parent.remove(shape)
            parent.insert(i, group)
    # MuPDF expects an unprefixed SVG root.
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def export_previews(svg_path, pdf_path, png_path, dpi=240):
    """Render and check both deliverables before replacing either final preview."""
    svg_path, pdf_path, png_path = map(Path, (svg_path, pdf_path, png_path))
    if len({p.resolve() for p in (svg_path, pdf_path, png_path)}) != 3:
        raise ValueError("Editable SVG and the two preview paths must be distinct.")
    if not isinstance(dpi, int) or isinstance(dpi, bool) or not 36 <= dpi <= 1200:
        raise ValueError("Preview DPI must be an integer between 36 and 1200.")
    errors = []
    for backend in ("inkscape", "cairosvg", "pymupdf"):
        try:
            from PIL import Image

            with TemporaryDirectory(prefix="diagram-preview-") as temp:
                pdf, png = Path(temp) / "figure.pdf", Path(temp) / "figure.png"
                if backend == "inkscape":
                    binary = shutil.which("inkscape")
                    if not binary:
                        raise OSError("Executable unavailable")
                    for output in (pdf, png):
                        args = [
                            binary,
                            str(svg_path.resolve()),
                            f"--export-filename={output}",
                            f"--export-dpi={dpi}",
                        ]
                        proc = subprocess.run(args, capture_output=True, text=True, timeout=55)
                        if proc.returncode:
                            raise ValueError(proc.stderr.strip()[:300] or f"Exit {proc.returncode}")
                elif backend == "cairosvg":
                    import cairosvg

                    cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf))
                    cairosvg.svg2png(url=str(svg_path), write_to=str(png), scale=dpi / 96)
                else:
                    import fitz

                    with fitz.open(stream=mupdf_preview(svg_path), filetype="svg") as source:
                        pdf.write_bytes(source.convert_to_pdf())
                    with fitz.open(pdf) as document:
                        page = document[0]
                        if page.rect.width * page.rect.height * (dpi / 72) ** 2 > 64000000:
                            raise ValueError(
                                "Requested preview exceeds the 64 megapixel rendering budget."
                            )
                        page.get_pixmap(dpi=dpi, alpha=False).save(png)
                try:
                    import fitz
                except ImportError:
                    from pypdf import PdfReader

                    reader = PdfReader(str(pdf))
                    if len(reader.pages) != 1:
                        raise ValueError("Expected a single-page PDF.")
                    box = reader.pages[0].mediabox
                    page_size = [float(box.width), float(box.height)]
                else:
                    with fitz.open(pdf) as document:
                        if len(document) != 1:
                            raise ValueError("Expected a single-page PDF.")
                        box = document[0].rect
                        page_size = [box.width, box.height]
                with Image.open(png) as im:
                    if im.format != "PNG":
                        raise ValueError("Renderer returned a non-PNG image.")
                    im.verify()
                with Image.open(png) as im:
                    im.load()
                    pixels = list(im.size)
                    found_dpi = im.info.get("dpi")
                    if found_dpi is None or any(abs(v - dpi) > 0.5 for v in found_dpi):
                        im.save(Path(temp) / "density.png", format="PNG", dpi=(dpi, dpi))
                if (Path(temp) / "density.png").exists():
                    (Path(temp) / "density.png").replace(png)
                if min(*page_size, *pixels) <= 0:
                    raise ValueError("Empty PDF page or PNG image.")
                if any(abs(px - pt * dpi / 72) > 2 for px, pt in zip(pixels, page_size)):
                    raise ValueError("PNG dimensions disagree with PDF page size at requested DPI.")
                pdf_path.parent.mkdir(parents=True, exist_ok=True)
                png_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pdf, pdf_path)
                shutil.copyfile(png, png_path)
                return {
                    "status": "rendered",
                    "renderer": backend,
                    "pdf_page_pt": page_size,
                    "png_pixels": pixels,
                    "dpi": dpi,
                    "backend_failures": errors,
                }
        except Exception as error:
            errors.append({"backend": backend, "error": f"{type(error).__name__}: {error}"})
    return {"status": "partial", "renderer": None, "backend_failures": errors}
