"""Check routed artwork in SVG user coordinates against its source graph."""

import math
import re
from xml.etree import ElementTree as ET

from artwork import COLORS, advance


EPS = 0.05  # SVG user units, allowing serialization rounding
DIRECTED = {"activation", "transport", "signal", "dependency", "sequence"}


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _coords(element, keys):
    values = tuple(float(element.attrib[key]) for key in keys)
    if not all(math.isfinite(v) for v in values):
        raise ValueError("non-finite SVG coordinate")
    return values


def _points(element):
    parts = re.split(r"[\s,]+", element.attrib["points"].strip())
    values = [float(v) for v in parts]
    if len(values) % 2 or not all(math.isfinite(v) for v in values):
        raise ValueError("invalid SVG points")
    return list(zip(values[::2], values[1::2]))


def _inside(point, box):
    x, y, w, h = box
    return x-EPS <= point[0] <= x+w+EPS and y-EPS <= point[1] <= y+h+EPS


def _text_bounds(item):
    x, y, size = _coords(item, ("x", "y", "font-size"))
    if size <= 0:
        raise ValueError("nonpositive text size")
    width = sum(advance(ch) for ch in "".join(item.itertext())) * size
    factor = {"start": 0, "middle": 0.5, "end": 1}[item.get("text-anchor", "start")]
    return ((x-factor*width, y-size*.8), (x+(1-factor)*width, y+size*.2))


def _audit_canvas(root, errors):
    # The authored SVG uses plain presentation attributes in root coordinates.
    # Arbitrary CSS, clipping and transformations require a viewer's computed scene.
    try:
        frame = tuple(float(v) for v in re.split(r"[\s,]+", root.attrib["viewBox"].strip()))
        if len(frame) != 4 or not all(map(math.isfinite, frame)) or min(frame[2:]) <= 0:
            raise ValueError("invalid viewBox")
        if min(_coords(root, ("width", "height"))) <= 0:
            raise ValueError("invalid viewport")
    except (KeyError, ValueError) as exc:
        errors.append(f"invalid SVG viewport: {exc}")
        return
    for item in root.iter():
        tag = _tag(item)
        key = item.get("id", tag)
        if tag in {"style", "use", "svg"} and item is not root or any(
            item.get(name) for name in ("style", "class", "transform", "clip-path", "mask", "filter")
        ):
            errors.append(f"{key}: CSS or nonlocal display geometry requires visual review")
        if item.get("display") == "none" or item.get("visibility") in {"hidden", "collapse"}:
            errors.append(f"{key}: hidden artwork")
        try:
            for prop in ("opacity", "fill-opacity", "stroke-opacity"):
                if prop in item.attrib and float(item.get(prop).rstrip("%")) <= 0:
                    errors.append(f"{key}: invisible artwork via {prop}")
            if tag == "rect":
                x, y, w, h = _coords(item, ("x", "y", "width", "height"))
                points = [(x, y), (x+w, y+h)]
            elif tag in {"polyline", "polygon"}:
                points = _points(item)
            elif tag == "line":
                x1, y1, x2, y2 = _coords(item, ("x1", "y1", "x2", "y2"))
                points = [(x1, y1), (x2, y2)]
            elif tag == "text":
                points = _text_bounds(item)
            else:
                continue
            if any(not _inside(p, frame) for p in points):
                errors.append(f"{key}: visible geometry extends outside viewBox")
        except (KeyError, ValueError) as exc:
            errors.append(f"{key}: unsupported display geometry: {exc}")


def _legend_entry(number, model_edge, labels, ids, parents, edge_line, issues):
    kind = model_edge["kind"]
    legend = ids.get("legend")
    row = ids.get(f"legend-{number}")
    if (row is None or legend is None or parents.get(row) is not legend or
            row.get("data-source") != model_edge["source"] or row.get("data-kind") != kind):
        issues.append("missing or mismatched relation legend")
        return
    symbol = "→" if kind in DIRECTED else ("⊣" if kind == "inhibition" else "—")
    caption = f"{number}.{labels[model_edge['from']]}{symbol}{labels[model_edge['to']]}·{kind}"
    if model_edge.get("label"):
        caption += "·" + str(model_edge["label"])
    visible = "".join("".join(t.itertext()) for t in row if _tag(t) == "text")
    if "".join(visible.split()) != "".join(caption.split()):
        issues.append("visible legend caption differs from the model")
    samples = [el for el in row if _tag(el) == "line" and el.get("id") is None]
    if len(samples) != 1:
        issues.append("expected one legend line sample")
        return
    sample = samples[0]
    color = COLORS.get(kind, "#5f6972")
    dash = "5 4" if kind in {"association", "hypothesis"} else None
    if any(line.get("stroke") != color or line.get("stroke-dasharray") != dash
           for line in (sample, edge_line)):
        issues.append("line or legend color/dash differs from relation kind")
    head = ids.get(f"legend-head-{number}")
    if head is not None and parents.get(head) is not row:
        issues.append("legend marker is outside its row")
    try:
        start = _coords(sample, ("x1", "y1"))
        end = _coords(sample, ("x2", "y2"))
        _check_head(head, kind, (start, end), issues)
        for marker in (head, ids.get(f"head-{number}")):
            if marker is not None and marker.get("stroke" if kind == "inhibition" else "fill") != color:
                issues.append("marker color differs from relation kind")
    except (KeyError, ValueError) as exc:
        issues.append(f"invalid legend geometry: {exc}")


