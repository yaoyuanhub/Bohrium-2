"""Measure SVG connector direction and endpoint distance in viewBox units."""

import argparse
from math import isfinite
from pathlib import Path

from _browser import data_uri, offline_page
from _common import parse_svg, read_json, write_json

BROWSER_CHECK = r"""
items => {
    const inverseRoot = document.documentElement.getScreenCTM().inverse();
    function unique(id) {
        const nodes = document.querySelectorAll("#" + CSS.escape(id));
        if (nodes.length !== 1) throw Error("Expected a single element for " + id);
        return nodes[0];
    }
    function toCanvas(element, x, y) {
        const matrix = inverseRoot.multiply(element.getScreenCTM());
        const point = new DOMPoint(x, y).matrixTransform(matrix);
        if (!Number.isFinite(point.x) || !Number.isFinite(point.y))
            throw Error("Nonfinite geometry");
        return [point.x, point.y];
    }
    function expected(port) {
        const object = unique(port.id);
        const bounds = object.getBBox();
        if (!bounds.width || !bounds.height) throw Error("Degenerate port: " + port.id);
        return toCanvas(object,
            bounds.x + bounds.width * port.anchor[0],
            bounds.y + bounds.height * port.anchor[1]);
    }
    function end(line, length) {
        const point = line.getPointAtLength(length);
        return toCanvas(line, point.x, point.y);
    }
    return items.map(item => {
        const line = unique(item.id);
        const length = line.getTotalLength();
        if (length <= 0) throw Error("Connector has no measurable length: " + item.id);
        const style = window.getComputedStyle(line);
        const atStart = style.markerStart !== "none";
        const atEnd = style.markerEnd !== "none";
        const ends = [end(line, 0), end(line, length)];
        const row = {
            id: item.id, source: item.source, from: item.from, to: item.to,
            ends, distances: null, marker: null, issues: []
        };
        if (atStart === atEnd) {
            row.issues.push("expected exactly one arrow marker");
            return row;
        }

        const declaration = atStart ? style.markerStart : style.markerEnd;
        const match = /^url\(["']?(.*?)["']?\)$/.exec(declaration);
        if (match) row.marker = decodeURIComponent(new URL(match[1], document.baseURI).hash.slice(1));
        if (!row.marker || unique(row.marker).localName !== "marker" || row.marker !== item.marker)
            row.issues.push("marker differs from verified source legend");
        if (atStart) row.ends.reverse();
        const ports = [expected(item.from), expected(item.to)];
        row.distances = row.ends.map(([x, y], i) => Math.hypot(x - ports[i][0], y - ports[i][1]));
        if (row.distances.some(distance => distance > item.tolerance))
            row.issues.push("connector does not land on the declared ports in the declared direction");
        return row;
    });
}
"""


def audit(svg, plan):
    parse_svg(svg)
    if not plan or len({edge["id"] for edge in plan}) != len(plan):
        raise ValueError("Use distinct, nonempty connector entries")
    for edge in plan:
        if not edge.get("source") or not isfinite(edge["tolerance"]) or edge["tolerance"] < 0:
            raise ValueError("Specify a source and a finite nonnegative tolerance")
        for name in ("from", "to"):
            anchor = edge[name]["anchor"]
            if len(anchor) != 2 or not all(0 <= position <= 1 for position in anchor):
                raise ValueError("Anchor coordinates must be fractions of the local bounding box")
    with offline_page() as page:
        page.goto(data_uri(svg), wait_until="load")
        return page.evaluate(BROWSER_CHECK, plan)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("svg", type=Path)
    cli.add_argument("ports", type=Path)
    cli.add_argument("report", type=Path)
    args = cli.parse_args()
    rows = audit(args.svg, read_json(args.ports))
    write_json(args.report, rows)
    if any(row["issues"] for row in rows):
        raise SystemExit("One or more connectors disagree with the expected ports")


if __name__ == "__main__":
    main()
