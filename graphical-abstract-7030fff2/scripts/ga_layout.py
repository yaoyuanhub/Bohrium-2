"""Measure and place panels, entities, and data before constructing SVG."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
import math
import re

from ga_common import parts

MARGIN = 34.0
CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff]")


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float
    spec: dict
    title: tuple = ()
    detail: tuple = ()

    @property
    def center(self):
        return self.x + self.w / 2, self.y + self.h / 2

    def overlaps(self, other, padding=0):
        return (self.x < other.x + other.w + padding and other.x < self.x + self.w + padding
                and self.y < other.y + other.h + padding and other.y < self.y + self.h + padding)

    def anchor(self, toward, port, gap):
        cx, cy = self.center
        dx, dy = toward[0] - cx, toward[1] - cy
        half_x, half_y = self.w / 2 + gap, self.h / 2 + gap
        natural = 1 / max(abs(dx) / half_x, abs(dy) / half_y, 1e-9)
        anchors = {"left": (-half_x, 0), "right": (half_x, 0),
                   "top": (0, -half_y), "bottom": (0, half_y)}
        ox, oy = anchors.get(str(port).strip().lower(), (dx * natural, dy * natural))
        return round(cx + ox, 1), round(cy + oy, 1)


def text_width(message, size):
    def weight(character):
        if "\u4e00" <= character <= "\u9fff":
            return 1.02
        if character in "MW@#%&":
            return .8
        return .34 if character in "ijlI1.,;:'|!()[] " else .58
    return sum(weight(ch) * size for ch in message)


def wrap(message, width, size):
    lines = []
    for paragraph in str(message or "").split("\n"):
        paragraph = paragraph.strip()
        split_chars = CJK.search(paragraph) and " " not in paragraph
        join = "" if split_chars else " "
        current = ""
        for unit in (paragraph if split_chars else paragraph.split(" ")):
            candidate = join.join(filter(None, (current, unit))).strip()
            if current and text_width(candidate, size) > width:
                lines.append(current)
                current = unit
            else:
                current = candidate
        if current:
            lines.append(current)
    return tuple(lines)


def measured_entity(node, default_width, size, small):
    width = float(node.get("width") or default_width)
    caption = str(node.get("label") or node["id"])
    title = wrap(caption, max(84, width - 20), size) or (caption,)
    detail = wrap(node.get("sublabel"), max(84, width - 20), small)
    needed = 16 + len(title) * size * 1.3
    if detail:
        needed += 4 + len(detail) * small * 1.25
    if node.get("_gauge"):
        from ga_encoding import measure
        needed=max(44,needed)+measure(node,width,max(44,needed))
    height = float(node.get("height") or max(44, needed))
    if str(node.get("entity_type") or "").lower() == "cylinder":
        height = max(height, 54)
    return Box(0, 0, round(width, 1), round(height, 1), node, title, detail)


def bar_height(group,width):
    from ga_measurements import measure
    return measure(group,width)["height"]


def place(spec, size, small):
    panels, nodes, _ = parts(spec)
    cfg = spec.get("layout") or {}
    mode = str(cfg.get("mode") or "four_stage").lower()
    gap_x, gap_y = float(cfg.get("h_gap", 36)), float(cfg.get("v_gap", 28))
    top = 74.0 if spec.get("subtitle") else 54.0 if spec.get("title") else 28.0
    boards, entity_boxes, bar_boxes = {}, {}, {}
    by_panel, bars = defaultdict(list), defaultdict(list)
    first = panels[0]["id"] if panels else ""
    for node in nodes:
        affiliation = "compartment" if mode == "compartment" else "stage"
        by_panel[node.get("panel") or node.get(affiliation) or first].append(node)
    for i, bar in enumerate(spec.get("embedded_bars") or [], 1):
        bars[bar.get("panel")].append(dict(bar, id=bar.get("id") or f"bars_{i}"))

    staged = mode in {"four_stage", "three_stage"}
    if panels and (staged or mode == "compartment"):
        panel_width = float(cfg.get("panel_width", 220 if len(panels) < 4 else 196))
        node_width = panel_width - 28 if staged else float(cfg.get("node_width", 160))
        measured = {
            p["id"]: [measured_entity(n, node_width, size, small) for n in
                      sorted(by_panel[p["id"]], key=lambda n: (n.get("rank", 999), n["id"]))]
            for p in panels
        }
        if staged:
            heights = []
            for p in panels:
                group = measured[p["id"]]
                charts = bars[p["id"]]
                content = sum(b.h + gap_y for b in group) + sum(bar_height(b,panel_width-28) + 12 for b in charts)
                heights.append(48 + (content if group or charts else 60) + (38 if p.get("takeaway") else 6))
            height = round(max(190, *heights), 1)
            for i, p in enumerate(panels):
                key = p["id"]
                x, y = round(MARGIN + i * (panel_width + gap_x),1), top + 48
                boards[key] = Box(x, top, panel_width, height, p)
                for box in measured[key]:
                    box.x, box.y = round(x + (panel_width - box.w) / 2, 1), round(y, 1)
                    entity_boxes[box.spec["id"]] = box
                    y += box.h + gap_y
                for bar in bars[key]:
                    bar_boxes[bar["id"]] = Box(x + 14, round(y, 1), round(panel_width - 28,1), bar_height(bar,panel_width-28), bar)
                    y += bar_boxes[bar["id"]].h + 12
        else:
            row_gap = float(cfg.get("inner_h_gap", 96))
            row_sizes = {key: sum(b.w for b in group) + row_gap * max(0, len(group) - 1)
                         for key, group in measured.items()}
            panel_width = max(800.0, max(row_sizes.values()) + 56)
            y = top
            for p in panels:
                key = p["id"]
                row = measured[key]
                node_height = max((b.h for b in row), default=48)
                extra = sum(bar_height(b,panel_width-44) + 10 for b in bars[key])
                height = round(60 + node_height + extra + (26 if p.get("takeaway") else 0),1)
                boards[key] = Box(MARGIN, round(y, 1), round(panel_width,1), height, p)
                x = MARGIN + (panel_width - row_sizes[key]) / 2
                for box in row:
                    box.x, box.y = round(x, 1), round(y + 40 + (node_height - box.h) / 2, 1)
                    entity_boxes[box.spec["id"]] = box
                    x += box.w + row_gap
                pos = y + 52 + node_height
                for bar in bars[key]:
                    bar_boxes[bar["id"]] = Box(MARGIN + 22, round(pos, 1), round(panel_width - 44,1), bar_height(bar,panel_width-44), bar)
                    pos += bar_boxes[bar["id"]].h + 10
                y += height + float(cfg.get("panel_gap", 22))
    else:
        columns = max(1, int(cfg.get("cols", 4)))
        width = float(cfg.get("node_width", 168))
        for i, node in enumerate(nodes):
            row, col = divmod(i, columns)
            box = measured_entity(node, width, size, small)
            x, y = node.get("x"), node.get("y")
            if x is None or y is None:
                x, y = MARGIN + col * (width + gap_x), top + row * (76 + gap_y)
            box.x, box.y = round(float(x), 1), round(float(y), 1)
            entity_boxes[node["id"]] = box
        # Free/grid drawings have no panels to host measurements. Reserve a data
        # strip below actual node bounds instead of silently omitting the bars.
        top_data=max((b.y+b.h for b in entity_boxes.values()),default=top)+24
        for i,group in enumerate(spec.get("embedded_bars") or [],1):
            key=group.get("id") or f"bars_{i}"
            bw=float(group.get("width") or 282)
            bh=bar_height(group,bw)
            bar_boxes[key]=Box(MARGIN,top_data,bw,bh,group)
            top_data+=bh+14
    all_boxes = list(boards.values()) + list(entity_boxes.values()) + list(bar_boxes.values())
    right = max((b.x + b.w for b in all_boxes), default=800)
    bottom = max((b.y + b.h for b in all_boxes), default=300)
    overlaps = [{"a": left, "b": right_id} for (left, a), (right_id, b) in combinations(entity_boxes.items(), 2)
                if a.overlaps(b)]
    return mode, boards, entity_boxes, bar_boxes, right, bottom, overlaps


def route(start, finish, bend=0):
    dx, dy = finish[0] - start[0], finish[1] - start[1]
    magnitude = math.hypot(dx, dy) or 1
    normal = (-dy / magnitude, dx / magnitude)
    middle = tuple(round((a + b) / 2 + normal[i] * bend, 1) for i, (a, b) in enumerate(zip(start, finish)))
    tangent = tuple(b - a for a, b in zip(middle, finish)) if bend else (dx, dy)

    def point(t):
        if not bend:
            return start[0] + dx*t, start[1] + dy*t
        return tuple((1-t)**2*a + 2*(1-t)*t*c + t*t*b for a, c, b in zip(start, middle, finish))
    return middle, tangent, normal, point
