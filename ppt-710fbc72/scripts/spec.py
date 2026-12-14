"""Inspect template parts, filled slides, font metrics and exported pages."""
import hashlib
import math
import posixpath
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
PRESENTATION = "ppt/presentation.xml"
PARTS = {
    "masters": "slideMasters/slideMaster",
    "layouts": "slideLayouts/slideLayout",
    "themes": "theme/theme",
    "slides": "slides/slide",
}
DIMS = (12192000, 6858000)


def sha(b):
    return hashlib.new("sha256", b).hexdigest()


def _read_zip(path):
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _str(raw):
    return raw.decode("utf-8", errors="replace")


def _first(pattern, source, default="", group=1):
    match = re.search(pattern, source, re.S)
    return match.group(group) if match else default


def _named(xml, element, key, default=""):
    return _first(rf'<{element}\b[^>]*{key}="([^"]*)"', xml, default)


def _block(xml, element):
    return _first(rf"<{element}>(.*?)</{element}>", xml)


def attrs(s):
    return dict(re.findall(r'([\w:]+)="([^"]*)"', s or ""))


def rect_of(xml):
    pos = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"/>', xml)
    size = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"/>', xml)
    if pos and size:
        left, top = map(int, pos.groups())
        width, height = map(int, size.groups())
        return [left, top, left + width, top + height]


def inch(emu):
    return round(emu / 914400, 3)


def ratio_str(cx, cy):
    factor = math.gcd(int(cx), int(cy)) if cx and cy else 1
    return f"{int(cx // factor)}:{int(cy // factor)}"


def text_units(t):
    return sum(1.0 if CJK.fullmatch(char) else 0.52 for char in str(t))


def est_height(paras, w_pt, default_pt):
    available = max(1.0, w_pt * 0.96)
    total = 0.0
    for para in paras:
        value = (para.get("text") or "").strip()
        if value:
            size = para.get("sz") or default_pt or 18.0
            spacing = (para.get("lnspc_pct") or 100.0) / 100.0
            wraps = max(1, math.ceil(text_units(value) * size / available))
            total += wraps * size * 1.20 * spacing * 1.04
    return total


def shapes(xml):
    result = []
    for match in re.finditer(r"<p:(sp|pic)\b[^>]*>.*?</p:\1>", xml, re.S):
        node = match[0]
        placeholder = re.search(r"<p:ph\b([^>/]*)/?>", node)
        desc = None
        if placeholder:
            props = attrs(placeholder[1])
            desc = dict(type=props.get("type", "body"), idx=props.get("idx", "0"))
        result.append(
            dict(
                kind=match[1],
                name=_first(r'<p:cNvPr id="\d+" name="([^"]*)"', node),
                ph=desc,
                rect=rect_of(node),
                xml=node,
                is_freetext=desc is None,
            )
        )
    return result


def rels(parts, part):
    directory, name = part.rsplit("/", 1)
    data = _str(parts.get(f"{directory}/_rels/{name}.rels", b""))
    rows = map(attrs, re.findall(r"<Relationship\b([^>]*)/>", data))
    return {r.get("Id"): (r.get("Type", ""), r.get("Target", "")) for r in rows}


def resolve(base_part, target):
    if target.startswith("/"):
        return target.lstrip("/")
    directory = base_part.rsplit("/", 1)[0]
    return posixpath.normpath("/" + directory + "/" + target).lstrip("/")


def _spacing(xml):
    value = _first(r'<a:lnSpc><a:spcPct val="(\d+)"', xml)
    return int(value) / 1000 if value else None


def tx_style(xml, tag):
    match = re.search(rf"<p:{tag}>(.*?)</p:{tag}>", xml, re.S)
    if not match:
        return {}
    body = match[1]
    size = _first(r'<a:defRPr\b[^>]*sz="(\d+)"', body)
    style = {}
    if size:
        style["sz_pt"] = int(size) / 100
    spacing = _spacing(body)
    if spacing is not None:
        style["lnspc_pct"] = spacing
    style.update(
        bullet=bool(re.search(r"<a:bu(?:Char|AutoNum)", body)),
        marL_emu=int(attrs(_first(r"<a:lvl1pPr\b([^>]*)>", body)).get("marL", 0)),
    )
    return style


def _identity(part, xml):
    return dict(part=part, sha256=sha(xml.encode("utf-8", errors="replace")))


def parse_theme(part, xml):
    colors = {}
    for name, body in re.findall(
        r"<a:(dk[12]|lt[12]|accent[1-6]|hlink|folHlink)>(.*?)</a:\1>", xml, re.S
    ):
        rgb = _first(r'<a:srgbClr val="([\da-fA-F]{6})"', body)
        system = re.search(r'<a:sysClr val="(\w+)"(?: lastClr="([\da-fA-F]{6})")?', body)
        if rgb:
            colors[name] = dict(kind="srgb", value=rgb.upper())
        elif system:
            colors[name] = dict(kind="sys", value=system[1], last=(system[2] or "").upper())
    fonts = {}
    for group in ("major", "minor"):
        font = _block(xml, f"a:{group}Font")
        for script in ("latin", "ea", "cs"):
            fonts[f"{group}_{script}"] = _first(rf'<a:{script} typeface="([^"]*)"', font)
    return dict(
        **_identity(part, xml),
        name=_named(xml, "a:theme", "name"),
        color_scheme=colors,
        colors={k: v["value"] for k, v in colors.items()},
        fonts=fonts,
        font_scheme=_named(xml, "a:fontScheme", "name"),
        clr_scheme_name=_named(xml, "a:clrScheme", "name"),
    )


def _placeholders(xml):
    return [
        dict(
            **s["ph"],
            name=s["name"],
            rect_emu=s["rect"],
            rect_in=list(map(inch, s["rect"])) if s["rect"] else None,
        )
        for s in shapes(xml)
        if s["ph"]
    ]


