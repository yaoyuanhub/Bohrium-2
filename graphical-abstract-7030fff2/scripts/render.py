from geometry import *
import encoding


def clean(i):
    k = re.sub("[^A-Za-z0-9._-]+", "_", str(i))
    return k if re.match("[A-Za-z]", k) else "el_" + k


def draw(a):
    d = js(a.spec)
    F = d.get("font_size", 11.4)
    S = d.get("sub_font_size", max(9.2, F - 2))
    if a.preset:
        d["journal_preset"] = a.preset
    if a.width_mm:
        d.setdefault("canvas", {})["width_mm"] = a.width_mm
    encoding.prepare(d)
    ps, ns, es, bs = lists(d)
    pp, nn, bb, leg, bt, ih, lh, L = layout(d, F, S)
    W, H = L["width"], L["height"]
    root = svg(W, H, L["width_mm"], L["height_mm"])
    L["font"] = family(d, a.font_family)
    root.set("font-family", L["font"])
    meta = put(root, "metadata", id="scientific-provenance")
    bg, pan, ed, nd, dat, el, ins, ann, lg, ti = [
        put(root, "g", id="layer-" + i)
        for i in "background panels edges nodes data-visuals edge-labels insets annotations legend titles-panels".split()
    ]
    box(bg, 0, 0, W, H, "white", id="canvas-bg")
    objs = []

    def group(parent, k, o, id=None):
        key = id or k + "-" + clean(o["id"])
        objs.append(
            dict(
                {j: v for j, v in o.items() if not j.startswith("_")},
                kind=k,
                svg_id=key,
                source_ref=o.get("source_ref"),
                id=o.get("id", key),
            )
        )
        return (
            put(
                parent,
                "g",
                id=key,
                data_id=o.get("id", key),
                data_role=o.get("role"),
                data_entity_type=o.get("entity_type") or o.get("role"),
                data_source_ref=ref(o),
            ),
            key,
        )

    colors = dict(
        zip(
            "problem method results conclusion mechanism extracellular membrane cytoplasm nucleus material device".split(),
            "FFF7ED/FFEDD5/D55E00 F0F9FF/E0F2FE/0072B2 ECFDF5/D1FAE5/009E73 F5F3FF/EDE9FE/6D28D9 F0F9FF/E0F2FE/0284C7 F0F9FF/E0F2FE/0284C7 FFFDF0/FEF3C7/B45309 F1F5F9/E2E8F0/475569 F5F3FF/EDE9FE/6D28D9 ECFDF5/D1FAE5/009E73 F8FAFC/E2E8F0/475569".split(),
        )
    )
    comp = L["mode"] == "compartment"
    for i, o in enumerate(ps):
        if o["id"] not in pp:
            continue
        g, id = group(pan, "panel", o)
        x, y, w, h = pp[o["id"]]
        u = x + w / 2
        f, t, c = ["#" + k for k in colors.get(o.get("role"), colors["device"]).split("/")]
        c = o.get("stroke", c)
        box(g, x, y, w, h, o.get("fill", f), c, 1.5, 10)
        box(g, x + 1, y + 1, w - 2, 29, o.get("header_bg", t), r=9)
        txt(
            g,
            x + 12 if comp else u,
            y + 20,
            o.get("title", ""),
            F + 0.2,
            o.get("text_color", "#162E43"),
            True,
            "start" if comp else "middle",
        )
        if o.get("takeaway"):
            rows = wrap(o["takeaway"], w - 24, S - 0.3)
            if not comp:
                line(
                    g,
                    x + 12,
                    y + h - 13 - 11.5 * len(rows),
                    x + w - 12,
                    y + h - 13 - 11.5 * len(rows),
                    c,
                    0.75,
                )
            for j, s in enumerate(reversed(rows)):
                txt(
                    g,
                    x + w - 12 if comp else u,
                    y + h - 9 - j * 11.5,
                    s,
                    S - 0.3,
                    anchor="end" if comp else "middle",
                )
        if i and not comp and d.get("show_stage_arrows", True):
            put(
                pan,
                "path",
                id="reading-" + str(i),
                d=f'M{x-d.get("h_gap",36)/2-4} {y+9}l9 6 -9 6Z',
                fill="#64748B",
            )
    pos = {**pp, **nn}
    pairs = [tuple(sorted([o["source"], o["target"]])) for o in es]
    seq = {}
    orientation = {}
    labels = []
    for o, k in zip(es, pairs):
        if o["source"] not in pos or o["target"] not in pos:
            continue
        g, id = group(ed, "edge", o)
        g.set("data-relation-type", rel(o))
        g.set("data-source", o["source"])
        g.set("data-target", o["target"])
        u, v = pos[o["source"]], pos[o["target"]]
        a1 = port(u, v, o.get("source_port"), 2)
        b1 = port(v, u, o.get("target_port"), 3)
        off = o.get("curve_offset", 0)
        if not off and pairs.count(k) > 1:
            j = seq.get(k, 0)
            off = 26 * (1 + j // 2) * (-1) ** j
            seq[k] = j + 1
            if orientation.setdefault(k, o["source"]) != o["source"]:
                off = -off
        ctrl, N = arrow(g, id, a1, b1, o, off)
        s = o.get("label", "")
        if rel(o) == "unconfirmed":
            s = (s.replace("[?]", "").strip() + " [?]").strip()
        label(el, id, s, F, a1, b1, ctrl, N, off, [*nn.values(), *bb.values()], labels, W)
    for o in ns:
        g, id = group(nd, "node", o)
        if "_mark" in o:
            encoding.mark(g, o, nn[o["id"]])
        else:
            node(g, o, nn[o["id"]], F, S)
    for o in bs:
        if o["id"] in bb:
            g, id = group(dat, "data", o)
            bars(g, id, o, bb[o["id"]], S)
    y = bt + 20
    xs = d.get("insets") or []
    for j, o in enumerate(xs):
        o.setdefault("id", "i" + str(j + 1))
        g, id = group(ins, "inset", o)
        w = (W - 68 - 18 * (len(xs) - 1)) / len(xs)
        x = 34 + (w + 18) * j
        if o.get("target_node") in nn:
            u, v, m, n = nn[o["target_node"]]
            for q in [0.35, 0.65]:
                line(g, u + m * q, v + n, x + w * q, y, stroke_dasharray="3,3")
        box(g, x, y, w, ih, "#F8FAFC", "#64748B", 1, 6)
        txt(g, x + 10, y + 18, o.get("title", ""), F, bold=True, anchor="start")
        for k, t in enumerate(o.get("details", [])):
            txt(g, x + 10, y + 36 + 15.5 * k, t, S, anchor="start")
    if xs:
        y += ih + 16
    o = d.get("scale_bar")
    if o and o.get("label"):
        g, id = group(ann, "scale", o, "scale-bar")
        x = W - 34
        w = o.get("width_px", 68)
        line(g, x - w, y, x, y, w=3, id="scale-bar-line")
        for t in [x - w, x]:
            line(g, t, y - 4, t, y + 4, w=2)
        txt(g, x - w - 8, y + 4, o["label"], S, anchor="end", id="scale-bar-label")
        y += 26
    fy = y
    for j, o in enumerate(d.get("annotations", [])):
        o.setdefault("id", str(j + 1))
        g, id = group(ann, "ann", o)
        if "x" in o and "y" in o:
            x, v = o["x"], o["y"]
        else:
            x, v = 34, y
            y += 16.5
        txt(g, x, v, o["text"], S, anchor="start", font_style="italic")
    if y != fy:
        y += 12
    if leg:
        box(lg, 34, y, W - 68, lh, "#F8FAFC", "#CBD5E1", 0.8, 7)
        for j, o in enumerate(leg):
            x = 49 + j % 4 * (W - 92) / min(4, len(leg))
            v = y + 28 + 23 * (j // 4)
            id = "legend-" + str(j + 1)
            g = put(lg, "g", id=id)
            k = o.get("kind")
            if k in ["edge", "relation"]:
                arrow(g, id, (x, v), (x + 26, v), o)
                x += 9
            elif k == "colorbar":
                cs = o.get("colors") or ["#440154", "#3B528B", "#21918C", "#5EC962", "#FDE725"]
                for i, c in enumerate(cs):
                    box(g, x + i * 50 / len(cs), v - 6, 50 / len(cs), 11, c)
                for u, t in [(x, o.get("min_label", "Low")), (x + 50, o.get("max_label", "High"))]:
                    txt(g, u, v + 13, t, 8)
                x += 32
            else:
                box(g, x, v - 6, 18, 11, o.get("color") or o.get("fill") or palette[j % 7], r=2)
            txt(g, x + 25, v + 3, o.get("label", ""), S, anchor="start")
    encoding.qlegend(lg, d, y + (lh + 16 if lh else 0))
    if d.get("title"):
        txt(ti, W / 2, 28, d["title"], F + 3.4, bold=True, id="figure-title")
    if d.get("subtitle"):
        txt(ti, W / 2, 48, d["subtitle"], S + 0.4, id="figure-subtitle")
    if d.get("panel_label"):
        txt(ti, 12, 24, d["panel_label"], F + 5.5, bold=True, id="figure-panel-label")
    info = dict(
        schema_version=d.get("schema_version", "1.0.0"),
        case_id=d.get("case_id"),
        diagram_type=d.get("diagram_type"),
        title=d.get("title"),
        layout=L["mode"],
        element_count=len(objs),
        uncertainties=d.get("uncertainties", []),
    )
    meta.text = json.dumps(info, ensure_ascii=False)
    dump(a.out_svg, root)
    save(a.out_layout, L)
    save(a.out_provenance, dict(**info, sources=d.get("sources", []), elements=objs))
    print(json.dumps(L, ensure_ascii=False))
    return 0
