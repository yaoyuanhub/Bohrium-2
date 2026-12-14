#!/usr/bin/env python3
"""从模板版式和原文装配可编辑演示文稿，记录逐页证据与导出检查。"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback
import zipfile

H = Path(__file__).resolve().parent
T0 = time.time()
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CTB = "application/vnd.openxmlformats-officedocument.presentationml."
MIME = {ext: "image/" + ("jpeg" if ext == "jpg" else ext) for ext in ("png", "jpeg", "jpg", "gif", "bmp")}
_RELNS = "http://schemas.openxmlformats.org/package/2006/relationships"
HDR = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<Relationships xmlns="{_RELNS}">%s</Relationships>'
_PRES = "ppt/presentation.xml"
_PRELS = "ppt/_rels/presentation.xml.rels"
_TYPES = "[Content_Types].xml"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, H.joinpath(fname))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V, SP, RP = [_load("_run_" + stem, stem + ".py") for stem in ("verify", "spec", "reports")]
LOG = RP.Log(Path(os.getenv("OUTPUT_DIR", "/app/output"), "run.log"))


def log(stage, msg, level="INFO"):
    try:
        LOG(stage, msg, level)
    except Exception:
        return


def clip(s, n=200):
    line = " ".join(str(s).split())
    return line if len(line) <= n else line[:n - 1] + "…"


def rj(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def wj(p, o):
    target = Path(p)
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(json.dumps(o, indent=2, ensure_ascii=False), encoding="utf-8")


def nk(k):
    return re.sub("[^0-9a-z]", "", str(k).lower())


def dfind(o, names, d=None, dep=0):
    keys = {nk(x) for x in names} if dep == 0 else names
    if dep > 7 or not isinstance(o, (list, dict)):
        return d
    children = o
    if isinstance(o, dict):
        for key, value in o.items():
            if nk(key) in keys and value not in (None, "", [], {}):
                return value
        children = o.values()
    for child in children:
        match = dfind(child, keys, dep=dep + 1)
        if match not in (None, "", [], {}):
            return match
    return d


def discover(inp, a):
    root = Path(inp)
    order = {".md": 0, ".markdown": 0, ".txt": 1, ".docx": 2, ".pdf": 3, ".tex": 4}
    cp = root / "case.json"
    if not cp.exists():
        cp = next(iter(sorted(root.rglob("case*.json"))), None)
    found = dict(template=None, deck=None, paper=None, workorders=[], figures=[], docs=[],
                 case=rj(cp) if cp else None, case_path=str(cp) if cp else None)
    decks = []
    for item in sorted(root.rglob("*"), key=str):
        suffix = item.suffix.lower()
        if suffix in (".pptx", ".potx"):
            decks.append(item)
        elif suffix in order:
            found["docs"].append(item)
        elif suffix[1:] in MIME and "logo" not in item.name.lower():
            found["figures"].append(item)
        elif suffix == ".json" and item.name.lower() != "case.json":
            info = rj(item)
            if isinstance(info, dict) and dfind(info, ("mode", "slidecount", "totalslidecount", "totalslides")) is not None:
                found["workorders"].append((str(item), info))

    def candidate(explicit, words, default, missing):
        if explicit:
            path = Path(explicit)
            return path if path.exists() else missing
        return next((p for p in decks if any(w in p.name.lower() for w in words)), default)

    first = next(iter(decks), None)
    template = candidate(a.template, "template master layout theme brand style".split(), first, first)
    found["template"] = template
    found["deck"] = candidate(a.deck, "start deck draft current original source".split(), template, template)
    found["docs"].sort(key=lambda item: (order[item.suffix.lower()], -item.stat().st_size))
    found["paper"] = next(iter(found["docs"]), None)
    return found


def wo_parse(d, txt):
    records = [d["case"]] if d["case"] else []
    records.extend(value for _, value in d["workorders"])
    names = {"mode": ("mode", "requestedmode", "taskmode"), "slides": ("totalslidecount", "slidecount", "totalslides"),
             "source_preservation": ("sourcepreservation", "preserveallsource", "fullsource"),
             "template_inheritance": ("templateinheritance", "inheritmaster"), "footer": ("footertext", "footer"),
             "pagenum": ("pagenumberrequired", "shownumber"), "min_pt": ("minfontpt", "minfontsize"),
             "audience": ("audience", "targetaudience")}
    options = {key: dfind(records, aliases) for key, aliases in names.items()}
    count = options["slides"]
    options["slides_explicit"] = count not in (None, "", [], {})
    if not isinstance(count, (float, int)):
        try:
            count = int(re.sub("[^0-9]", "", str(count or "")) or 0)
        except (ValueError, TypeError):
            count = None
    if not count:
        match = re.search(r"(\d{1,2})\s*(?:-|–|to)?\s*(?:slides?|pages?|页)", txt or "", flags=re.I)
        count = int(match[1]) if match else 10
    options.update(slides=count, mode=str(options["mode"] or "create").lower())
    try:
        options["min_pt"] = float(options["min_pt"] or 12)
    except (ValueError, TypeError):
        options["min_pt"] = 12.0
    return options


def doc_title(d, txt):
    meta = dfind(d["case"], ("title", "papertitle", "documenttitle", "casename"))
    if not meta:
        for line in txt.splitlines():
            heading = line.strip().lstrip("#").strip()
            if 15 <= len(heading) <= 140 and re.search(r"[^\d\W]", heading):
                return clip(heading, 110)
        meta = Path(d["paper"]).stem if d["paper"] else "Academic Report"
    return clip(meta, 110)


def _capture(pattern, string, default=None):
    m = re.search(pattern, string, flags=re.S)
    return m[1] if m else default


def ph_blocks(xml):
    parsed = []
    for shape in re.findall(r"<p:sp>(.*?)</p:sp>", xml, re.S):
        attrs = _capture(r"<p:ph\b([^>/]*)/>", shape)
        if attrs is None:
            continue
        start = re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"', shape)
        size = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', shape)
        rect = None
        if start and size:
            x, y = map(int, start.groups())
            w, h = map(int, size.groups())
            rect = x, y, x + w, y + h
        parsed.append(dict(type=_capture(r'type="([^"]+)"', attrs, "body"),
                           idx=_capture(r'idx="([^"]+)"', attrs, "0"), name="", rect=rect))
    return parsed


def _text(parts, name):
    return parts[name].decode("utf-8", errors="replace")


def _slide_targets(parts):
    targets = dict(re.findall(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', _text(parts, _PRELS)))
    return [targets[k] for k in re.findall(r'<p:sldId [^>]*r:id="([^"]+)"', _text(parts, _PRES))
            if targets.get(k)]


def scan(parts):
    deck = dict(size=(12192000, 6858000), layouts=[], master_sha256={}, theme_sha256={}, theme={},
                body_sz=18.0, slide_parts=[], parse_notes=[])
    size = re.search(r'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', _text(parts, _PRES))
    if size:
        deck["size"] = tuple(map(int, size.groups()))
    def members(expr):
        return sorted(name for name in parts if re.fullmatch(expr, name))
    inherited = {}
    for part in members(r"ppt/slideMasters/slideMaster\d+\.xml"):
        deck["master_sha256"][part] = sha(parts[part])
        xml = _text(parts, part)
        for slot in ph_blocks(xml):
            inherited.setdefault((slot["type"], slot["idx"]), slot["rect"])
        nominal = _capture(r'<p:bodyStyle>.*?<a:defRPr sz="(\d+)"', xml)
        if nominal:
            deck["body_sz"] = int(nominal) / 100
    deck["master_phs"] = [dict(type=t, idx=i, rect=r) for (t, i), r in inherited.items() if r]
    for part in members(r"ppt/slideLayouts/slideLayout\d+\.xml"):
        xml = _text(parts, part)
        slots = ph_blocks(xml)
        for slot in slots:
            if slot["rect"] is None:
                t = slot["type"]
                slot["rect"] = inherited.get((t, slot["idx"])) or inherited.get((t, "0"))
        deck["layouts"].append(dict(part=part, name=_capture(r'<p:cSld(?:\s+name="([^"]*)")?', xml) or part,
                                    type=_capture(r'<p:sldLayout\b[^>]*type="([^"]*)"', xml, "").lower(),
                                    phs=slots, has={s["type"] for s in slots}))
    themes = members(r"ppt/theme/theme\d+\.xml")
    if themes:
        name = themes[0]
        theme = SP.parse_theme(name, _text(parts, name))
        deck["theme_sha256"][name] = sha(parts[name])
        fonts = {p + "_" + v: theme["fonts"].get(p + "_" + v, "") for v in ("latin", "ea", "cs")
                 for p in ("major", "minor")}
        deck["theme"] = dict(part=name, **fonts, palette_size=len(theme.get("color_scheme") or {}), name=theme.get("name"))
    for target in _slide_targets(parts):
        target = target.lstrip("/")
        if target:
            deck["slide_parts"].append(target if target.startswith("ppt/") else "ppt/" + target.replace("../", ""))
    return deck


def pick_layout(inv, role):
    def score(layout):
        types, tag = layout["has"], layout["type"]
        has_title = "title" in types
        body = bool(types.intersection(("obj", "body"))) and has_title
        if role == "title":
            return 90 if "ctrTitle" in types else 70 if tag in ("title", "ctrtitle") else 45 if has_title else -1
        if role == "section":
            return 92 if tag in ("sechead", "sectionheader") else 60 if body else 30
        if role == "picture":
            return 95 if "pic" in types else 72 if body or tag.startswith("pic") else -1
        value = 82 if body or (has_title and "subTitle" in types) else 40 if has_title else -1
        return value - 20 * (tag in ("twoobj", "twobj"))

    layouts = inv["layouts"]
    winner = max(layouts, key=score, default=None)
    if winner is None or score(winner) < 0:
        return next((l for l in layouts if {"ctrTitle", "title"} & l["has"]), next(iter(layouts), None))
    return winner


def band(inv, g0=0.22, g1=0.86):
    w, h = inv["size"]
    return int(w * .08), int(h * g0), int(w * .92), int(h * g1)



def render(sp, lay, inv, wo, i, footer):
    nodes, filled, images = [], [], []
    meta = dict(filled=filled, freetext=0, overflow=False, body_pt=None,
                footer=None, footer_source=None, page_number_text=None, page_number_source=None, media=images)

    def slot(*types):
        slots = (lay or {}).get("phs") or []
        return next((q for q in slots if q["type"] in types), None)

    def add_field(ph, paragraphs):
        nodes.append(V.sp(len(nodes) + 2, ph, paragraphs))
        filled.append({k: ph[k] for k in ("type", "idx", "name")})

    def report(problem):
        sp["deviation"] = "; ".join(filter(None, (sp["deviation"], problem)))

    for name, types in (("title", ("ctrTitle", "title")), ("sub", ("subTitle",))):
        box = slot(*types)
        if box and sp[name]:
            add_field(box, V.body_xml([sp[name]], None, False))
    items, body = list(sp["bullets"]), slot("body", "obj")
    if items:
        if body:
            pt, lines, meta["overflow"] = V.fit(items, body["rect"], wo["min_pt"], inv["body_sz"])
            meta["body_pt"] = pt
            trimmed = sum(x != y for x, y in zip(items, lines))
            if trimmed:
                report(f"text_trimmed_to_fit:{trimmed}")
            add_field(body, V.body_xml(lines, pt if pt < inv["body_sz"] else None, True))
        else:
            report("body_placeholder_absent")
    if sp["fig"]:
        path = Path(sp["fig"])
        try:
            data = path.read_bytes()
        except Exception:
            data = None
        if data:
            ph = slot("pic")
            rect = (ph or {}).get("rect") or band(inv, g1=.72)
            rect = V.fit_rect(rect, *(V.img_dims(data) or (16, 9)))
            nodes.append(V.pic(len(nodes) + 2, rect, "rId2", ph, path.name))
            ext = path.suffix.lower().lstrip(".").replace("jpeg", "jpg")
            images.append((f'fig{i}.{ext if ext in MIME else "png"}', data))
        else:
            report("figure_unreadable")
    bottom = band(inv, .875, .965)
    if footer:
        ph = slot("ftr")
        meta["footer"] = footer
        if ph:
            add_field(ph, V.body_xml([footer]))
            meta["footer_source"] = "ftr_placeholder"
        else:
            nodes.append(V.tb(len(nodes) + 2, bottom, V.body_xml([footer])))
            meta.update(footer_source="freetext", freetext=1)
            report("footer_placeholder_absent")
    ph = slot("sldNum")
    if ph or wo.get("pagenum"):
        meta["page_number_text"] = str(i)
        if ph:
            add_field(ph, V.pnum_p(i))
            meta["page_number_source"] = "sldNum"
        else:
            rect = next((q.get("rect") for q in (inv.get("master_phs") or []) if q.get("type") == "sldNum"), None)
            rect = rect or (int(inv["size"][0] * .75), *bottom[1:])
            nodes.append(V.tb(len(nodes) + 2, rect, V.pnum_p(i)))
            meta["page_number_source"] = "freetext"
            meta["freetext"] += 1
            report("page_number_freetext_layout_without_sldnum")
    return V.sld_xml("".join(nodes)), meta


def rp(part):
    parent, leaf = part.rsplit("/", 1)
    return f"{parent}/_rels/{leaf}.rels"


def _relation(rid, kind, target):
    return f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"/>'


def rels_doc(items):
    return HDR % "".join(_relation(*item) for item in items)


def ct_add(x, part, ct):
    target = f'PartName="/{part}"'
    return x if target in x else x.replace("</Types>", f'<Override {target} ContentType="{ct}"/></Types>')


def ct_default(x, ext):
    ext = ext.lower()
    if ext in MIME and f'Extension="{ext}"' not in x:
        return x.replace("</Types>", f'<Default Extension="{ext}" ContentType="{MIME[ext]}"/></Types>')
    return x


def set_ids(x, inner):
    payload = f"<p:sldIdLst>{inner}</p:sldIdLst>"
    xml, changes = re.subn(r"<p:sldIdLst(?:\s*/>|>.*?</p:sldIdLst>)", lambda _: payload, x, count=1, flags=re.S)
    return xml if changes else x.replace("</p:presentation>", payload + "</p:presentation>")


def pack(parts, path):
    with zipfile.ZipFile(path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in parts:
            archive.writestr(name, parts[name])


def _relationships(parts):
    return re.findall(r"<Relationship\b[^>]*/>", _text(parts, _PRELS))


def strip_slides(parts):
    obsolete = set()
    for target in _slide_targets(parts):
        name = "ppt/" + target.lstrip("/").replace("../", "")
        obsolete.update((name, rp(name)))
    manifest = _text(parts, _TYPES)
    for name in obsolete:
        parts.pop(name, None)
        manifest = re.sub(r'<Override PartName="/' + re.escape(name) + r'"[^>]*/>', "", manifest)
    parts[_TYPES] = manifest.encode()
    remaining = (element for element in _relationships(parts) if re.search(r'Type="[^"]*/slide"', element) is None)
    parts[_PRELS] = (HDR % "".join(remaining)).encode()
    parts[_PRES] = set_ids(_text(parts, _PRES), "").encode()


def build_slides(parts, inv, pages, wo, footer):
    previous = [int(m[1]) for name in parts if (m := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name))]
    existing_ids = [int(n) for n in re.findall(r'Id="rId(\d+)"', _text(parts, _PRELS))]
    rel_xml = _relationships(parts)
    slide_ids, content, metadata = [], [], []
    for pos, page in enumerate(pages, 1):
        layout = pick_layout(inv, page["role"])
        page["layout"] = layout["part"] if layout else None
        slide, info = render(page, layout, inv, wo, page["n"], footer)
        metadata.append(info)
        filename = f"slide{max(previous, default=0) + pos}.xml"
        part = f"ppt/slides/{filename}"
        parts[part] = slide.encode()
        links = []
        if layout:
            links.append(("rId1", NS_R + "/slideLayout", "../slideLayouts/" + Path(layout["part"]).name))
        for index, (name, binary) in enumerate(info["media"], 2):
            parts[f"ppt/media/{name}"] = binary
            links.append((f"rId{index}", NS_R + "/image", f"../media/{name}"))
        parts[rp(part)] = rels_doc(links).encode()
        rid = f"rId{max(existing_ids) + pos}"
        rel_xml.append(_relation(rid, NS_R + "/slide", "slides/" + filename))
        slide_ids.append(f'<p:sldId id="{255 + pos}" r:id="{rid}"/>')
        content.append(dict(n=page["n"], role=page["role"], layout_id=page["layout"], layout_name=(layout or {}).get("name"),
                            placeholders_filled=info["filled"], claim=clip(page["claim"], 220), evidence=page["evidence"],
                            freetextbox_count=info["freetext"], deviation=page["deviation"],
                            body_pt=info["body_pt"], overflow=info["overflow"], notes=page["notes"],
                            page_number_source=info.get("page_number_source"), footer_source=info.get("footer_source")))
    parts[_PRELS] = (HDR % "".join(rel_xml)).encode()
    parts[_PRES] = set_ids(_text(parts, _PRES), "".join(slide_ids)).encode()
    return content, metadata


def export(out, npages, res):
    directory = Path(out).resolve()
    pdf = directory / "presentation.pdf"
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    log("export", f"engine={binary or 'none'} target={pdf}")
    if binary:
        args = [binary, "--headless", "--norestore", "--convert-to", "pdf", "--outdir", str(directory),
                str(directory / "presentation.pptx")]
        try:
            process = subprocess.run(args, env={**os.environ, "HOME": str(directory / "_home")}, timeout=300,
                                     capture_output=True)
            log("export", f"soffice rc={process.returncode} stdout={clip(process.stdout.decode('utf-8','replace'), 120)}")
        except Exception as error:
            res["degradations"].append(dict(stage="pdf_export", detail=str(error)[:160]))
            log("export", f"soffice exception: {str(error)[:120]}", "ERROR")
    if not pdf.exists() or not pdf.read_bytes().startswith(b"%PDF-"):
        res["degradations"].append(dict(stage="pdf_export", fallback="no pdf artifact",
                                        detail="conversion failed" if binary else "soffice absent"))
        return None
    if shutil.which("pdftoppm"):
        preview = directory / "preview"
        preview.mkdir(exist_ok=True)
        try:
            subprocess.run(["pdftoppm", "-png", "-r", "50", "-f", "1", "-l", str(min(3, npages)), str(pdf),
                            str(preview / "slide")], capture_output=True, timeout=240)
        except Exception:
            pass
    return dict(path=str(pdf), engine="libreoffice-headless", bytes=pdf.stat().st_size)



def _subset(record, keys):
    return {key: record[key] for key in keys.split()}


def _artifact(path):
    return dict(path=str(path), sha256=sha(path.read_bytes()))


def _inputs(d, res):
    files = [(d["template"], "template"), (d["deck"], "starting_deck"), (d["paper"], "paper")]
    files.extend((path, "workorder") for path, _ in d["workorders"])
    files.append((d["case_path"], "case"))
    for path, kind in files:
        if path and Path(path).exists():
            path = Path(path)
            data = path.read_bytes()
            res["sources"].append(dict(id=path.name, path=str(path), kind=kind, bytes=len(data), sha256=sha(data)))


def _base_package(d, out, res):
    base = d["deck"] if d["deck"] and Path(d["deck"]).exists() else d["template"]
    if base and Path(base).exists():
        try:
            with zipfile.ZipFile(base) as source:
                parts = {k: source.read(k) for k in source.namelist()}
            if _PRES in parts:
                return parts, base, False
            res["exceptions"].append(dict(code="template_incomplete", detail="no ppt/presentation.xml in package"))
        except Exception as error:
            res["exceptions"].append(dict(code="template_unreadable", detail=str(error)[:160]))
    base = out / "_synthetic_template.pptx"
    parts = SP.synthetic_parts()
    SP.write_parts(parts, base)
    res["degradations"].append(dict(stage="template", fallback="built-in synthetic skeleton package",
                                    detail="no readable organizer template; master/layout/theme are synthetic, so template inheritance cannot be credited"))
    res["pending_human"].append("supply the organizer template .pptx for real template inheritance")
    log("template", f"no readable template -> synthetic skeleton package ({base.name})", "WARN")
    return parts, base, True


def _source(d):
    best, engine = "", "none"
    files = ([d["paper"]] if d["paper"] else []) + d["docs"]
    for item in files:
        if item and Path(item).exists():
            text, method = V.read_any(item)
            if len(text) > len(best):
                best, engine = text, method
            if len(best) >= 1500:
                break
    return best, engine


def _conformance(wo, pages, metas):
    roles = {p["role"] for p in pages}
    checks = dict(mode=wo["mode"], slide_count_required=wo["slides"], slide_count_actual=len(pages))
    checks.update(_subset(wo, "source_preservation template_inheritance"))
    checks.update(min_font_pt=wo["min_pt"], footer_text_required=wo["footer"], page_numbers_required=wo["pagenum"],
                  page_roles={name: role in roles for name, role in (("title","title"),("outline","outline"),
                                                                       ("figure","picture"),("conclusion","closing"))},
                  footer_source=sorted({m["footer_source"] for m in metas if m["footer_source"]}),
                  page_numbers_filled=any(m["page_number_text"] for m in metas))
    return checks


def run(a, out, res, case):
    d = discover(a.input, a)
    brief = Path(a.input, "task.md")
    hint = brief.read_text("utf-8", errors="replace")[:3000] if brief.exists() else ""
    wo = wo_parse(d, hint + str(dfind(case or {}, ("taskinstruction",), "")))
    if a.slides:
        wo.update(slides=a.slides, slides_explicit=True)
    res["workorder_echo"] = _subset(wo, "mode slides source_preservation template_inheritance footer pagenum min_pt")
    _inputs(d, res)
    parts, base, synthetic = _base_package(d, out, res)
    text, engine = _source(d)
    inv = scan(parts)
    res["exceptions"].extend(dict(code="template_parse_note", detail=note) for note in inv["parse_notes"])
    theme = inv["theme"]
    log("template", f"masters={len(inv['master_sha256'])} layouts={len(inv['layouts'])} theme={theme.get('part')} "
                    f"body={inv['body_sz']:.0f}pt ea={theme.get('minor_ea') or 'none'}")
    spec = SP.build_spec(parts, base)
    spec["template"]["kind"] = "synthetic" if synthetic else "case_template"
    spec["workorder"] = dict(slides=wo["slides"], footer=wo["footer"], min_pt=wo["min_pt"],
                             page_numbers=wo["pagenum"], mode=wo["mode"])
    spec["layout_map_note"] = "per-page layout binding is appended after the deck is packed"
    spec_path = out / "template_spec.json"
    wj(spec_path, spec)
    size = spec["slide_size"]
    log("template_spec", f"slide={size['cx_emu']}x{size['cy_emu']} {size['ratio']} parts={spec['counts']['layouts']} "
                         f"protected={len(spec['protected_parts'])} (written)")
    labels = V.labels(len(re.findall("[一-鿿]", text[:6000])) > 60)
    pages, sections = V.page_specs(d, wo, text, doc_title(d, text), labels)
    if not sections:
        res["exceptions"].append(dict(code="no_source_text", action="title-only deck",
                                      detail=f"no extractable sentences ({engine})"))
        res["pending_human"].append("supply a text-extractable paper (pdf text layer / md / docx)")
    strip_slides(parts)
    rows, metas = build_slides(parts, inv, pages, wo, clip(wo["footer"], 60) if wo["footer"] else None)
    pptx = out / "presentation.pptx"
    pack(parts, pptx)
    count = len(pages)
    log("pack", f"wrote {pptx.name} ({pptx.stat().st_size} bytes, {count} slides)")
    guard = SP.guard(pptx, base, spec)
    drift = guard.get("drift")
    log("guard", f"checked={guard['checked_parts']} drift={drift or 'none'} verified={guard.get('verified')}",
        "WARN" if drift else "INFO")
    if drift:
        res["degradations"].append(dict(stage="template_guard", detail=f"{len(drift)} protected part(s) drifted; restored from {Path(base).name}"))
    exported = None if a.no_pdf else export(out, count, res)
    ctx = dict(required_slides=wo["slides"], mode=wo["mode"], **_subset(inv, "master_sha256 theme_sha256"),
               fonts=theme, pages=[{**_subset(page, "n title"), **_subset(m, "overflow body_pt footer page_number_text freetext")}
                                  for page, m in zip(pages, metas)])
    wj(out / "run_context.json", ctx)
    checks = V.check(out, ctx)
    checks["workorder_conformance"] = _conformance(wo, pages, metas)
    res["compliance_checks"] = checks
    res["editable_source"] = dict(path=str(pptx), format="pptx", slides=count, mode=wo["mode"],
                                  template=dict(path=str(base), **_subset(inv, "master_sha256 theme_sha256"),
                                                layouts_used=sorted({row["layout_id"] for row in rows if row["layout_id"]})),
                                  sha256=sha(pptx.read_bytes()), bytes=pptx.stat().st_size)
    res["content_map"] = dict(slides=rows)
    preview = out / "preview"
    n_png = len(list(preview.glob("*.png")))
    consistency = checks.get("pptx_pdf_consistency")
    res["export_artifact"] = dict(pdf=dict(path=str(out / "presentation.pdf") if exported else None,
                                           engine=(exported or {}).get("engine"), pages=(consistency or {}).get("pdf_pages"),
                                           bytes=(out / "presentation.pdf").stat().st_size if exported else None),
                                  png=dict(path=str(preview) if n_png else None, count=n_png), consistency=consistency)
    bindings = SP.layout_map(spec, rows)
    spec.update(layout_map=bindings, layout_map_status="resolved", layout_map_summary=dict(
        pages=len(bindings), distinct_layouts=len({b["layout_part"] for b in bindings}),
        invented_placeholders=sum(len(b["invented_placeholders"]) for b in bindings)))
    spec["pass"] = None
    wj(spec_path, spec)
    facts = SP.analyze_deck(pptx, spec)
    fmt = SP.compliance(facts, spec, wo, rows)
    fmt.update(template=Path(base).name, template_kind=spec["template"]["kind"])
    if synthetic:
        fmt["note"] = "deck built on the synthetic fallback package; CI-03..CI-06 certify internal consistency only"
    fmt["generated"] = RP.now()
    fmt_path = out / "format_compliance.json"
    wj(fmt_path, fmt)
    expo = SP.export_check(out, facts, wo, spec)
    wj(out / "export_check.json", expo)
    log("compliance", f"{fmt['passed']}/{fmt['total']} pass, fail={fmt['fail_ids'] or 'none'}")
    log("export_check", f"pdf={expo['status']} pages={(expo['pdf'] or {}).get('pages')} "
                        f"match={expo['rules']['pdf_pages_eq_slides']} overflow={expo['overflow']['count']}")
    res["template_spec"] = dict(**_artifact(spec_path), **_subset(spec, "slide_size counts"), theme_fonts=spec.get("theme_fonts"),
                                palette_size=len(spec.get("palette") or {}), protected_parts=len(spec.get("protected_parts") or {}),
                                layout_map_pages=len(bindings), layout_map_summary=spec["layout_map_summary"])
    res["format_compliance"] = dict(**_artifact(fmt_path), **_subset(fmt, "total passed failed fail_ids pass_rate pass"),
                                    items=[_subset(c, "id item status actual") for c in fmt["items"]])
    res["export_check"] = expo
    res["rollback"] = dict(strategy=guard.get("strategy"), source_of_truth=Path(base).name,
                           protected_parts=spec.get("protected_parts"), checked=guard.get("checked_parts"),
                           **{k: guard.get(k) for k in ("drift", "repaired", "verified", "method")},
                           manual_path=["compare sha256 of protected parts against template_spec.protected_parts",
                                        "unzip -p <template> <protected part> to extract the pristine part",
                                        "rerun scripts/main.py --input <in> --output <out> --template <template>"],
                           level="template parts auto-restored; page level = idempotent rerun")
    report = RP.page_diff(out / "page_diff.md", dict(cms=rows, facts=facts, spec=spec, wo=wo,
                          paper_name=Path(d["paper"]).name if d["paper"] else None, source_text=text,
                          pptx=str(pptx), case_id=res.get("case_id"), export_check=expo, format_compliance=fmt,
                          rollback=guard, compliance_checks=checks, footers=[m["footer"] for m in metas],
                          out=str(out), pkg=str(H.parent), default_body_pt=inv["body_sz"]))
    res["page_diff"] = _subset(report, "path sha256 pages rows quote_hit quote_miss deviations")
    log("page_diff", f"pages={report['pages']} evidence={report['evidence_rows']} "
                     f"hit={report['quote_hit']} miss={report['quote_miss']}")
    sizes = sorted({m["body_pt"] for m in metas if m["body_pt"]})
    res["changes"] = [
        dict(what="template_slides_replaced", detail=f"{len(inv['slide_parts'])} template slide part(s) removed, {count} page(s) on template layouts"),
        dict(what="font_ladder", detail=f"body sizes {sizes} pt (nominal {inv['body_sz']:.0f}, floor {wo['min_pt']:.0f})"),
        dict(what="notes_delivery", detail="speaker notes in content_map[].notes")]
    concerns = res["uncertainty"]
    if any(p["role"] == "picture" and not p["evidence"] for p in pages):
        concerns.append("figure without a verbatim caption in the source text")
    if any(s["inferred"] for s in sections):
        concerns.append("section headings inferred from paragraph text")
    if engine in ("none", "", "no-pdf-text-tool", "unreadable"):
        concerns.append(f"source text extraction quality low ({engine})")
    if not fmt["pass"]:
        concerns.append("format compliance items failed: " + ", ".join(fmt["fail_ids"]) + " (see format_compliance.json)")
    if not expo.get("pass"):
        concerns.append(f"export/render check not clean: {expo['status']}")
    if report["quote_miss"]:
        res["pending_human"].append(f"{report['quote_miss']} deck claim(s) not verified verbatim against the source")
    if synthetic:
        concerns.append("deck uses a synthetic master/layout/theme: the organizer template was not read")
    success = all((checks.get("pass"), exported, fmt["pass"], expo.get("pass"), not synthetic, not res["errors"]))
    res["status"] = "ok" if success else "partial"



def finish(out, res, case):
    contract = dfind(case, ("outputcontract", "resultcontract", "outputschema"))
    fields = []
    if isinstance(contract, (list, dict)):
        for key in contract:
            field = key if isinstance(contract, dict) else str(key)
            fields.append(field)
            res.setdefault(field, contract[key] if isinstance(contract, dict) else None)
    for key in "case_id status editable_source export_artifact content_map compliance_checks exceptions".split():
        res.setdefault(key, None)
    res["output_contract_fields"] = fields
    res["runtime"] = dict(seconds=round(time.time() - T0, 2), stdlib_only=True,
                          external_tools={name: bool(shutil.which(name)) for name in
                                          ("soffice", "libreoffice", "pdftoppm", "pdftotext")})
    wj(Path(out, "result.json"), res)


def _version(out, res):
    ctx = dict(out=str(out), pkg=str(H.parent), case_id=res.get("case_id"),
               runtime=dict(seconds=round(time.time() - T0, 2), started=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0))),
               spec=dict(protected_parts=(res.get("rollback") or {}).get("protected_parts") or {},
                         rollback_note="auto guard on protected template parts; manual path = rerun with --template"),
               format_compliance=res.get("format_compliance") or {})
    entry = RP.version_history(out / "version_history.md", ctx)
    res["version_history"] = _subset(entry, "path sha256 versions artifacts rollback")
    log("version_history", f"versions={entry['versions']} written")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fit paper content into a real .pptx template: editable deck, rendered PDF, per-slide evidence map, conformance report.",
        epilog="Writes presentation.pptx, presentation.pdf, template_spec.json, format_compliance.json, page_diff.md, version_history.md, export_check.json, run.log, result.json under --output. Exit code is always 0.")
    parser.add_argument("--input", default=os.getenv("INPUT_DIR", "/input"), help="case input directory")
    parser.add_argument("--output", default=os.getenv("OUTPUT_DIR", "/app/output"), help="output directory")
    parser.add_argument("--template", help="explicit template .pptx")
    parser.add_argument("--deck", help="explicit starting deck .pptx (defaults to the template)")
    parser.add_argument("--slides", type=int, help="override target slide count")
    parser.add_argument("--no-pdf", action="store_true", help="skip PDF export")
    args = parser.parse_args(argv)
    out = Path(args.output).resolve()
    out.mkdir(exist_ok=True, parents=True)
    try:
        LOG.__init__(out / "run.log")
    except Exception:
        pass
    log("main.start", f"argv={sys.argv[1:] if argv is None else argv}")
    log("main.init", f"input={Path(args.input).resolve()} output={out} python={sys.version.split()[0]}")
    res = dict(case_id=None, status="partial", task="slides-04", editable_source=None, export_artifact=None,
               content_map=dict(slides=[]), compliance_checks={}, exceptions=[], sources=[], uncertainty=[],
               pending_human=[], errors=[], degradations=[], changes=[], runtime={})
    target = out / "result.json"
    wj(target, res)
    case = rj(Path(args.input, "case.json"))
    if not isinstance(case, dict):
        case = None
    if case:
        res["case_id"] = case.get("case_id") or dfind(case, ("caseid",))
        wj(target, res)
    try:
        run(args, out, res, case)
    except Exception:
        stack = traceback.format_exc()
        res.update(status="partial")
        res["errors"].append(dict(stage="run", detail=stack[-1200:]))
        log("run", stack[-300:], "ERROR")
    if res.get("page_diff"):
        try:
            _version(out, res)
        except Exception:
            res["errors"].append(dict(stage="version_history", detail=traceback.format_exc()[-500:]))
    try:
        finish(out, res, case)
        res["run_log"] = dict(path=str(LOG.path), lines=len(LOG.lines), stages=LOG.summary()["stages"])
        wj(target, res)
        log("main.done", f"status={res.get('status')} seconds={time.time()-T0:.2f}")
    except Exception:
        res["errors"].append(dict(stage="finish", detail=traceback.format_exc()[-600:]))
        try:
            wj(target, res)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