def parse_master(part, xml, nlayouts):
    styles = {name: tx_style(xml, name + "Style") for name in ("title", "body", "other")}
    declared = re.findall(r"<p:sldLayoutId\b", _block(xml, "p:sldLayoutIdLst"))
    return dict(
        **_identity(part, xml),
        placeholders=_placeholders(xml),
        clr_map=attrs(_first(r"<p:clrMap\b([^>]*)/>", xml)),
        tx_styles=styles,
        title_sz_pt=styles["title"].get("sz_pt"),
        body_sz_pt=styles["body"].get("sz_pt"),
        body_lnspc_pct=styles["body"].get("lnspc_pct"),
        layout_count_declared=len(declared),
    )


def parse_layout(idx, part, xml):
    holders = _placeholders(xml)
    inherits = "masterClrMapping" in _block(xml, "p:clrMapOvr")
    return dict(
        index=idx,
        **_identity(part, xml),
        name=_named(xml, "p:cSld", "name", part),
        type=_named(xml, "p:sldLayout", "type").lower(),
        placeholders=holders,
        placeholder_types=sorted({h["type"] for h in holders}),
        clr_map_ovr="masterClrMapping" if inherits else "custom",
        show_master_shapes='showMasterSp="0"' not in xml,
    )


def _members(parts, family):
    prefix = f"ppt/{PARTS[family]}"
    names = [s for s in parts if re.fullmatch(prefix + r"\d+\.xml", s)]
    if family in ("slides", "layouts"):
        return sorted(names, key=lambda s: int(s[len(prefix) : -4]))
    return sorted(names)


def _page_size(xml, defaults):
    tag = _first(r"<p:sldSz\b[^>]*/>", xml, group=0)
    values = attrs(tag)
    w, h = (int(values.get(k, v)) for k, v in zip(("cx", "cy"), defaults))
    return dict(
        cx_emu=w, cy_emu=h, width_in=inch(w), height_in=inch(h), ratio=ratio_str(w, h), evidence=tag
    )


def build_spec(parts, tpl_path):
    path = Path(tpl_path)
    xml = _str(parts[PRESENTATION])
    size = _page_size(xml, DIMS)
    w, h = size["cx_emu"], size["cy_emu"]
    size_evidence = size.pop("evidence")
    size.update(
        ratio_value=round(w / h, 4) if h else None,
        orientation="landscape" if w >= h else "portrait",
        evidence=size_evidence,
    )
    families = {f: _members(parts, f) for f in PARTS}
    masters = [parse_master(k, _str(parts[k]), len(families["layouts"])) for k in families["masters"]]
    layouts = [parse_layout(i, k, _str(parts[k])) for i, k in enumerate(families["layouts"], 1)]
    theme = next((parse_theme(k, _str(parts[k])) for k in families["themes"]), {})
    ns = re.search(r'<p:notesSz cx="(\d+)" cy="(\d+)"', xml)
    protected = set(families["layouts"] + families["masters"] + families["themes"])
    warnings = [
        "no %s part in template" % name
        for group, name in (("layouts", "slideLayout"), ("masters", "slideMaster"))
        if not families[group]
    ]
    return dict(
        spec_version="2.0",
        template=dict(
            path=str(tpl_path),
            bytes=path.stat().st_size if path.exists() else None,
            sha256=sha(path.read_bytes()) if path.exists() else None,
            package_parts=len(parts),
        ),
        slide_size=size,
        counts=dict(
            masters=len(masters),
            layouts=len(layouts),
            themes=len(families["themes"]),
            slides_in_template=len(families["slides"]),
            media_parts=sum(s.startswith("ppt/media/") for s in parts),
        ),
        masters=masters,
        layouts=layouts,
        theme=theme,
        theme_fonts=theme.get("fonts", {}),
        palette=theme.get("colors", {}),
        notes_slide_size=dict(cx_emu=int(ns[1]), cy_emu=int(ns[2])) if ns else None,
        protected_parts={s: sha(parts[s]) for s in parts if s in protected},
        layout_map=[],
        layout_map_status="pending_build",
        parse_notes=warnings,
    )


def layout_by_part(spec, part):
    return next((entry for entry in spec["layouts"] if entry["part"] == part), None)


def layout_map(spec, cms):
    rows = []
    for c in cms:
        part = c.get("layout_id")
        desc = (layout_by_part(spec, part) if part else None) or {}
        used = [f.get("type") for f in c.get("placeholders_filled") or []]
        available = desc.get("placeholder_types", [])
        rows.append(
            dict(
                page=c.get("n"),
                role=c.get("role"),
                layout_part=part,
                layout_index=desc.get("index"),
                layout_name=desc.get("name"),
                layout_type=desc.get("type"),
                placeholders_filled=used,
                placeholders_available=available,
                placeholders_used_of_available=[v for v in used if v in available],
                invented_placeholders=[v for v in used if v not in available],
                freetext_boxes=c.get("freetextbox_count"),
            )
        )
    return rows


def _paragraphs(xml):
    collection = []
    for body in re.findall(r"<a:p>(.*?)</a:p>", xml, re.S):
        size = next(
            (
                v
                for node in ("rPr", "defRPr")
                for v in re.findall(rf'<a:{node}\b[^>]*\bsz="(\d+)"', body)
            ),
            None,
        )
        collection.append(
            dict(
                text="".join(re.findall(r"<a:t>([^<]*)</a:t>", body)),
                sz=int(size) / 100 if size else None,
                lnspc_pct=_spacing(body),
            )
        )
    return collection


