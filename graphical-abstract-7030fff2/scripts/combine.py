from common import *


def compose(a):
    panels = []
    for i, s in enumerate(a.panel, 1):
        lab, f = s.split(":", 1)
        r = parse(f).getroot()
        try:
            x, y, w, h = map(float, re.split(r"[\s,]+", r.get("viewBox", "").strip()))
            if w <= 0 or h <= 0:
                raise ValueError
        except Exception:
            x = y = 0
            w = val(r.get("width")) or 800
            h = val(r.get("height")) or 600
        prefix = f"p{i}_"
        for e in find(r, "text"):
            if e.get("id", "").endswith("figure-panel-label"):
                e.getparent().remove(e)
        ids = sorted([e.get("id") for e in r.iter() if e.get("id")], key=len, reverse=True)
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate IDs inside " + f)

        def refs(v):
            return re.sub(
                r"""url\(\s*['"]?#([^'")\s]+)['"]?\s*\)""",
                lambda m: "url(#" + prefix + m[1] + ")" if m[1] in ids else m[0],
                v,
            )

        for e in r.iter():
            if e.get("id"):
                e.set("id", prefix + e.get("id"))
            for k, v in list(e.attrib.items()):
                if k.endswith("href") and v.startswith("#") and v[1:] in ids:
                    e.set(k, "#" + prefix + v[1:])
                else:
                    e.set(k, refs(v))
            if tag(e) == "style" and e.text:
                e.text = refs(e.text)
        panels.append((r, x, y, 560 / w, h * 560 / w, lab, f))
    cols = max(1, min(a.cols, len(panels)))
    rows = math.ceil(len(panels) / cols)
    heights = [max(p[4] for p in panels[j : j + cols]) + 24 for j in range(0, len(panels), cols)]
    top = 28 + (44 if a.title else 8)
    W = 56 + 560 * cols + 28 * (cols - 1)
    H = top + 28 + sum(heights) + 28 * (rows - 1)
    mm = a.width_mm if a.width_mm and a.width_mm > 0 else config(a.preset)["width"]
    hh = H * mm / W
    root = svg(W, H, mm, hh)
    root.set("font-family", family(dict(title=a.title)))
    box(root, 0, 0, W, H, "white", id="canvas-bg")
    if a.title:
        txt(root, W / 2, 38, a.title, 18, bold=True)
    entries = []
    for j, (r, x, y, q, h, lab, f) in enumerate(panels):
        i = j // cols
        u = 28 + (j % cols) * 588
        v = top + sum(heights[:i]) + 28 * i
        g = put(root, "g", id=f"panel-{j+1}")
        txt(g, u, v + 17, lab, 17, bold=True, anchor="start", id="panel-letter-" + str(j + 1))
        t = put(g, "g", transform=f"translate({u} {v+24}) scale({q}) translate({-x} {-y})")
        for key, value in r.attrib.items():
            if key not in ("width", "height", "x", "y", "viewBox", "version", "transform"):
                t.set(key, value)
        t.extend(list(r))
        entries.append(
            dict(
                panel_label=lab,
                panel_id=g.get("id"),
                source_svg=f,
                placement=dict(x=u, y=v + 24, width=560, height=h, scale=q, origin=[x, y]),
            )
        )
    dump(a.out_svg, root)
    save(
        a.out_manifest,
        dict(
            schema_version="1.0.0",
            width_mm=mm,
            height_mm=hh,
            viewBox=root.get("viewBox"),
            cols=cols,
            rows=rows,
            panels=entries,
        ),
    )
    print(json.dumps(entries))
    return 0