def _rim_gap(point, box):
    x, y = point
    left, top, width, height = box
    right, bottom = left + width, top + height
    dx = max(left - x, 0, x - right)
    dy = max(top - y, 0, y - bottom)
    if dx or dy:
        return math.hypot(dx, dy)
    return min(x - left, right - x, y - top, bottom - y)


def _crosses_interior(first, last, box):
    # Clip a segment against the open interior of the rectangle. Edges that
    # simply touch the perimeter or terminate at a port remain valid.
    left, top, width, height = box
    lo, hi = 0.0, 1.0
    for a, b, low, high in zip(first, last, (left+EPS, top+EPS),
                               (left+width-EPS, top+height-EPS)):
        if low >= high:
            return False
        delta = b - a
        if abs(delta) < 1e-10:
            if not low < a < high:
                return False
            continue
        start, end = sorted(((low-a)/delta, (high-a)/delta))
        lo, hi = max(lo, start), min(hi, end)
    return hi - lo > 1e-9


def _check_head(element, kind, line, issues):
    if kind not in DIRECTED | {"inhibition"}:
        if element is not None:
            issues.append("unexpected direction marker")
        return
    if element is None:
        issues.append("missing direction marker")
        return
    start, tip = line[-2:]
    dx, dy = tip[0]-start[0], tip[1]-start[1]
    length = math.hypot(dx, dy)
    if length <= EPS:
        issues.append("no terminal direction")
        return
    ux, uy = dx / length, dy / length
    if kind == "inhibition":
        if _tag(element) != "line":
            issues.append("inhibition requires a terminal bar")
            return
        x1, y1, x2, y2 = _coords(element, ("x1", "y1", "x2", "y2"))
        if (math.dist(tip, ((x1+x2)/2, (y1+y2)/2)) > EPS or
                math.hypot(x2-x1, y2-y1) <= EPS or abs((x2-x1)*ux+(y2-y1)*uy) > EPS):
            issues.append("misplaced or rotated inhibition bar")
        return
    if _tag(element) != "polygon":
        issues.append("directed edge requires an arrow polygon")
        return
    points = _points(element)
    if len(points) != 3 or math.dist(points[0], tip) > EPS:
        issues.append("arrow tip does not match target")
        return
    offsets = [(x-tip[0], y-tip[1]) for x, y in points[1:]]
    behind = [x*ux+y*uy for x, y in offsets]
    across = [x*uy-y*ux for x, y in offsets]
    if max(behind) >= -EPS or min(across) >= -EPS or max(across) <= EPS:
        issues.append("arrow base does not straddle the incoming segment behind the tip")