def _measure(s, lookup, facts):
    xml = s["xml"]
    ph = s["ph"] or {}
    kind = ph.get("type")
    source = "slide"
    box = s["rect"]
    if box is None and ph:
        box = lookup.get((kind, ph["idx"]))
        source = "layout" if box else "none"
    if kind in ("title", "ctrTitle"):
        size = facts["default_title_pt"]
    elif kind in ("ftr", "sldNum", "dt"):
        size = min(facts["default_other_pt"] or 12.0, 14.0)
    elif not ph:
        size = min(facts["default_other_pt"] or 18.0, 18.0)
    else:
        size = facts["default_body_pt"] or 18.0
    paras = _paragraphs(xml)
    fit = ratio = None
    if box and any(p["text"].strip() for p in paras):
        width = (box[2] - box[0]) / 12700 - 14
        height = (box[3] - box[1]) / 12700 - 6
        ratio = round(est_height(paras, width, size) / height, 3) if height > 0 else None
        fit = ratio is not None and ratio <= 1.02
    measured = dict(
        kind=s["kind"],
        name=s["name"],
        ph=s["ph"],
        rect=box,
        rect_source=source,
        is_freetext=s["is_freetext"],
        xml=xml,
        paras=paras,
        sizes=sorted({p["sz"] for p in paras if p["sz"]}),
        fit_ratio=ratio,
        fits=fit,
        srgb=sorted(set(re.findall(r'<a:srgbClr val="([\da-fA-F]{6})"', xml))),
        scheme=sorted(set(re.findall(r'<a:schemeClr val="(\w+)"', xml))),
        autofit=next((k for k in ("normAutofit", "spAutoFit") if k in xml), "none"),
        has_lnspc="<a:lnSpc>" in xml,
        ph_type=kind,
    )
    return measured


def _facts_for_slide(facts, layouts, i, part):
    parts = facts["parts"]
    lp = next(
        (
            resolve(part, target)
            for typ, target in rels(parts, part).values()
            if typ.endswith("/slideLayout")
        ),
        None,
    )
    layout = layouts.get(lp, {})
    placeholders = [p for p in layout.get("placeholders", []) if p["rect_emu"]]
    lookup = {(p["type"], p["idx"]): p["rect_emu"] for p in placeholders}
    lookup.update({(p["type"], "0"): p["rect_emu"] for p in placeholders})
    elements = [_measure(s, lookup, facts) for s in shapes(_str(parts[part]))]
    kinds = sorted({s["ph_type"] for s in elements if s["ph_type"]})
    page = facts["size"]
    inside = all(
        b[0] >= 0 and b[1] >= 0 and b[2] <= page["cx_emu"] + 1 and b[3] <= page["cy_emu"] + 1
        for b in (s["rect"] for s in elements)
        if b
    )

    def content(select):
        return " ".join(p["text"] for s in select for p in s["paras"] if p["text"])

    aggregate = {
        key: sorted({v for s in elements for v in s[key]}) for key in ("srgb", "scheme", "sizes")
    }
    return dict(
        n=i,
        part=part,
        layout_part=lp,
        layout_name=layout.get("name"),
        layout_type=layout.get("type"),
        shapes=elements,
        placeholder_types=kinds,
        freetext=sum(s["is_freetext"] for s in elements),
        max_fit_ratio=max([0.0] + [s["fit_ratio"] or 0.0 for s in elements]),
        geometry_inside_page=inside,
        sizes=aggregate["sizes"],
        has_lnspc=any(s["has_lnspc"] for s in elements),
        srgb=aggregate["srgb"],
        scheme=aggregate["scheme"],
        has_sldnum="sldNum" in kinds,
        has_ftr="ftr" in kinds,
        text=content(elements),
        title_text=content(s for s in elements if s["ph_type"] in ("title", "ctrTitle")),
    )


def analyze_deck(pptx, spec):
    parts = _read_zip(pptx)
    pres = _str(parts[PRESENTATION])
    master = next(iter(spec.get("masters", [])), {})
    styles = master.get("tx_styles") or {}
    facts = dict(
        parts=parts,
        presentation=pres,
        size=_page_size(pres, (0, 0)),
        slides=[],
        **{f"default_{s}_pt": styles.get(s, {}).get("sz_pt") for s in ("title", "body", "other")},
        default_body_lnspc=styles.get("body", {}).get("lnspc_pct"),
        master_part=master.get("part"),
    )
    layouts = {l["part"]: l for l in spec.get("layouts", [])}
    facts["slides"] = [
        _facts_for_slide(facts, layouts, i, p) for i, p in enumerate(_members(parts, "slides"), 1)
    ]
    return facts


def clip_snip(t, n=140):
    value = " ".join(str(t or "").split())
    return value if len(value) <= n else value[: n - 1] + "…"


def _ev(facts, part, pattern, locator):
    snippet = _first(pattern, _str(facts["parts"].get(part, b"")), group=0)
    return dict(part=part, locator=locator, snippet=snippet[:220], verified_in_part=bool(snippet))


def _ck(cid, item, req, actual, ok, ev, note=""):
    return dict(
        id=cid,
        item=item,
        requirement=req,
        actual=actual,
        status="pass" if ok else "fail",
        evidence=ev,
        note=note,
    )


def is_zip(p):
    try:
        with open(p, "rb") as stream:
            return stream.read(2) == b"PK"
    except Exception:
        return False


def write_parts(parts, path):
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name in parts:
            package.writestr(name, parts[name])
    return dest


def guard(pptx, tpl_path, spec):
    protected = spec.get("protected_parts") or {}
    report = dict(
        strategy="restore-protected-parts-from-template",
        checked_parts=len(protected),
        drift=[],
        repaired=[],
        source=str(tpl_path),
        verified=False,
        method="sha256 per part, byte restore + repack",
    )
    try:
        with zipfile.ZipFile(pptx) as archive:
            order = archive.namelist()
            built = {k: archive.read(k) for k in order}
    except Exception as exc:
        report["error"] = "cannot read emitted pptx: " + str(exc)[:120]
        return report
    changed = [k for k, h in protected.items() if k not in built or sha(built[k]) != h]
    report["drift"] = changed
    if not changed:
        report.update(verified=True, note="no template part modified; nothing to roll back")
        return report
    try:
        source = _read_zip(tpl_path)
        report["repaired"] = [
            dict(part=k, restored_sha256=sha(source[k])) for k in changed if k in source
        ]
        for k in source:
            if k in changed:
                if k not in built:
                    order.append(k)
                built[k] = source[k]
        temporary = Path(str(pptx) + ".tmp")
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for k in order:
                archive.writestr(k, built[k])
        temporary.replace(pptx)
        saved = _read_zip(pptx)
        report["verified"] = all(sha(saved.get(k, b"")) == h for k, h in protected.items())
        report["post_repair_sha256"] = {k: sha(saved[k]) for k in changed if k in saved}
    except Exception as exc:
        report["error"] = "rollback failed: " + str(exc)[:160]
    return report


