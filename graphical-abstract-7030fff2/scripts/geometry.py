from layout import *


def norm(x, y):
    l = math.hypot(x, y) or 1
    return x / l, y / l


def marker(g, id, tip, direction, c, m):
    x, y = tip
    u, v = direction

    def p(a, b):
        return x - a * u - b * v, y - a * v + b * u

    if m in ("arrow", "open", "hollow"):
        return put(
            g,
            "polygon",
            id=id,
            points=" ".join(
                fmt(a) + "," + fmt(b)
                for a, b in (
                    [tip, p(10, 4.4), p(10, -4.4)]
                    if m == "arrow"
                    else [tip, p(10, 4.4), p(10, -4.4), tip]
                )
            ),
            fill=c if m == "arrow" else "white",
            stroke=None if m == "arrow" else c,
            stroke_width=None if m == "arrow" else 1.5,
        )
    if m in ("T", "inhibit", "bar"):
        return line(g, *p(0, 7.2), *p(0, -7.2), c, 2.6, id=id)
    if m in ("dot", "circle"):
        a, b = p(3.5, 0)
        return put(g, "circle", id=id, cx=a, cy=b, r=4, fill=c)


def center(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def port(b, other, k, r):
    x, y = center(b)
    w, h = b[2] / 2, b[3] / 2
    if k in ["left", "right", "top", "bottom"]:
        return {"left": (x - w, y), "right": (x + w, y), "top": (x, y - h), "bottom": (x, y + h)}[k]
    a, t = center(other)
    u, v = a - x, t - y
    f = 1 / max(abs(u) / (w + r), abs(v) / (h + r), 1e-10)
    return x + u * f, y + v * f


def arrow(g, id, a, b, o, off=0):
    c, w, d, m = relations.get(rel(o), relations["causal"])
    c = o.get("stroke", c)
    m = o.get("marker_end", m)
    w = o.get("stroke_width", w)
    x, y = a
    u, v = b
    dx, dy = norm(u - x, v - y)
    off = off if abs(off) > 0.001 else 0
    h, k = (x + u) / 2 - off * dy, (y + v) / 2 + off * dx
    ux, uy = norm(u - h, v - k)
    q = 8 if m in ["arrow", "open", "hollow"] else 2.5 if m in ["T", "bar", "inhibit"] else 0
    end = (u - ux * q, v - uy * q)
    path = f"M{x} {y} " + (f"Q{h} {k} " if off else "L") + " ".join(map(fmt, end))
    put(
        g,
        "path",
        id=id + "-path",
        d=path,
        stroke=c,
        stroke_width=w,
        fill="none",
        stroke_dasharray=o.get("stroke_dasharray", d) or None,
    )
    marker(g, id + "-marker-end", b, (ux, uy), c, m)
    return (h, k), (-dy, dx)


def label(g, id, s, F, a, b, control, N, off, occupied, labels, W):
    if not s:
        return
    z = max(8.8, F - 2.3)
    w = length(s, z) + 10
    h = z + 6
    places = []
    if abs(a[1] - b[1]) < 22 and abs(off) <= 0.001:
        places = [(control[0], control[1] + j) for j in [-14, 15, -24, 25, 0]]
    for t in [0.5, 0.38, 0.62, 0.28, 0.72]:
        x, y = [(1 - t) ** 2 * u + 2 * t * (1 - t) * v + t * t * k for u, v, k in zip(a, control, b)]
        places.extend(
            [
                (x, y - 12),
                (x, y + 12),
                (x, y),
                (x + 18 * N[0], y + 18 * N[1]),
                (x - 18 * N[0], y - 18 * N[1]),
            ]
        )

    def bounds(x, y):
        return x - w / 2, y - h / 2, w, h

    for x, y in places:
        box1 = bounds(x, y)
        if (
            6 + w / 2 <= x <= W - 6 - w / 2
            and not any(overlap(box1, r, 2.5) for r in occupied)
            and not any(overlap(box1, r, 3.5) for r in labels)
        ):
            break
    else:
        x, y = places[0]
    labels.append(bounds(x, y))
    box(g, *labels[-1], "white", r=3)
    txt(g, x, y + 0.34 * z, s, z, id=id + "-label")


palette = ["#" + v for v in "0072B2 009E73 D55E00 E69F00 6D28D9 56B4E9 334155".split()]
themes = dict(
    zip(
        "molecule ligand condition protein method process problem kinase material receptor gene cell sample tissue device finding phenotype metric".split(),
        [
            s.split("/")
            for s in "capsule/E0F2FE/0072B2 capsule/FEF3C7/D97706 capsule/F1F5F9/475569 rounded/E8F4FD/0072B2 rounded/E0F2FE/0072B2 rounded/F0FDF4/009E73 rounded/FFF7ED/D55E00 hexagon/EDE9FE/6D28D9 hexagon/E0F2FE/0284C7 receptor/FFEDD5/D55E00 gene/F3E8FF/7C3AED ellipse/ECFDF5/009E73 cylinder/FEF9C3/B45309 double/FEF2F2/D55E00 double/F1F5F9/334155 double/F5F3FF/6D28D9 double/ECFDF5/009E73 metric/ECFDF5/009E73".split()
        ],
    )
)


def node(g, n, b, F, S):
    x, y, w, h = b
    u, v = center(b)
    kind = n.get("entity_type") or n.get("role")
    k, f, c = themes.get(kind, ("rounded", "F8FAFC", "475569"))
    k = n.get("shape", k)
    f = n.get("fill", "#" + f)
    c = n.get("stroke", "#" + c)
    sw = n.get("stroke_width", 1.6)
    a = dict(fill=f, stroke=c, stroke_width=sw)
    if k in ["circle", "ellipse"]:
        put(g, "ellipse", cx=u, cy=v, rx=w / 2, ry=h / 2, **a)
    elif k in ["hexagon", "hex"]:
        m = min(14, 0.14 * w)
        put(g, "path", d=f"M{x} {v} L{x+m} {y} H{x+w-m} L{x+w} {v} L{x+w-m} {y+h} H{x+m} Z", **a)
    elif k == "receptor":
        put(g, "path", d=f"M{x} {y} H{u-13} L{u} {y+8} L{u+13} {y} H{x+w} V{y+h} H{x}Z", **a)
    elif k == "cylinder":
        put(g, "path", d=f"M{x} {y+6} V{y+h-6} Q{u} {y+h+6} {x+w} {y+h-6} V{y+6}Z", **a)
        put(g, "ellipse", cx=u, cy=y + 6, rx=w / 2, ry=6, **a)
    else:
        box(
            g,
            x,
            y,
            w,
            h,
            f,
            c,
            sw,
            h / 2 if k in ("capsule", "pill") else 3 if k in ("rect", "gene") else 9,
        )
        if k == "double":
            box(g, x + 3.5, y + 3.5, w - 7, h - 7, "none", c, 0.8, 6)
        if k == "metric":
            box(g, x, y, 6, h, c, r=3)
            u += 2
        if k == "gene":
            put(
                g,
                "path",
                d=f"M{x+9} {y} v-7 h18 l-4 -3 m4 3 l-4 3",
                fill="none",
                stroke=c,
                stroke_width=sw,
            )
    main, sub = n["_lines"]
    t = v - (len(main) * 1.30 * F + (3 + len(sub) * 1.24 * S if sub else 0)) / 2
    for s in main:
        txt(g, u, t + F, s, F, n.get("text_color", "#172B42"), True)
        t += 1.3 * F
    for s in sub:
        txt(g, u, t + 3 + S, s, S, "#405770")
        t += 1.24 * S
    if n.get("badge"):
        bw = max(24, length(n["badge"], 8.5) + 10)
        box(g, x + w - bw, y - 7, bw, 15, c, r=7)
        txt(g, x + w - bw / 2, y + 3.5, n["badge"], 8.5, "white", True)


def bars(g, id, o, b, S):
    x, y, w, h = b
    x += 9
    W = max(50, w - 64)
    it = o["items"]
    unit = o.get("unit", "")
    if o.get("title"):
        txt(g, x, y + 12, o["title"], S, bold=True, anchor="start")
        y += 20
    else:
        y += 6
    M = num(o.get("max_value"))
    if not M or M < 0:
        M = max(abs(i["value"]) + max(0, i.get("error") or 0) for i in it) or 1
    signed = any(i["value"] < 0 for i in it)
    for j, i in enumerate(it):
        v = i["value"]
        e = i.get("error") or 0
        c = i.get("color") or ("#D55E00" if v < 0 else palette[j % 7])
        a = x + W / 2 if signed else x
        z = max(3 if signed else 4, W * abs(v) / M / (2 if signed else 1))
        s = (
            f"{v:g}"
            + (f" ± {e:g}" if e > 0 else "")
            + ("" if not unit or unit == "%" and not e else " ")
            + unit
        )
        txt(g, x, y + 10, i["label"], min(S, 11), anchor="start")
        txt(g, x + w - 18, y + 10, s, min(S, 11), bold=True, anchor="end")
        box(g, x, y + 14, W, 8.5, "#DBE5EC")
        box(
            g,
            a - z if v < 0 else a,
            y + 14,
            z,
            8.5,
            c,
            id=f"{id}-bar-{j+1}",
            data_value=v,
            data_source_ref=ref(i),
        )
        if signed:
            line(g, a, y + 12, a, y + 24)
        elif e > 0:
            l, r = [x + min(W, max(0, W * t / M)) for t in (v - e, v + e)]
            line(g, l, y + 18, r, y + 18, "#10243A", 1.4)
            for t in (l, r):
                line(g, t, y + 13, t, y + 23, "#10243A", 1.4)
        y += 26
