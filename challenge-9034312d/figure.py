"""Build and verify source-linked editable relationship diagrams."""

import argparse
from collections import deque
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unicodedata
from xml.etree import ElementTree as ET

from artwork import make_svg, export_previews
from readback import audit_svg
from routing import layout, route_edges


def reachable(origin, neighbors):
    visited = {origin}
    todo = [origin]
    while todo:
        next_nodes = set(neighbors[todo.pop()]) - visited
        visited.update(next_nodes)
        todo.extend(next_nodes)
    return visited


def layers(nodes, edges):
    """Find mutual reachability classes and rank their directed acyclic graph."""
    keys = list(nodes)
    forward = {key: set() for key in keys}
    backward = {key: set() for key in keys}
    for edge in edges:
        start, end = edge["from"], edge["to"]
        forward[start].add(end)
        backward[end].add(start)

    membership = {}
    component_count = 0
    for key in keys:
        if key not in membership:
            equivalent = reachable(key, forward) & reachable(key, backward)
            membership.update(dict.fromkeys(equivalent, component_count))
            component_count += 1

    children = [set() for _ in range(component_count)]
    indegree = [0] * component_count
    for edge in edges:
        origin, end = membership[edge["from"]], membership[edge["to"]]
        if origin != end and end not in children[origin]:
            children[origin].add(end)
            indegree[end] += 1

    depth = [0] * component_count
    ready = deque(index for index, count in enumerate(indegree) if count == 0)
    while ready:
        origin = ready.popleft()
        for target in children[origin]:
            depth[target] = max(depth[target], depth[origin] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    return {key: depth[membership[key]] for key in keys}


DIRECTED = {"activation", "inhibition", "transport", "signal", "dependency", "sequence"}
SIDES = {"top", "bottom", "left", "right"}
MANAGED = ("figure-model.json", "figure.svg", "figure.pdf", "figure.png", "figure-audit.json")


def validate(model):
    if not isinstance(model, dict):
        raise ValueError("The figure model must be a JSON object.")
    check_xml_fields(model, ("title",), "model")
    nodes, edges = model.get("nodes"), model.get("edges", [])
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 36:
        raise ValueError("Supply 1 to 36 sourced nodes per panel.")
    if not isinstance(edges, list):
        raise ValueError("edges must be a list.")
    by_id = {}
    for i, row in enumerate(nodes):
        require_text(row, ("id", "label", "source"), f"nodes[{i}]")
        check_xml_fields(row, ("id", "label", "source", "group"), f"nodes[{i}]")
        if row["id"] in by_id:
            raise ValueError(f"Duplicate node id: {row['id']}")
        by_id[row["id"]] = row
    for i, edge in enumerate(edges):
        require_text(edge, ("from", "to", "kind", "source"), f"edges[{i}]")
        check_xml_fields(edge, ("from", "to", "kind", "source", "label"), f"edges[{i}]")
        if edge["from"] not in by_id or edge["to"] not in by_id:
            raise ValueError(f"Unknown endpoint in edges[{i}].")
        for field in ("from_side", "to_side"):
            if field in edge and edge[field] not in SIDES:
                raise ValueError(f"Invalid {field} in edges[{i}].")
    return by_id


def check_xml_fields(row, keys, where):
    for key in keys:
        for ch in str(row.get(key, "")):
            cp = ord(ch)
            if ch not in "\t\r\n" and not (0x20 <= cp <= 0xd7ff or 0xe000 <= cp <= 0xfffd or 0x10000 <= cp <= 0x10ffff):
                raise ValueError(f"{where}.{key} contains XML-incompatible U+{cp:04X}. Replace it with printable text.")


def require_text(row, keys, where):
    for key in keys:
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where} needs a nonempty string for {key}.")


def cells(text):
    return sum(0 if unicodedata.combining(ch) else
               2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1 for ch in text)


def label_lines(label, limit=24):
    lines = []
    for paragraph in label.splitlines():
        current = ""
        for ch in paragraph:
            if cells(current + ch) > limit:
                prefix, gap, suffix = current.rpartition(" ")
                if gap and prefix and not ch.isspace():
                    lines.append(prefix.rstrip())
                    current = suffix
                else:
                    lines.append(current.rstrip())
                    current = ""
            current = (current + ch) if current or not ch.isspace() else ""
        if current:
            lines.append(current.rstrip())
    return lines or [""]