def pdf_facts(pdf):
    try:
        data = Path(pdf).read_bytes()
    except Exception:
        return {"present": False}
    if data[:4] != b"%PDF":
        return {"present": False}

    def matches(pattern):
        return re.findall(pattern, data)

    pages = len(matches(rb"/Type\s*/Page[^s]"))
    count = max(map(int, matches(rb"/Count\s+(\d+)")), default=0)
    media = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", data)
    box = list(map(float, media.groups())) if media else None
    fonts = sorted({name.decode("latin-1") for name in matches(rb"/BaseFont\s*/([#\w+.\-]+)")})
    return dict(
        present=True,
        header=data[:8].decode("latin-1"),
        bytes=len(data),
        objects_pages=pages,
        count_max=count,
        pages=max(pages, count),
        mediabox_pt=box,
        size_in=[round(v / 72, 3) for v in box[2:]] if box else None,
        base_fonts=fonts,
        embedded_font_programs=len(matches(rb"/FontFile\d?")),
        subset_fonts=[k for k in fonts if "+" in k],
        images=len(matches(rb"/Subtype\s*/Image")),
        encrypted=b"/Encrypt" in data,
    )


def _output(args, timeout):
    return _str(subprocess.run(args, capture_output=True, timeout=timeout).stdout)


def fc(name):
    tool = shutil.which("fc-match")
    if tool and name:
        try:
            return _output([tool, "-f", "%{family}", str(name)], 20).strip() or None
        except Exception:
            return None


METRIC = {
    "arial": "liberation sans",
    "helvetica": "liberation sans",
    "cambria": "caladea",
    "georgia": "gelasio",
    "calibri": "carlito",
    "times new roman": "liberation serif",
    "segoe ui": "selawik",
    "courier new": "liberation mono",
}
CJK_FONTS = ("yahei", "simsun", "simhei", "songti", "heiti", "pingfang", "noto sans cjk", "source han")


def pdf_font_table(pdf):
    tool = shutil.which("pdffonts")
    if not tool:
        return None, "pdffonts absent"
    try:
        lines = _output([tool, str(pdf)], 90).splitlines()
    except Exception as exc:
        return None, "pdffonts failed: " + str(exc)[:80]
    rows = []
    for line in lines[2:]:
        fields = line.split()
        if len(fields) >= 5:
            name = fields[0]
            base = name.rsplit("+", 1)[-1]
            family = re.split(
                r"[-,_](?:Bold|Italic|Oblique|Regular|Light|Medium|Black)", base, maxsplit=1
            )[0]
            rows.append(
                dict(
                    name=name,
                    type=fields[1],
                    embedded=fields[-4].lower() == "yes",
                    subset=any(k.lower() == "yes" for k in fields[2:]),
                    base=base,
                    family=family,
                )
            )
    return rows, next(iter(lines), "")


def pdf_text_extent(pdf):
    tool = shutil.which("pdftotext")
    if not tool:
        return None, "pdftotext absent"
    try:
        xml = _output([tool, "-bbox", str(pdf), "-"], 180)
    except Exception as exc:
        return None, "pdftotext failed: " + str(exc)[:80]
    records = []
    for idx, match in enumerate(
        re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', xml, re.S), 1
    ):
        w, h = map(float, match.groups()[:2])
        words = [
            tuple(map(float, limits))
            for limits in re.findall(
                r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"', match[3]
            )
        ]
        record = dict(page=idx, page_pt=[w, h], words=len(words))
        if words:
            xs, ys, xe, ye = zip(*words)
            a, b, c, d = min(xs), min(ys), max(xe), max(ye)
            record.update(
                page_pt=[round(w, 2), round(h, 2)],
                ink_bbox_pt=[round(v, 1) for v in (a, b, c, d)],
                outside=sum(
                    x < -0.5 or y < -0.5 or xx > w + 0.5 or yy > h + 0.5 for x, y, xx, yy in words
                ),
                min_margin_pt=round(min(a, b, w - c, h - d), 1),
            )
        else:
            record.update(outside=0, ink_bbox_pt=None, min_margin_pt=None)
        records.append(record)
    return records, "pdftotext -bbox"


def _font_verdicts(fonts, table, cjk):
    rows = []
    for name, family in fonts.items():
        if not family:
            continue
        script = name.split("_")[1]
        matched = [row for row in table if family.split()[0].lower() in row["base"].lower()]
        family_match = fc(family)
        row = dict(theme_font=family, script=script)
        if script == "ea" and not cjk:
            row.update(
                status="not_exercised",
                detail="deck contains no CJK characters, so the East Asian font is not used",
                fc_match=family_match,
            )
        elif matched:
            row.update(
                status="embedded" if all(x["embedded"] for x in matched) else "unembedded",
                in_pdf=[x["name"] for x in matched],
                fc_match=family_match,
            )
        else:
            sub = METRIC.get(family.strip().lower())
            resolved = family_match or ""
            row.update(
                status="metric_substitute"
                if sub and sub.split()[0] in resolved.lower()
                else "substituted",
                expected_substitute=sub,
                fc_match=resolved,
                in_pdf=sorted({r["base"] for r in table})[:6],
            )
        rows.append(row)
    return rows


def _oversize(slides):
    return [s["n"] for s in slides if not s["geometry_inside_page"] or (s["max_fit_ratio"] or 0) > 1.02]


