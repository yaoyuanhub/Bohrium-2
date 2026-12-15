from geometry import *


def edit(a):
    if len({P(f).resolve() for f in [a.input_svg, a.ops, a.out_svg, a.out_changelog]}) != 4:
        raise ValueError("never overwrite source")
    tree = parse(a.input_svg)
    root = tree.getroot()
    ops = js(a.ops)
    if isinstance(ops, dict):
        ops = ops["operations"]

    def ids():
        return {e.get("id") for e in root.iter() if e.get("id")}

    def get(k, parent=root):
        return next((x for x in parent.iter() if k and x.get("id") == k), None)

    def contents(e):
        return "\n".join(full(x) for x in find(e, "tspan")) if find(e, "tspan") else full(e)

    def change(e, s):
        old = contents(e)
        ts = find(e, "tspan")
        if len(ts) == 1 and "\n" not in s:
            ts[0].text = s
        elif ts:
            x = ts[0].get("x") or e.get("x", "0")
            for t in ts:
                if t.getparent() != None:
                    t.getparent().remove(t)
            e.text = None
            for j, line1 in enumerate(s.split("\n")):
                put(e, "tspan", x=x, dy=14 if j else 0).text = line1
            rec["warning"] = "reconstructed spans; verify per-line styling"
        else:
            e.text = s
        return old, s

    def require(e):
        if e is None:
            raise ValueError("target not found: " + str(tid))
        return e

    before = ids()
    logs = []
    changed = set()
    for i, o in enumerate(ops):
        k = o.get("op") or o.get("action")
        tid = o.get("target_id")
        g = get(tid)
        touched = set()
        rec = dict(index=i, op=k, reason=o.get("reason"), target_id=tid)
        logs.append(rec)
        try:
            if k in ["update_text", "update_scale_bar"]:
                if k == "update_scale_bar":
                    tid = "scale-bar-label"
                    g = get(tid)
                e = first(g, "text") if g != None else None
                if e is None:
                    e = get(str(tid) + "-label")
                require(e)
                old, new = change(e, o["new_text" if k == "update_text" else "new_label"])
                touched.add(e.get("id") or tid)
            elif k == "replace_text":
                old = []
                new = []
                for e in find(root, "text"):
                    s = contents(e)
                    v = (
                        re.sub(o["find"], o["replace"], s)
                        if o.get("regex")
                        else s.replace(o["find"], o["replace"])
                    )
                    if s != v:
                        change(e, v)
                        old.append(s)
                        new.append(v)
                        touched.add(e.get("id") or e.getparent().get("id"))
                rec["matches"] = len(new)
                if not new:
                    raise ValueError("no changed text")
            elif k in ["update_style", "update_attr", "update_viewbox"]:
                if k == "update_viewbox":
                    g = root
                    attrs = {x: o[x] for x in ["viewBox", "width", "height"] if x in o}
                else:
                    require(g)
                    attrs = o["style" if k == "update_style" else "attrs"]
                inline = k == "update_style" and g.get("style")
                d = (
                    {
                        k1.strip(): v.strip()
                        for k1, v in (
                            x.split(":", 1) for x in g.get("style", "").split(";") if ":" in x
                        )
                    }
                    if inline
                    else g.attrib
                )
                old = {key: d.get(key) for key in attrs}
                for key, v in attrs.items():
                    if v == None:
                        d.pop(key, None)
                    else:
                        d[key] = str(v)
                if inline:
                    g.set("style", ";".join(x + ":" + y for x, y in d.items()))
                new = {key: d.get(key) for key in attrs}
                touched.add(g.get("id"))
            elif k in ["add_node", "add_edge", "add_annotation"]:
                key = o.get("id") or k[4:] + "-" + str(i + 1)
                if get(key) != None:
                    raise ValueError("duplicate id")
                layer = o.get("layer_id", "layer-" + k[4:] + "s")
                parent = get(layer)
                if parent == None:
                    parent = put(root, "g", id=layer)
                x = o.get("x", 60)
                y = o.get("y", 60)
                w = o.get("width", 148)
                h = o.get("height", 48)
                label1 = o.get("label", key)
                base = dict(id=key, data_source_ref=ref(o))
                if k == "add_annotation":
                    txt(
                        parent,
                        o.get("x", 34),
                        o.get("y", 24),
                        o.get("text", label1),
                        o.get("font_size", 9.5),
                        o.get("color", "#334155"),
                        anchor="start",
                        **base,
                    )
                else:
                    g = put(parent, "g", **base)
                    if k == "add_node":
                        box(g, x, y, w, h, o.get("fill", "#E0F2FE"), o.get("stroke", "#0072B2"), 1.6, 9)
                        txt(g, x + w / 2, y + h / 2 + 4, label1, o.get("font_size", 11.4))
                    else:
                        neg = rel(o) in ("inhibits", "suppresses", "feedback_negative")
                        g.set("data-relation-type", rel(o))
                        arrow(
                            g,
                            key,
                            (o.get("x1", 50), o.get("y1", 50)),
                            (o.get("x2", 180), o.get("y2", 50)),
                            dict(
                                relation_type="inhibits" if neg else "causal",
                                stroke=o.get("stroke", "#D55E00" if neg else "#0072B2"),
                                stroke_width=o.get("stroke_width", 2),
                            ),
                        )
                old = None
                new = key
            elif k == "flip_edge_polarity":
                e = require(first(require(g), "path", "line"))
                m = get(tid + "-marker-end", g)
                r = o.get("new_relation_type") or o.get("new_flow_type") or "inhibits"
                neg = r in ("inhibits", "suppresses", "feedback_negative")
                col = o.get("stroke", "#D55E00" if neg else "#0072B2")
                old = E.tostring(g, encoding="unicode")
                g.set("data-relation-type", r)
                e.set("stroke", col)
                touched.update([tid, e.get("id")])
                if m != None:
                    touched.add(m.get("id"))
                    if tag(m) == "polygon" and neg and m.getparent() == g:
                        x, y, u, v, w, h = list(map(float, re.split("[, ]+", m.get("points").strip())))[
                            :6
                        ]
                        direction = norm(x - (u + w) / 2, y - (v + h) / 2)
                        idx = g.index(m)
                        g.remove(m)
                        repl = marker(g, tid + "-marker-end", (x, y), direction, col, "T")
                        g.insert(idx, repl)
                    else:
                        m.set(
                            "stroke"
                            if tag(m) in ("line", "path") or m.get("fill") == "white"
                            else "fill",
                            col,
                        )
                        rec["warning"] = "color only; inspect endpoint"
                else:
                    rec["warning"] = "no endpoint geometry"
                new = E.tostring(g, encoding="unicode")
            elif k == "sync_legend":
                layer = require(get(o.get("layer_id", "layer-legend")))
                old = []
                new = []
                for row in o["items"]:
                    item = get(row.get("target_id"), layer)
                    if item == None:
                        item = next(
                            (
                                x.getparent()
                                for x in find(layer, "text")
                                if contents(x) == row.get("match_label")
                            ),
                            None,
                        )
                    if item == None:
                        continue
                    old.append(E.tostring(item, encoding="unicode"))
                    touched.add(item.get("id"))
                    t = first(item, "text")
                    shape = first(item, "rect", "line", "circle")
                    if t != None and "new_label" in row:
                        change(t, row["new_label"])
                    for prop in ("fill", "stroke"):
                        if shape != None and (prop in row or "new_" + prop in row):
                            shape.set(prop, row.get(prop, row.get("new_" + prop)))
                    new.append(E.tostring(item, encoding="unicode"))
                rec["matches"] = len(old)
                if len(old) < len(o["items"]):
                    rec["warning"] = "unmatched legend item"
            elif k == "translate_element":
                require(g)
                old = g.get("transform", "")
                new = (old + f" translate({o.get('dx',0)},{o.get('dy',0)})").strip()
                g.set("transform", new)
                touched.add(tid)
            elif k == "remove_element":
                parent = require(require(g).getparent())
                old = E.tostring(g, encoding="unicode")[:400]
                parent.remove(g)
                new = None
            else:
                raise ValueError("unsupported operation " + str(k))
            changed.update(touched - {None})
            rec.update(before=old, after=new, status="applied")
        except Exception as ex:
            rec.update(status="failed", error=str(ex))
    after = ids()
    failed = sum(x["status"] == "failed" for x in logs)
    sets = {
        "modified": changed,
        "added": after - before,
        "removed": before - after,
        "preserved": (after & before) - changed,
    }
    summ = dict(
        total_operations=len(ops),
        applied=len(ops) - failed,
        failed=failed,
        **{k + "_id_count": len(v) for k, v in sets.items()},
    )
    dump(a.out_svg, tree)
    save(
        a.out_changelog,
        dict(
            schema_version="1.0.0",
            input=a.input_svg,
            output=a.out_svg,
            source_preserving=True,
            summary=summ,
            operations=logs,
            **{k + "_ids": sorted(v) for k, v in sets.items()},
        ),
    )
    print(json.dumps(summ))
    return int(bool(failed))