def prepare(model):
    nodes = validate(model)
    edges = model.get("edges", [])
    ranked = layers(nodes, [e for e in edges if e["kind"] in DIRECTED])
    labels = {key: label_lines(row["label"]) for key, row in nodes.items()}
    sizes = {}
    for key, rows in labels.items():
        longest = max(cells(row) for row in rows)
        group_height = 18 if nodes[key].get("group") else 0
        sizes[key] = (max(132, longest * 10 + 36),
                      max(72, len(rows) * 23 + 32 + group_height))
    boxes = layout(nodes, edges, ranked, sizes)
    return boxes, route_edges(boxes, edges), labels


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def publish(staged, destination):
    # Serialize publication of this figure family, keeping unrelated case files intact.
    lock = destination / ".figure-publishing"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError("Another publication is active; use a separate output directory.") from exc
    backup = staged / "previous"
    moved, installed = [], []
    try:
        backup.mkdir()
        for name in MANAGED:
            target = destination / name
            if target.exists() and not target.is_file():
                raise ValueError(f"Output is not a regular file: {name}")
        for name in MANAGED:
            target = destination / name
            if target.exists():
                os.replace(target, backup / name)
                moved.append(name)
            if (staged / name).is_file():
                os.replace(staged / name, target)
                installed.append(name)
    except Exception:
        for name in reversed(installed):
            (destination / name).unlink()
        for name in reversed(moved):
            os.replace(backup / name, destination / name)
        raise
    finally:
        lock.rmdir()


def draw(model, destination, *, model_bytes=None):
    boxes, paths, labels = prepare(model)
    edges = model.get("edges", [])
    svg, drawing = make_svg(model, boxes, paths, labels)
    try:
        ET.fromstring(svg)
    except ET.ParseError as exc:
        raise ValueError(f"Could not create a readable editable SVG: {exc}") from exc
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    raw = model_bytes if model_bytes is not None else json.dumps(model, ensure_ascii=False).encode("utf-8")
    with TemporaryDirectory(prefix=".figure-", dir=destination) as tmp:
        staged = Path(tmp)
        (staged / "figure-model.json").write_bytes(raw)
        svg_file = staged / "figure.svg"
        svg_file.write_bytes(svg)
        readback = audit_svg(svg_file.read_bytes(), model, boxes, paths)
        previews = export_previews(svg_file, staged / "figure.pdf", staged / "figure.png", dpi=240)
        report = {
            "status": "rendered" if not readback["issues"] and previews["status"] == "rendered" else "partial",
            "nodes": len(boxes), "edges": len(edges),
            "model_sha256": sha256(raw).hexdigest(),
            "positions": {key: box[:2] for key, box in boxes.items()}, "boxes": boxes,
            "legend": "; ".join(f"{i}. {e['kind']}" + (f" ({e['label']})" if e.get("label") else "")
                                for i, e in enumerate(edges, 1)),
            "source_locators": {n["id"]: n["source"] for n in model["nodes"]},
            "relations": [{"svg_id": f"edge-{i}", **{k: e[k] for k in ("from", "to", "kind", "source")},
                           "points": path} for i, (e, path) in enumerate(zip(edges, paths), 1)],
            "drawing": drawing, "readback": readback, "exports": previews,
            "artifact_sha256": {p.name: sha256(p.read_bytes()).hexdigest() for p in staged.iterdir() if p.is_file()},
        }
        write_json(staged / "figure-audit.json", report)
        publish(staged, destination)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--audit-svg", type=Path, help="compare an exported SVG from this renderer with its model")
    args = parser.parse_args()
    try:
        raw = args.model.read_bytes()
        model = json.loads(raw.decode("utf-8-sig"))
        if args.audit_svg:
            boxes, paths, _ = prepare(model)
            report = audit_svg(args.audit_svg.read_bytes(), model, boxes, paths)
            args.output.mkdir(parents=True, exist_ok=True)
            write_json(args.output / "readback.json", report)
            print(json.dumps({"issues": report["issues"]}, ensure_ascii=True))
            return int(bool(report["issues"]))
        report = draw(model, args.output, model_bytes=raw)
        print(json.dumps({"status": report["status"], "nodes": report["nodes"],
                          "edges": report["edges"], "issues": report["readback"]["issues"],
                          "audit": str(args.output / "figure-audit.json")}, ensure_ascii=True))
        return int(report["status"] != "rendered")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f"figure.py: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())