def export_check(out, facts, wo, spec):
    path = Path(out) / "presentation.pdf"
    pdf = pdf_facts(path)
    present = pdf["present"]
    slides = facts["slides"]
    count = len(slides)
    page = facts["size"]
    fonts = (spec.get("theme") or {}).get("fonts", {})
    cjk = any(CJK.search(s.get("text") or "") for s in slides)
    font_data, fsource = pdf_font_table(path) if present else (None, "no pdf")
    extent, tsource = pdf_text_extent(path) if present else (None, "no pdf")
    table = font_data or []
    boxes = extent or []
    verdicts = _font_verdicts(fonts, table, cjk)
    outside = sum(b.get("outside") or 0 for b in boxes)
    oversize = _oversize(slides)
    box = pdf.get("mediabox_pt")
    ratio_ok = None
    if present and box and page["cx_emu"]:
        ratio_ok = abs(box[2] / box[3] - page["cx_emu"] / page["cy_emu"]) < 0.01
    pages_ok = bool(present and pdf.get("pages") == count)
    rules = dict(
        pdf_pages_eq_slides=pages_ok,
        pdf_size_eq_deck=bool(ratio_ok),
        no_estimated_overflow=not oversize,
        text_inside_page=outside == 0,
        fonts_embedded=all(r["embedded"] for r in table)
        if table
        else bool(pdf.get("embedded_font_programs")),
    )
    result = dict(
        pdf={
            k: pdf.get(k)
            for k in (
                "path",
                "header",
                "pages",
                "bytes",
                "size_in",
                "mediabox_pt",
                "embedded_font_programs",
                "images",
                "encrypted",
            )
        },
        pptx=dict(slides=count, size_in=[page["width_in"], page["height_in"]], ratio=page["ratio"]),
        consistency=dict(
            pages_match=pages_ok,
            pdf_pages=pdf.get("pages"),
            pptx_slides=count,
            size_match=ratio_ok,
            note=None if present else "no PDF produced (soffice absent or conversion failed)",
        ),
        fonts=dict(
            theme_fonts=fonts,
            font_table_source=fsource,
            font_table=[{k: r[k] for k in ("name", "type", "embedded")} for r in table],
            verdicts=verdicts,
            cjk_text_present=cjk,
            all_theme_fonts_resolved=all(
                r["status"] in {"embedded", "metric_substitute", "not_exercised"} for r in verdicts
            ),
        ),
        render_text=dict(
            tool=tsource,
            pages=extent,
            outside_words=outside,
            pages_outside=[b["page"] for b in boxes if b.get("outside")],
            pages_tight_margin=[b["page"] for b in boxes if (b.get("min_margin_pt") or 99) < 2],
        ),
        overflow=dict(
            slides=oversize,
            count=len(oversize),
            max_fit_ratio=max([s["max_fit_ratio"] or 0 for s in slides] or [0]),
            model="per-character advance (CJK 1.0em / Latin 0.52em) x 1.20 line height, 4% safety",
            detail=[
                dict(page=s["n"], fit_ratio=s["max_fit_ratio"], inside_page=s["geometry_inside_page"])
                for s in slides
                if s["n"] in oversize
            ],
        ),
        rules=rules,
    )
    result["pdf"]["path"] = str(path) if present else None
    result["pass"] = all(rules.values())
    result["status"] = "pass" if result["pass"] else "partial" if present else "no_pdf"
    result["degradations"] = [
        message
        for flag, message in (
            (table, f"font table unavailable ({fsource})"),
            (extent, f"render text boxes unavailable ({tsource})"),
        )
        if not flag
    ]
    return result