def audit_svg(svg_bytes, model, boxes, paths):
    """Return human-readable defects and endpoint measurements of the delivered SVG."""
    errors, measurements = [], []
    report = {"issues": errors, "edge_measurements": measurements}
    try:
        root = ET.fromstring(svg_bytes)
    except (ET.ParseError, ValueError) as exc:
        errors.append(f"unreadable SVG: {exc}")
        return report
    if _tag(root) != "svg":
        errors.append("document root must be SVG")
        return report
    _audit_canvas(root, errors)
    ids = {}
    parents = {child: parent for parent in root.iter() for child in parent}
    for item in root.iter():
        key = item.get("id")
        if key:
            if key in ids:
                errors.append(f"duplicate SVG id: {key}")
            ids[key] = item
    for prefix, count in (("node", len(model["nodes"])), ("edge", len(model.get("edges", []))),
                          ("legend", len(model.get("edges", [])))):
        actual = {key for key in ids if re.fullmatch(prefix + r"-\d+", key)}
        expected = {f"{prefix}-{i}" for i in range(1, count + 1)}
        report[prefix + "_count"] = len(actual)
        if actual != expected:
            errors.append(f"{prefix} groups differ from the source model")

    def verify_location(item, group, child_id, issues):
        parent = item
        attached = False
        while parent is not None:
            attached |= parent is group
            if parent.get("transform"):
                issues.append(f"{child_id} has transformed coordinates")
            if parent.get("display") == "none" or parent.get("visibility") in {"hidden", "collapse"}:
                issues.append(f"{child_id} is hidden")
            parent = parents.get(parent)
        if not attached:
            issues.append(f"{child_id} outside its source group")

    actual_boxes = {}
    for number, record in enumerate(model["nodes"], 1):
        node_id = record["id"]
        group = ids.get(f"node-{number}")
        rect = ids.get(f"box-{number}")
        if group is None or _tag(group) != "g" or group.get("data-source") != str(record["source"]):
            errors.append(f"node {node_id}: missing source group or incorrect source")
        if rect is None or _tag(rect) != "rect":
            errors.append(f"node {node_id}: missing rectangle")
            continue
        verify_location(rect, group, f"box-{number}", errors)
        try:
            bounds = _coords(rect, ("x", "y", "width", "height"))
        except (KeyError, ValueError) as exc:
            errors.append(f"node {node_id}: invalid rectangle: {exc}")
            continue
        if min(bounds[2:]) <= 0 or max(abs(a-b) for a,b in zip(bounds, boxes[node_id])) > EPS:
            errors.append(f"node {node_id}: actual bounds differ from layout")
        actual_boxes[node_id] = bounds
        if group is not None and group.get("data-id") != str(node_id):
            errors.append(f"node {node_id}: group identifies a different model node")
        label_group = ids.get(f"label-{number}")
        if label_group is None:
            errors.append(f"node {node_id}: editable label group missing")
        else:
            verify_location(label_group, group, f"label-{number}", errors)
            drawn = "".join("".join(e.itertext()) for e in label_group.iter() if _tag(e) == "text")
            if "".join(drawn.split()) != "".join(str(record["label"]).split()):
                errors.append(f"node {node_id}: visible label differs from the source")
            for el in label_group.iter():
                if _tag(el) == "text":
                    try:
                        if any(not _inside(p, bounds) for p in _text_bounds(el)):
                            errors.append(f"node {node_id}: visible label outside its rectangle")
                    except (KeyError, ValueError) as exc:
                        errors.append(f"node {node_id}: invalid label geometry: {exc}")

    labels = {row["id"]: row["label"] for row in model["nodes"]}
    for number, record in enumerate(model.get("edges", []), 1):
        line_id = f"line-{number}"
        child = ids.get(line_id)
        group = ids.get(f"edge-{number}")
        head = ids.get(f"head-{number}")
        issues = []
        row = {"edge": number, "from": record["from"], "to": record["to"],
               "kind": record["kind"], "source": group.get("data-source") if group is not None else None}
        measurements.append(row)
        if group is None or _tag(group) != "g" or row["source"] != str(record["source"]):
            issues.append("missing source group or incorrect source")
        if group is not None and any(group.get("data-" + key) != str(record[key])
                                     for key in ("from", "to", "kind")):
            issues.append("endpoint or kind declaration differs from the model")
        if child is None or _tag(child) != "polyline":
            errors.extend(f"edge {number}: {msg}" for msg in [*issues, "missing route polyline"])
            continue
        verify_location(child, group, line_id, issues)
        _legend_entry(number, record, labels, ids, parents, child, issues)
        if any(child.get(key) not in (None, "none") for key in ("marker-start", "marker-mid", "marker-end")):
            issues.append("unexpected extra path marker")
        if head is not None:
            verify_location(head, group, f"head-{number}", issues)
        try:
            line = _points(child)
            if len(line) < 2:
                raise ValueError("route needs two or more points")
            expected = paths[number-1]
            if len(expected) != len(line) or any(math.dist(a,b) > EPS for a,b in zip(line, expected)):
                issues.append("delivered path differs from route plan")
            row.update(start=list(line[0]), end=list(line[-1]))
            for side, point, target in (("from",line[0],record["from"]), ("to",line[-1],record["to"])):
                if target in actual_boxes:
                    gap = _rim_gap(point, actual_boxes[target])
                    row[side+"_endpoint_error"] = round(gap, 5)
                    if gap > EPS:
                        issues.append(f"{side} endpoint detached from {target}")
            if record["from"] == record["to"] and math.dist(line[0], line[-1]) <= EPS:
                issues.append("self loop needs distinct ports")
            for segment, (a,b) in enumerate(zip(line, line[1:]),1):
                if math.dist(a,b) <= EPS or min(abs(a[0]-b[0]), abs(a[1]-b[1])) > EPS:
                    issues.append(f"segment {segment} is zero length or non-orthogonal")
                for node_id, bounds in actual_boxes.items():
                    if _crosses_interior(a,b,bounds):
                        issues.append(f"segment {segment} enters node {node_id}")
            _check_head(head, record["kind"], line, issues)
        except (KeyError, ValueError, IndexError, TypeError) as exc:
            issues.append(f"invalid route geometry: {exc}")
        errors.extend(f"edge {number}: {msg}" for msg in issues)
    return report
