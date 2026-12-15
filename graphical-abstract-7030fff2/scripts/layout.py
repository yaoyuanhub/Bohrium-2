from common import *


def length(s, z):
    return z * sum(
        1.02
        if "\u4e00" <= c <= "\u9fff"
        else 0.8
        if c in "MW@#%&"
        else 0.34
        if c in "ijlI1 .,:;!'|()"
        else 0.58
        for c in s
    )


def wrap(s, w, z):
    out = []
    for t in str(s or "").splitlines():
        sep = "" if " " not in t and re.search("[一-鿿]", t) else " "
        line = ""
        for k in t if not sep else t.split():
            cand = line + sep + k if line else k
            if line and length(cand, z) > w:
                out.append(line)
                line = k
            else:
                line = cand
        out.append(line)
    return out


def layout(d, F, S):
    ps, ns, es, bs = lists(d)
    mode = d.get("layout", "four_stage")
    canvas = d.get("canvas", {})
    panels = {}
    nodes = {}
    bars = {}
    start = 74 if d.get("subtitle") else 54 if d.get("title") else 28
    gap = d.get("h_gap", 36)
    vg = d.get("v_gap", 28)

    def size(n, w):
        if "_mark" in n:
            u, v, k, shape, fill, text, t, f = n["_mark"]
            return max(u, length(text, 8.5) + 6), (max(v, 50.4) + 30 if k == "length" else v + 14)
        w = n.get("width", w)
        a = wrap(n.get("label"), max(84, w - 20), F)
        b = wrap(n.get("sublabel"), max(84, w - 20), S)
        n["_lines"] = a, b
        h = n.get("height", max(44, 16 + len(a) * 1.3 * F + (4 + len(b) * 1.25 * S if b else 0)))
        if n.get("entity_type") == "cylinder":
            h = max(h, 54)
        return w, h

    def height(b):
        return (20 if b.get("title") else 6) + 26 * len(b["items"]) + 16

    def members(p):
        return sorted(
            [x for x in ns if (owner(x) or ps[0]["id"]) == p["id"]],
            key=lambda x: (x.get("rank", 999), x["id"]),
        ), [b for b in bs if b.get("panel") == p["id"]]

    for j, b in enumerate(bs, 1):
        b.setdefault("id", f"b{j}")
    if ps and mode in ("three_stage", "four_stage"):
        w = d.get("panel_width", 220 if len(ps) <= 3 else 196)
        H = 190
        for i, p in enumerate(ps):
            x = 34 + i * (w + gap)
            y = start + 48
            nn, bb = members(p)
            for n in nn:
                u, v = size(n, w - 28)
                nodes[n["id"]] = (x + (w - u) / 2, y, u, v)
                y += v + vg
            for b in bb:
                bars[b["id"]] = (x + 14, y, w - 28, height(b))
                y += height(b) + 12
            H = max(H, y - start + (0 if nn or bb else 60) + (38 if p.get("takeaway") else 6))
            panels[p["id"]] = (x, start, w, H)
        panels = {k: (x, y, w, H) for k, (x, y, w, _) in panels.items()}
    elif ps and mode == "compartment":
        rows = []
        w = 800
        g = d.get("inner_h_gap", 96)
        y = start
        for p in ps:
            nn, bb = members(p)
            sizes = [size(n, 160) for n in nn]
            tw = sum(a for a, b in sizes) + g * max(0, len(nn) - 1)
            w = max(w, tw + 56)
            rows.append((p, nn, bb, sizes, tw))
        for p, nn, bb, sizes, tw in rows:
            mh = max((v for u, v in sizes), default=48)
            h = 60 + mh + sum(height(b) + 10 for b in bb) + (26 if p.get("takeaway") else 0)
            panels[p["id"]] = (34, y, w, h)
            x = 34 + (w - tw) / 2
            for n, (u, v) in zip(nn, sizes):
                nodes[n["id"]] = (x, y + 40 + (mh - v) / 2, u, v)
                x += u + g
            t = y + 40 + mh + 12
            for b in bb:
                bars[b["id"]] = (56, t, w - 44, height(b))
                t += height(b) + 10
            y += h + d.get("panel_gap", 22)
    else:
        cols = d.get("cols", 4)
        nw = d.get("node_width", 168)
        for i, n in enumerate(ns):
            x, y = (
                (n["x"], n["y"])
                if n.get("x") != None and n.get("y") != None
                else (34 + i % cols * (nw + gap), start + i // cols * (76 + vg))
            )
            nodes[n["id"]] = (x, y, *size(n, nw))
    allboxes = [*panels.values(), *nodes.values(), *bars.values()]
    W = max(canvas.get("min_width", 860), max((x + w for x, y, w, h in allboxes), default=800) + 34)
    bottom = max((y + h for x, y, w, h in allboxes), default=300)
    ins = d.get("insets", [])
    ih = 44 + 15.5 * max([1] + [len(i.get("details", [])) for i in ins])
    foot = [o for o in d.get("annotations", []) if not ("x" in o and "y" in o)]
    legend = d.get("legend") or [
        dict(kind="edge", label=r, relation_type=r) for r in uniq(map(rel, es))
    ]
    lh = (36 + 23 * math.ceil(len(legend) / 4)) if legend else 0
    extra = 68 if d.get("data_encoding") else 0
    H = max(
        canvas.get("min_height", 340),
        bottom
        + 28
        + (ih + 16 if ins else 0)
        + (26 if (d.get("scale_bar") or {}).get("label") else 0)
        + (16.5 * len(foot) + 12 if foot else 0)
        + (lh + 16 if lh else 0)
        + extra,
    )
    preset = config(d.get("journal_preset"))
    mm = canvas.get("width_mm") or preset["width"]
    limit = canvas.get("max_height_mm") or preset["max_height"]
    mm = min(mm, limit * W / H)
    hh = round(mm * H / W, 1)
    overlaps = [[i, j] for i, a in nodes.items() for j, b in nodes.items() if i < j and overlap(a, b)]
    return (
        panels,
        nodes,
        bars,
        legend,
        bottom,
        ih,
        lh,
        dict(
            width=W,
            height=H,
            width_mm=round(mm, 1),
            height_mm=hh,
            preset=d.get("journal_preset", "elsevier_ga")
            if d.get("journal_preset") in presets
            else "elsevier_ga",
            mode=mode,
            panels=len(panels),
            nodes=len(nodes),
            bar_groups=len(bars),
            edges=len(es),
            overlaps=overlaps,
            overlap_free=not overlaps,
            node_boxes=nodes,
            panel_boxes=panels,
            bar_boxes=bars,
        ),
    )