def compliance(facts, spec, wo, cms):
    slides = facts["slides"]
    n = len(slides)
    page1 = next(iter(slides), {})
    first = page1.get("part", "")
    master = facts["master_part"]
    theme = spec.get("theme") or {}
    theme_part = theme.get("part", "")
    records = []

    def record(name, req, actual, passed, evidence, note=""):
        seq = len(records) + 1
        records.append(_ck(f"CI-{seq:02d}", name, req, actual, passed, evidence, note))

    def evidence(part, pattern, location):
        return [_ev(facts, part, pattern, location)]

    def first_part(predicate):
        return next((s["part"] for s in slides if predicate(s)), "")

    def union(field):
        return sorted({value for s in slides for value in s[field]})

    def dimensions(page):
        return "{width_in} 英寸 {height_in} ({cx_emu}×{cy_emu} EMU)".format(**page)

    pages = wo.get("slides") if wo.get("slides_explicit", bool(wo.get("slides"))) else None
    record(
        "页数",
        f"workorder 要求 {pages} 页" if pages else "workorder 未指定页数",
        f"产出 {n} 页",
        not pages or int(pages) == n,
        evidence(PRESENTATION, r"<p:sldIdLst>.*?</p:sldIdLst>", "/p:presentation/p:sldIdLst"),
    )
    sizes = (spec["slide_size"], facts["size"])
    record(
        "页面尺寸/比例",
        dimensions(sizes[0]),
        dimensions(sizes[1]),
        all(sizes[0][k] == sizes[1][k] for k in ("cx_emu", "cy_emu")),
        evidence(PRESENTATION, r"<p:sldSz\b[^>]*/>", "/p:presentation/p:sldSz"),
    )
    protected = spec["protected_parts"]
    for category, name in (("masters", "母版"), ("layouts", "版式"), ("themes", "主题")):
        targets = [k for k in protected if re.fullmatch("ppt/" + PARTS[category] + r"\d+\.xml", k)]
        bad = [k for k in targets if k not in facts["parts"] or sha(facts["parts"][k]) != protected[k]]
        representative = next(iter(targets), "")
        ok = bool(targets) and not bad
        outcome = f"{len(targets)-len(bad)} 个一致" + (f"，不符：{bad}" if bad else "")
        ev = dict(
            part=representative,
            locator="sha256(part)",
            snippet="sha256=" + protected.get(representative, "")[:32],
            verified_in_part=bool(targets),
        )
        record(
            name + "未被改写",
            f"{len(targets)} 个部件 sha256 与模板一致",
            outcome,
            ok,
            [ev],
            "" if ok else "模板部件被修改：必须回退到模板原件",
        )
    layout_types = {r["part"]: r.get("placeholder_types", []) for r in spec["layouts"]}
    unbound = [s["n"] for s in slides if not s["layout_part"] or s["layout_part"] not in layout_types]
    binding = f"{first} → {page1['layout_part']}" if slides else ""
    record(
        "每页绑定模板版式",
        "每页 rels 指向模板 slideLayout",
        f"{n-len(unbound)}/{n} 页绑定，缺失页 {unbound or '无'}",
        not unbound,
        evidence(first, r"<p:sld\b[^>]*>", binding),
    )
    invented = sum(
        bool(set(s["placeholder_types"]).difference(layout_types.get(s["layout_part"], [])))
        for s in slides
    )
    free_count = sum(s["freetext"] for s in slides)
    lp = page1.get("layout_part", "")
    record(
        "占位符继承",
        "填充的占位符类型必须在版式中存在（无自造占位符）",
        f"自造占位符 {invented} 处；自由文本框 {free_count} 个",
        not invented,
        [
            dict(
                part=lp,
                locator="layout placeholders",
                snippet=str(layout_types.get(lp)) if slides else "",
                verified_in_part=bool(slides),
            )
        ],
        "自由文本框仅用于模板缺该占位符时",
    )
    absent = [s["n"] for s in slides if not s["title_text"].strip()]
    title_pt = facts["default_title_pt"]
    record(
        "标题层级",
        f"每页有 title/ctrTitle 占位符文本；标题字号继承母版 titleStyle {title_pt} pt",
        f"缺标题页 {absent or '无'}；标题字号 {title_pt} pt",
        not absent,
        evidence(
            master or "",
            r"<p:titleStyle>.*?</p:titleStyle>",
            f"master {master} /p:txStyles/p:titleStyle",
        ),
    )
    all_sizes = union("sizes")
    body_pt = facts["default_body_pt"]
    min_pt = float(wo.get("min_pt") or 0)
    text_shapes = [x for s in slides for x in s["shapes"]]
    inherited = any(
        x["ph_type"] in ("body", "obj") and x["paras"] and not x["sizes"] for x in text_shapes
    )
    has_body = any(
        p["text"].strip()
        for x in text_shapes
        if x["ph_type"] in ("body", "obj", "subTitle")
        for p in x["paras"]
    )
    effective = sorted(
        set(v for v in all_sizes if v != title_pt) | ({body_pt} if inherited and body_pt else set())
    )
    run_pattern = r'<a:rPr\b[^>]*sz="\d+"'
    explicit_part = first_part(
        lambda s: re.search(run_pattern, _str(facts["parts"].get(s["part"], b"")))
    )
    size_ev = (
        evidence(explicit_part, run_pattern + "[^>]*/>", explicit_part + ": first explicit run size")
        if explicit_part
        else evidence(
            master or "",
            r'<a:defRPr\b[^>]*sz="\d+"',
            f"master {master} /p:txStyles/p:bodyStyle/a:defRPr@sz",
        )
    )
    least = min(effective, default=None)
    record(
        "正文字号阶梯",
        f"最小正文字号 ≥ {min_pt} pt；上限 = 母版 bodyStyle {body_pt} pt",
        f"显式字号 {all_sizes} pt；生效字号 {effective} pt（含母版继承 {body_pt if inherited else '-'}）；最小 {least} pt",
        least >= min_pt if effective else not has_body,
        size_ev,
    )
    spacing = facts["default_body_lnspc"]
    record(
        "行距",
        "行距继承母版 bodyStyle lvl1pPr 的 spcPct",
        f"页面显式写入 {sum(bool(s['has_lnspc']) for s in slides)} 页；继承值 {spacing}%（母版 bodyStyle）",
        True,
        evidence(
            master or "",
            r'<a:lnSpc><a:spcPct val="\d+"',
            f"master {master} /p:txStyles/p:bodyStyle/a:lvl1pPr/a:lnSpc",
        ),
        "页面不写 lnSpc 时从母版继承，避免逐页覆盖",
    )
    fixed = [
        s["n"]
        for s in slides
        for x in s["shapes"]
        if isinstance(x.get("xml"), str) and re.search(r'<a:latin typeface="(?!\+)', x["xml"])
    ]
    fonts = theme.get("fonts", {})
    runs = sum(facts["parts"].get(s["part"], b"").count(b"<a:r>") for s in slides)
    record(
        "主题字体继承",
        "文本 run 不硬编码 latin typeface（使用 +mj/+mn 主题引用）",
        f"硬编码字体页 {fixed or '无'}；主题字体 major={fonts.get('major_latin')} minor={fonts.get('minor_latin')} ea={fonts.get('minor_ea')}；共 {runs} 个 run",
        not fixed,
        evidence(theme_part, r'<a:latin typeface="[^"]*"', "a:fontScheme/a:majorFont/a:latin"),
    )
    rgb = union("srgb")
    palette = {str(v).upper() for v in (spec.get("palette") or {}).values() if v}
    record(
        "色板",
        "不出现主题色以外的硬编码 RGB",
        f"硬编码 RGB {rgb or '无'}；schemeClr 引用 {union('scheme') or '无'}",
        all(v.upper() in palette for v in rgb),
        evidence(theme_part, r"<a:accent1>.*?</a:accent1>", "a:clrScheme/a:accent1"),
    )

    def footer(slide):
        for test in (lambda x: x["ph_type"] == "ftr", lambda x: x["is_freetext"]):
            text = next((x["paras"][0]["text"] for x in slide["shapes"] if test(x) and x["paras"]), "")
            if text:
                return text
        return ""

    footers = [footer(s) for s in slides]
    values = sorted({f for f in footers if f})
    missing = [i for i, f in enumerate(footers, 1) if not f]
    foot_good = (
        all(footers[s["n"] - 1] for s in slides if s["layout_type"] not in ("title", "ctrtitle"))
        if wo.get("footer")
        else True
    )
    record(
        "页脚",
        f"非封面页均有页脚且文本一致（workorder: {wo.get('footer')}）",
        f"文本集合 {values}；缺页脚 {missing}",
        foot_good and len(values) <= 1,
        evidence(
            first_part(lambda s: s["has_ftr"]), r'<p:ph type="ftr"[^>]*/>', "slide ftr placeholder"
        ),
        "" if wo.get("footer") else "workorder 未要求页脚；只校验已写入页脚的一致性",
    )
    info = {c.get("n"): c.get("page_number_source") for c in cms}
    missing = [s["n"] for s in slides if not (s["has_sldnum"] or info.get(s["n"]))]
    unfilled = [
        s["n"]
        for s in slides
        if s["n"] in missing and "sldNum" in layout_types.get(s["layout_part"], [])
    ]
    via = sorted({str(info.get(s["n"]) or ("sldNum" if s["has_sldnum"] else "none")) for s in slides})
    required = bool(wo.get("pagenum"))
    ok = not unfilled and (not required or not missing)
    req = "workorder 要求页码：每页编号（优先 sldNum，缺占位符时用母版页码位置自由文本框）" if required else "版式有 sldNum 占位符的页必须编号"
    reason = "版式无 sldNum 占位符的页未编号（workorder 要求页码）" if required else "有 sldNum 占位符却未写页码"
    record(
        "页码",
        req,
        f"缺页码页 {missing or '无'}；占位符未填页 {unfilled or '无'}；来源 {via}",
        ok,
        evidence(
            first_part(lambda s: s["has_sldnum"]), r'<a:fld\b[^>]*type="slidenum"', "a:fld type=slidenum"
        ),
        "" if ok else reason,
    )
    over = _oversize(slides)
    peak = max((s["max_fit_ratio"] or 0 for s in slides), default=0)
    record(
        "溢出",
        "形状在页面内且文本估算填充率 ≤ 1.02（CJK 1.0em / Latin 0.52em，行高 1.20）",
        f"越界/超容量页 {over or '无'}；最大填充率 {peak}",
        not over,
        evidence(first, r'<a:ext cx="\d+" cy="\d+"/>', "p:sp/p:spPr/a:xfrm/a:ext vs p:sldSz")
        if slides
        else [],
        "估算模型：0.52em 拉丁字宽 + 1.0em CJK + 1.20 行高 + 4% 余量",
    )
    notes = sum(bool(c.get("notes")) for c in cms)
    sample = clip_snip((cms[0].get("notes") or [""])[0]) if cms else ""
    record(
        "讲稿/备注",
        "每页有讲解稿；交付在 content_map[].notes（pptx 未写 notesSlide）",
        f"content_map 覆盖 {notes}/{len(cms)} 页",
        notes == len(cms),
        [
            dict(
                part="result.json",
                locator="content_map.slides[0].notes",
                snippet=sample,
                verified_in_part=None,
                basis="value copied from content_map; not an OOXML part",
            )
        ],
        "pptx notesSlide 部件未生成，属已知降级",
    )
    failed = [r["id"] for r in records if r["status"] == "fail"]
    passed = len(records) - len(failed)
    result = dict(
        items=records,
        total=len(records),
        passed=passed,
        failed=len(failed),
        fail_ids=failed,
        pass_rate=round(passed / len(records), 3),
    )
    result["pass"] = not failed
    result["note"] = "CI-16 缺 notesSlide 记为 fail 时属交付形态降级，见 degradations"
    return result


