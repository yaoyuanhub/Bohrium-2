from common import *


def check(d):
    errors = []
    issues = []
    fields = set()
    for e in d.get("data_encoding", []):
        field = e.get("field")
        fields.add(field)
        if e.get("channel") not in ("length", "area", "brightness", "color"):
            errors.append("unknown channel " + str(field))
        if not all(str(e.get(k) or "").strip() for k in ["field", "unit"]):
            errors.append("empty field/unit " + str(field))
        if e.get("min", 0) >= e.get("max", 1):
            issues.append("invalid range " + str(field))
    n = 0
    for o in lists(d)[1]:
        if "encoding" not in o:
            continue
        n += 1
        enc = o["encoding"]
        if not enc.get("field") or enc["field"] not in fields:
            errors.append("undeclared field " + str(o.get("id")))
        if num(enc.get("value")) == None:
            issues.append("missing value " + str(o.get("id")))
    return dict(
        hard_errors=errors,
        issues=issues,
        counts=dict(declarations=len(d.get("data_encoding", [])), references=n),
    )


def encoding_check(a):
    r = check(js(a.spec))
    r["status"] = "FAIL" if r["hard_errors"] else "PASS_WITH_WARNINGS" if r["issues"] else "PASS"
    return report(a, r, 2 if r["hard_errors"] else 0)


def color(e, t):
    if e["channel"] == "brightness":
        return "#" + ("%02x" % round(255 * (0.92 - 0.78 * t))) * 3
    from matplotlib import colormaps, colors

    return colors.to_hex(colormaps[e.get("palette", "viridis")](float(t)))


def prepare(d):
    ps, ns, es, bs = lists(d)
    for o in ns:
        a = o.get("encoding") or {}
        v = num(a.get("value"))
        if v == None:
            continue
        e = next(x for x in d["data_encoding"] if x["field"] == a["field"])
        lo, hi = e.get("min", 0), e.get("max", 1)
        t = min(1, max(0, (v - lo) / (hi - lo))) if hi > lo else 0.5
        f = 0.55 + 0.85 * t
        k = e["channel"]
        shape = o.get("shape", "rounded")
        w = max(44, 7 * len(o["label"]) + 26)
        h = w if shape == "circle" else 36
        if shape in ["hexagon", "diamond", "hex"]:
            w *= 1.4
        if k == "length":
            h *= f
            shape = "rect"
        elif k == "area":
            w *= math.sqrt(f)
            h *= math.sqrt(f)
        if shape == "ellipse" and k != "length":
            w *= 1.1
            h *= 0.72
        cat = o.get("category") or o.get("entity_type")
        cl = next(
            (
                j.get("color") or j.get("fill")
                for j in d.get("legend", [])
                if cat
                and (j.get("data_category") or j.get("category") or j.get("label")) == cat
                and j.get("kind") in ("node", "category", "series", "bar")
            ),
            None,
        )
        fill = (
            color(e, t)
            if k in ["color", "brightness"]
            else cl or o.get("color") or o.get("fill") or "#4F81BD"
        )
        o["_mark"] = (w, h, k, shape, fill, f'{v:g} {e["unit"]}', t, f)


def mark(g, o, b):
    w, h, k, shape, fill, value, t, f = o["_mark"]
    X, Y, W, H = b
    cx = X + W / 2
    x = cx - w / 2
    y = Y + H - h - 14 if k == "length" else Y + (H - 14 - h) / 2
    cy = y + h / 2
    g.set("data-channel", k)
    g.set("data-t", fmt(t))
    g.set("data-factor", fmt(f))
    g.set("data-value", str(o["encoding"]["value"]))
    c = o.get("stroke", "#333333")
    sw = o.get("stroke_width", 1.2)
    attr = dict(fill=fill, stroke=c, stroke_width=sw)
    if shape in ("circle", "ellipse"):
        put(g, "ellipse", cx=cx, cy=cy, rx=w / 2, ry=h / 2, **attr)
    elif shape in ("diamond", "hex", "hexagon", "parallelogram"):
        ps = (
            [(cx, y), (x + w, cy), (cx, y + h), (x, cy)]
            if shape == "diamond"
            else [(x + 9, y), (x + w, y), (x + w - 9, y + h), (x, y + h)]
            if shape == "parallelogram"
            else [
                (x, cy),
                (x + w / 4, y),
                (x + 0.75 * w, y),
                (x + w, cy),
                (x + 0.75 * w, y + h),
                (x + w / 4, y + h),
            ]
        )
        put(g, "polygon", points=" ".join(f"{u},{v}" for u, v in ps), **attr)
    else:
        box(g, x, y, w, h, fill, c, sw, 2 if shape in ("rect", "rectangle") else 10)
    if k == "length":
        txt(g, cx, y - 5, value, 8.5, bold=True)
        txt(g, cx, y + h + 10, o["label"], 8)
    else:
        dark = bool(
            re.fullmatch("#[a-fA-F0-9]{6}", fill)
            and sum(int(fill[i : i + 2], 16) * a for i, a in zip([1, 3, 5], [0.299, 0.587, 0.114]))
            < 132
        )
        txt(g, cx, cy + 1, o["label"], 9, o.get("text_color", "white" if dark else "#172B42"))
        txt(g, cx, y + h + 10, value, 8, bold=True)


def qlegend(g, d, y):
    if not d.get("data_encoding"):
        return
    layer = put(g, "g", id="quantitative-legend")
    x = 34
    for j, e in enumerate(d["data_encoding"]):
        a = put(layer, "g", id="encoding-" + str(j + 1), data_source_ref=ref(e))
        k = e["channel"]
        txt(a, x, y + 10, e["field"] + " / " + e["unit"], 10, bold=True, anchor="start")
        if k in ("color", "brightness"):
            for i in range(24):
                box(a, x + 5 * i, y + 22, 5.3, 9, color(e, i / 23))
            txt(a, x, y + 43, e.get("min", 0), 8, anchor="start")
            txt(a, x + 120, y + 43, e.get("max", 1), 8, anchor="end")
            x += 160
        else:
            for i, q in enumerate([0.15, 0.55, 1]):
                u = x + i * 44 + 18
                if k == "length":
                    box(a, u - 18, y + 22, 10 + 26 * q, 8, "#4F81BD")
                else:
                    put(a, "circle", cx=u, cy=y + 26, r=0.7 * (6 + 8 * q), fill="#4F81BD")
                txt(a, u, y + 46, ["Small", "Medium", "Large"][i], 8)
            x += 162
