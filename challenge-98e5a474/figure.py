"""Draw an authored relationship graph or a source-linked CSV plot."""

import argparse
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.path import Path as DrawPath

from _common import read_json, write_json

ARROWS = {
    "flow": "-|>",
    "activation": "-|>",
    "inhibition": "-[",
    "association": "-",
    "transport": "->",
}


class Diagram:
    def __init__(self, axes):
        self.axes = axes
        self.sources = {}
        self.nodes = {}

    def bind(self, artist, entity):
        identifier = entity["id"]
        if identifier in self.sources or not entity["source"]:
            raise ValueError(f"Duplicate ID or absent source for {identifier}")
        self.sources[identifier] = entity["source"]
        artist.set_gid(identifier)

    def draw_node(self, node):
        x, y = node["xy"]
        width, height = node.get("wh", (0.22, 0.13))
        left, bottom = x - width / 2, y - height / 2
        if not (0 < width <= 1 and 0 < height <= 1
                and width / 2 <= x <= 1 - width / 2 and height / 2 <= y <= 1 - height / 2):
            raise ValueError(f"Node outside the normalized page: {node['id']}")
        frame = FancyBboxPatch(
            (left, bottom), width, height, boxstyle="round,pad=0.006",
            facecolor=node.get("fill", "#e7f1f3"), edgecolor="#245066", zorder=3,
        )
        self.bind(frame, node)
        self.axes.add_patch(frame)
        self.nodes[node["id"]] = frame, (x, y)
        name = self.axes.text(
            x, y, node["label"], ha="center", va="center",
            fontsize=node.get("fontsize", 11), zorder=4,
        )
        name.set_gid(node["id"] + "-label")

    def draw_edge(self, edge):
        source, start = self.nodes[edge["from"]]
        destination, end = self.nodes[edge["to"]]
        sx, sy = start
        ex, ey = end
        options = dict(
            arrowstyle=ARROWS[edge["type"]], mutation_scale=13,
            linestyle="--" if edge.get("uncertain") else "-", color="#364952", zorder=2,
        )
        if "return_y" in edge:
            lane = edge["return_y"]
            shift = 0.035 if start == end else 0
            route = [
                (sx - shift, sy + source.get_height() / 2),
                (sx - shift, lane),
                (ex + shift, lane),
                (ex + shift, ey + destination.get_height() / 2),
            ]
            arrow = FancyArrowPatch(path=DrawPath(route), **options)
        else:
            arrow = FancyArrowPatch(
                start, end, patchA=source, patchB=destination,
                connectionstyle=f"arc3,rad={edge.get('bend', 0)}", **options,
            )
        self.bind(arrow, edge)
        self.axes.add_patch(arrow)
        if edge.get("label"):
            default_label = ((sx + ex) / 2, edge.get("return_y", (sy + ey) / 2))
            label = self.axes.annotate(
                edge["label"], edge.get("label_xy", default_label),
                xytext=(0, 3), textcoords="offset points", ha="center",
                fontsize=8, bbox={"fc": "white", "ec": "none", "pad": 1},
            )
            label.set_gid(edge["id"] + "-label")

    def draw_graph(self, spec):
        self.axes.set(xlim=(0, 1), ylim=(0, 1))
        self.axes.set_axis_off()
        for node in spec["nodes"]:
            self.draw_node(node)
        for edge in spec["edges"]:
            self.draw_edge(edge)

    def draw_series(self, spec, root):
        for entry in spec["series"]:
            with (root / entry["csv"]).open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            columns = [
                [float(row[entry[key]]) for row in rows]
                for key in ("x", "y")
            ]
            x, y = columns
            if not rows or not all(math.isfinite(value) for col in columns for value in col):
                raise ValueError(f"Missing or invalid data in {entry['id']}")
            kind = entry.get("kind", "scatter")
            if kind == "scatter":
                artist = self.axes.scatter(x, y, label=entry["label"])
            elif kind == "line":
                artist = self.axes.plot(x, y, marker="o", label=entry["label"])[0]
            else:
                raise ValueError(f"Unsupported series kind {kind!r}")
            self.bind(artist, entry)
            if entry.get("error"):
                error = [float(row[entry["error"]]) for row in rows]
                if not all(math.isfinite(value) and value >= 0 for value in error):
                    raise ValueError("Uncertainty measurements must be finite and nonnegative")
                self.axes.errorbar(x, y, yerr=error, fmt="none", ecolor="0.3", capsize=3)
        self.axes.set(xlabel=spec["xlabel"], ylabel=spec["ylabel"])
        self.axes.legend()


def render(spec_path, output):
    spec = read_json(spec_path)
    output.mkdir(parents=True, exist_ok=True)
    settings = {
        "svg.fonttype": "none", "pdf.fonttype": 42,
        "font.family": spec.get("font", "DejaVu Sans"),
    }
    with plt.rc_context(settings):
        figure, axes = plt.subplots(figsize=spec.get("size", (9, 5)), layout="constrained")
        try:
            drawing = Diagram(axes)
            if "series" in spec:
                drawing.draw_series(spec, spec_path.parent)
            else:
                drawing.draw_graph(spec)
            axes.set_title(spec.get("title", ""))
            if spec.get("legend"):
                figure.text(0.02, 0.01, spec["legend"], fontsize=9)
            for kind in ("svg", "pdf", "png"):
                figure.savefig(output / f"figure.{kind}", dpi=spec.get("dpi", 220))
            write_json(output / "evidence.json", drawing.sources)
        finally:
            plt.close(figure)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("spec", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    render(args.spec, args.out)


if __name__ == "__main__":
    main()