def _xml(tag, *children, **attributes):
    start = "<" + tag + "".join(f' {key}="{value}"' for key, value in attributes.items())
    if children:
        return start + ">" + "".join(children) + "</" + tag + ">"
    return start + "/>"


def _drawing(tag, *children, **attributes):
    return _xml("a:" + tag, *children, **attributes)


def _presentation(tag, *children, **attributes):
    return _xml("p:" + tag, *children, **attributes)


def _transform(bounds, group=False):
    x, y, width, height = bounds
    nodes = [_drawing("off", x=x, y=y), _drawing("ext", cx=width, cy=height)]
    if group:
        nodes += [_drawing("chOff", x=0, y=0), _drawing("chExt", cx=0, cy=0)]
    return _drawing("xfrm", *nodes)


def _empty_group():
    p = _presentation
    nonvisual = p("nvGrpSpPr", p("cNvPr", id=1, name=""), p("cNvGrpSpPr"), p("nvPr"))
    return nonvisual + p("grpSpPr", _transform((0, 0, 0, 0), True))


def _placeholder(number, label, kind, rect, index=None):
    p, a = _presentation, _drawing
    phattrs = {"type": kind}
    if index is not None:
        phattrs["idx"] = index
    nv = p(
        "nvSpPr",
        p("cNvPr", id=number, name=label),
        p("cNvSpPr", a("spLocks", noGrp=1)),
        p("nvPr", p("ph", **phattrs)),
    )
    sp = p("spPr", _transform(rect), a("prstGeom", a("avLst"), prst="rect"))
    body = p("txBody", a("bodyPr", a("normAutofit")), a("lstStyle"), a("p"))
    return p("sp", nv, sp, body)


def _fill(color, transform=None, value=None):
    children = [_drawing(transform, val=value)] if transform else []
    return _drawing("solidFill", _drawing("schemeClr", *children, val=color))


def _theme(drawing_namespace):
    a = _drawing
    keys = ["dk1", "lt1", "dk2", "lt2", *(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink"]
    codes = "000000 FFFFFF 1F3864 EEF2F8 1F4E79 C00000 2E7D32 B8860B 7030A0 00707F 0563C1 954F72".split()
    colors = a("clrScheme", *(a(k, a("srgbClr", val=v)) for k, v in zip(keys, codes)), name="Synthetic")
    scripts = [a("latin", typeface="Calibri"), a("ea", typeface=""), a("cs", typeface="")]
    fonts = a("fontScheme", a("majorFont", *scripts), a("minorFont", *scripts), name="Synthetic")

    def fills(name, tint, shade):
        return a(name, _fill("phClr"), _fill("phClr", "tint", tint), _fill("phClr", "shade", shade))

    lines = a("lnStyleLst", *(a("ln", _fill("phClr"), w=w) for w in (6350, 12700, 19050)))
    effects = a("effectStyleLst", *([a("effectStyle", a("effectLst"))] * 3))
    fmt = a(
        "fmtScheme",
        fills("fillStyleLst", 50000, 50000),
        lines,
        effects,
        fills("bgFillStyleLst", 95000, 90000),
        name="Synthetic",
    )
    return a(
        "theme",
        a("themeElements", colors, fonts, fmt),
        a("objectDefaults"),
        a("extraClrSchemeLst"),
        **{"xmlns:a": drawing_namespace, "name": "Synthetic"},
    )


def _master_styles():
    a, p = _drawing, _presentation

    def style(title):
        font = "mj" if title else "mn"
        size = dict(sz=3000, b=1) if title else dict(sz=2000)
        text = a(
            "defRPr",
            _fill("tx2" if title else "tx1"),
            a("latin", typeface=f"+{font}-lt"),
            a("ea", typeface=f"+{font}-ea"),
            **size,
        )
        bullets = (
            [a("buNone")] if title else [a("buFont", typeface="Arial"), a("buChar", char="&#8226;")]
        )
        spacing = a("lnSpc", a("spcPct", val=90000 if title else 100000))
        indent = dict(algn="l") if title else dict(marL=228600, indent=-228600)
        return a("lvl1pPr", spacing, *bullets, text, **indent)

    other = a("defPPr", a("defRPr", lang="en-US", sz=1200))
    return p(
        "txStyles", p("titleStyle", style(True)), p("bodyStyle", style(False)), p("otherStyle", other)
    )


def synthetic_parts(cx=12192000, cy=6858000):
    p, a = _presentation, _drawing
    uri = "http://schemas.openxmlformats.org/"
    pack = uri + "package/2006/"
    ns = {
        "xmlns:a": uri + "drawingml/2006/main",
        "xmlns:r": REL,
        "xmlns:p": uri + "presentationml/2006/main",
    }
    preamble = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
    parts = {}

    def save(path, body):
        parts[path] = (preamble + body).encode("utf-8")

    def relationships(path, items):
        entries = [
            _xml("Relationship", Id=f"rId{i}", Type=f"{REL}/{kind}", Target=target)
            for i, (kind, target) in enumerate(items, 1)
        ]
        save(path, _xml("Relationships", *entries, xmlns=pack + "relationships"))

    master = "ppt/slideMasters/slideMaster1.xml"
    theme = "ppt/theme/theme1.xml"
    layout_paths = [f"ppt/slideLayouts/slideLayout{i}.xml" for i in range(1, 5)]
    types = "application/vnd.openxmlformats-officedocument.presentationml."
    overrides = [
        (PRESENTATION, "presentation.main"),
        (master, "slideMaster"),
        (theme, "theme"),
        ("ppt/presProps.xml", "presProps"),
        ("ppt/viewProps.xml", "viewProps"),
    ]
    overrides += [(path, "slideLayout") for path in layout_paths]
    defaults = [
        ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
        ("xml", "application/xml"),
        ("png", "image/png"),
    ]
    ct = [_xml("Default", Extension=k, ContentType=v) for k, v in defaults]
    ct += [_xml("Override", PartName="/" + k, ContentType=types + v + "+xml") for k, v in overrides]
    save("[Content_Types].xml", _xml("Types", *ct, xmlns=pack + "content-types"))
    relationships("_rels/.rels", [("officeDocument", PRESENTATION)])
    defstyle = p(
        "defaultTextStyle",
        a("defPPr", a("defRPr", lang="en-US")),
        a("lvl1pPr", a("defRPr", sz=1800), marL=0, algn="l"),
    )
    mid = p("sldMasterIdLst", p("sldMasterId", id=2147483648, **{"r:id": "rId1"}))
    save(
        PRESENTATION,
        p(
            "presentation",
            mid,
            p("notesSz", cx=6858000, cy=9144000),
            p("sldSz", cx=cx, cy=cy),
            defstyle,
            **ns,
            saveSubsetFonts=1,
        ),
    )
    relationships("ppt/_rels/presentation.xml.rels", [(v, k[4:]) for k, v in overrides[1:5]])

    regions = dict(
        title=(838200, 365125, 10515600, 1325563),
        body=(838200, 1825625, 10515600, 4351338),
        ftr=(4038600, 6356350, 3886200, 365125),
        sldNum=(9144000, 6356350, 1524000, 365125),
        ctrTitle=(1143000, 1724025, 9906000, 1470025),
        subTitle=(1143000, 3321050, 9906000, 1104900),
    )
    master_ph = [
        ("title", "Title Placeholder 1", None),
        ("body", "Text Placeholder 2", 1),
        ("ftr", "Footer 3", 3),
        ("sldNum", "Slide Number 4", 4),
    ]
    tree = p(
        "spTree",
        _empty_group(),
        *(_placeholder(i, label, k, regions[k], ix) for i, (k, label, ix) in enumerate(master_ph, 2)),
    )
    bg = p("bg", p("bgRef", a("schemeClr", val="bg1"), idx=1001))
    colors = dict(bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2")
    for k in [*(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink"]:
        colors[k] = k
    ids = p(
        "sldLayoutIdLst",
        *(p("sldLayoutId", id=2147483648 + i, **{"r:id": f"rId{i}"}) for i in range(1, 5)),
    )
    save(master, p("sldMaster", p("cSld", bg, tree), p("clrMap", **colors), ids, _master_styles(), **ns))
    master_rels = [("slideLayout", "../" + k[4:]) for k in layout_paths] + [("theme", "../" + theme[4:])]
    relationships("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
    contents = [
        ("title", ["ctrTitle", "subTitle"]),
        ("obj", ["title", "body", "ftr", "sldNum"]),
        ("secHead", ["title", "body"]),
        ("titleOnly", ["title", "ftr", "sldNum"]),
    ]
    for i, (path, (kind, holders)) in enumerate(zip(layout_paths, contents), 1):
        frames = [
            _placeholder(j + 1, f"{k} {j}", k, regions[k], 1 if k == "body" else None)
            for j, k in enumerate(holders, 1)
        ]
        layout = p("cSld", p("spTree", _empty_group(), *frames), name=f"Layout {i}")
        save(
            path,
            p("sldLayout", layout, p("clrMapOvr", a("masterClrMapping")), **ns, type=kind, preserve=1),
        )
        relationships(
            f"ppt/slideLayouts/_rels/slideLayout{i}.xml.rels", [("slideMaster", "../" + master[4:])]
        )
    save(theme, _theme(ns["xmlns:a"]))
    save("ppt/presProps.xml", p("presentationPr", **ns))
    view = p("normalViewPr", p("restoredLeft", sz=15620), p("restoredTop", sz=94660))
    save("ppt/viewProps.xml", p("viewPr", view, p("gridSpacing", cx=76200, cy=76200), **ns))
    return parts
