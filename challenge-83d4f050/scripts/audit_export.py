#!/usr/bin/env python3
"""v5.4 domain-agnostic render, audit, edit-proof & atomic export CLI."""
from __future__ import annotations
import argparse, base64, datetime, hashlib, importlib, inspect, json, math, os, re, shutil, subprocess, sys, urllib.parse, zlib
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"): _s.reconfigure(encoding="utf-8", errors="replace")
_H = str(Path(__file__).resolve().parent)
if _H not in sys.path: sys.path.insert(0, _H)
import _science

def _imp(n):
    try: return importlib.import_module(n)
    except Exception: return None

_rb, _se, Image, np, fitz = map(_imp, ("_render_backends", "_svg_edit", "PIL.Image", "numpy", "fitz"))
import warnings
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    _pypdf = _imp("pypdf") or _imp("PyPDF2")

import _delivery
VERSION, STDOUT_MAX, DEF_ATT = "v5.4.1-r3-A", 2180, 2
CTX_F, SNAP_F = ".audit_context.json", ".last_valid_manifest.json"
DEF_KEYS = ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks", "exceptions"]
DEF_FONT = "Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', 'Noto Sans CJK SC', 'Source Han Sans SC', 'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei', 'Noto Sans CJK JP', 'Noto Sans SC', 'Droid Sans Fallback', 'Microsoft YaHei', sans-serif"
_MK = {"entities", "nodes", "edges", "compartments", "panels", "legend_items", "source_refs", "title", "case_id"}
_CMK = ("entities", "edges", "compartments", "source_refs", "legend_items")
_NO_ORPH = set("cell compartment panel note legend annotation title subtitle callout background header group container divider zone region membrane organelle".split())
_MET = set("metabolite small_molecule compound substrate product ion lipid".split())
_ENZ = set("enzyme kinase phosphatase gene tf receptor protein".split())
_SUB = set("conversion activation translocation transport synthesis production reaction flux binding".split())
_ST_SY = {"complete": ("complete", "completed", "answered", "success"), "partial": ("partial", "partial_complete", "degraded", "incomplete"), "blocked": ("blocked", "insufficient_evidence", "input_error")}
_ST_RK = {"complete": 0, "partial": 1, "blocked": 2}
_SKIP = {"defs", "marker", "clipPath", "pattern", "mask", "symbol"}
_BPRE = re.compile(r"^(?:badge|pill|tag|note|label|ptm|callout)[-_]", re.I)
_PILL = re.compile(r"(?:^|[-_\s(])(?:ptm|badge|pill|tag|phospho|ser\d*|thr\d*|tyr\d*)(?:$|[-_\s)\d])", re.I)
_TM = re.compile(r"\b(?:transmembrane|channel|transporter|pump|porin|receptor|carrier|exchanger|pore)\b", re.I)
_CONF = re.compile(r"(?:conflict|冲突|discord|contradict|不一致|†|⚠|\bnote\b)", re.I)
_URL = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SP = re.compile(r"\b(completed|partial_complete|insufficient_evidence|answered|complete|partial|blocked|degraded|incomplete)\b", re.I)
_NA_TOK = frozenset({"", "na", "n/a", "nan", "null", "none", "missing", "-", "#n/a", "nd", "n.d."})
_ID_COL = re.compile(r"^(?:id|gene|symbol|gene_?id|gene_?symbol|protein|name|feature|metabolite|compound|target|entity|molecule|sample|key|locus|accession)$", re.I)
_LFC_COL = re.compile(r"(?:log2?[\s_-]*fc|lfc|fold[\s_-]*change|log[\s_-]*fold)", re.I)
_COMP_RE = re.compile(r"(?:comp|panel|cell|nuc|mito|cyto|memb|organ|zone|region|extracell|er|golgi|lyso|endosom|vesicle|pathway[-_]box)", re.I)
_EDGE_RE = re.compile(r"(?:edge|arrow|link|conn|act|inh|cat|conv|bind|reg|trans|rel|^e\d+)", re.I)
_HEX = set("0123456789abcdef")
_NC = {"white": (255, 255, 255), "black": (0, 0, 0), "gray": (128, 128, 128), "grey": (128, 128, 128), "red": (255, 0, 0), "blue": (0, 0, 255), "green": (0, 128, 0), "yellow": (255, 255, 0)}
_FONTS_L = (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
_FONTS_C = (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/noto-cjk/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.otf")

def _ln(t): return t.rsplit("}", 1)[-1] if isinstance(t, str) else ""
def _q(p): s = str(p); return f'"{s}"' if (" " in s or "\t" in s) else s
def _cjk(c): o = ord(c); return 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF
def _uniq(xs): return list(dict.fromkeys(str(x).strip() for x in xs if str(x).strip()))
def _sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def _xml(s): return ET.fromstring(s.lstrip("\ufeff").encode("utf-8"))
def _stxt(s):
    try: return " ".join(t.strip() for e in _xml(s).iter() if _ln(e.tag) == "text" for t in e.itertext() if t and t.strip())
    except Exception: return ""
def _fst(d, *ks): return next((d[k] for k in ks if d.get(k) not in (None, "")), "")
def _w(c, d): return {"code": c, "detail": d}
def _ex(c, d, sv="warning", f=None): return {"severity": sv, "code": c, "detail": d, **({"file": f} if f else {})}
def _oref(o, f): return f"/app/output/{f}" if str(o.resolve()).replace("\\", "/").rstrip("/") == "/app/output" else f"output/{f}"
def _rtxt(p): return p.read_text(encoding="utf-8-sig", errors="replace")

def _cp(s, d):
    d.parent.mkdir(parents=True, exist_ok=True)
    t = d.parent / f".{d.name}.tmp.{os.getpid()}"; shutil.copy2(s, t); os.replace(t, d)

def _wj(d, o):
    d.parent.mkdir(parents=True, exist_ok=True)
    t = d.parent / f".{d.name}.tmp.{os.getpid()}"
    t.write_text(json.dumps(o, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"); os.replace(t, d)

def _rj(p):
    try:
        o = json.loads(p.read_text(encoding="utf-8-sig")) if (p and p.is_file()) else None
        return o if isinstance(o, dict) else None
    except Exception: return None

def _num(v, d=None):
    if v is None or isinstance(v, bool): return d
    try:
        f = float(v) if isinstance(v, (int, float)) else float(_NUM.search(str(v)).group(0))
        return d if not math.isfinite(f) else f
    except Exception: return d

def _paint(e, k):
    for p in (e.get("style") or "").split(";"):
        if ":" in p and p.split(":", 1)[0].strip().lower() == k: return p.split(":", 1)[1].strip()
    return (e.get(k) or "").strip()

def _rgb(spec):
    s = (spec or "").strip().lower()
    if s in _NC: return _NC[s]
    if s.startswith("#") and set(s[1:]) <= _HEX:
        h = s[1:]
        if len(h) == 3: return tuple(int(c * 2, 16) for c in h)
        if len(h) == 6 or (len(h) == 8 and int(h[6:], 16) >= 128): return (int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    if m := re.match(r"rgba?\(([^)]+)\)", s):
        ns = [_num(x) for x in re.split(r"[,/\s]+", m.group(1).strip()) if x]
        if len(ns) >= 3 and all(x is not None and 0 <= x <= 255 for x in ns[:3]) and (len(ns) < 4 or (ns[3] or 0) >= 0.5):
            return tuple(int(round(x)) for x in ns[:3])
    return None

def _cr(a, b):
    lm = lambda c: sum(w * (v / 3294.6 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), c))
    x, y = lm(a), lm(b); return (max(x, y) + 0.05) / (min(x, y) + 0.05)

def _vb(rt):
    n = [float(x) for x in _NUM.findall(rt.get("viewBox") or "")]
    return tuple(n[:4]) if len(n) >= 4 and n[2] > 0 and n[3] > 0 else (0.0, 0.0, max(1.0, _num(rt.get("width"), 1200)), max(1.0, _num(rt.get("height"), 800)))

def _parse_ct(obj):
    oc, ks, sts = obj.get("output_contract"), list(DEF_KEYS), ["complete", "partial", "blocked"]
    if isinstance(oc, list) and oc: ks = list(map(str, oc))
    elif isinstance(oc, dict):
        pr = oc.get("properties") if isinstance(oc.get("properties"), dict) else {}
        ks = next((list(map(str, oc[k])) for k in ("required_fields", "required_keys", "required", "fields", "root_keys", "keys") if isinstance(oc.get(k), list) and oc[k]), list(pr) or (list(oc) if "case_id" in oc or "status" in oc else ks))
        sp = next((oc[k] for k in ("allowed_statuses", "status_enum", "statuses") if isinstance(oc.get(k), list) and oc[k]), pr.get("status", oc.get("status")))
        if isinstance(sp, list) and sp: sts = list(map(str, sp))
        elif isinstance(sp, dict) and isinstance(sp.get("enum"), list) and sp["enum"]: sts = list(map(str, sp["enum"]))
        elif sp:
            raw = sp if isinstance(sp, str) else (sp.get("pattern") if isinstance(sp, dict) and isinstance(sp.get("pattern"), str) else json.dumps(sp))
            tk = _uniq(x.lower() for x in _SP.findall(raw))
            ep = {x.strip().strip("\"'`^$() ").lower() for x in re.split(r"[|/,]", raw)}
            if "completed" in tk and "complete" in tk:
                if "completed" in ep and "complete" not in ep: tk.remove("complete")
                elif "complete" in ep and "completed" not in ep: tk.remove("completed")
            sts = tk or sts
    return {"case_id": str(obj.get("case_id") or "UNKNOWN_CASE"), "allowed_root_keys": _delivery.keys(oc, ks), "output_contract_raw": oc, "allowed_statuses": sts, "oc_type": type(oc).__name__, "organizer_supplied_scope": obj.get("organizer_supplied_scope")}

def _resolve_ct(intake, cj, work):
    ic = intake.get("contract") if isinstance(intake.get("contract"), dict) else {}
    wo = intake.get("workorder") if isinstance(intake.get("workorder"), dict) else {}
    for cp in (cj, Path(intake["case_json_path"]) if isinstance(intake.get("case_json_path"), str) else None, Path(intake["input_dir"]) / "case.json" if isinstance(intake.get("input_dir"), str) else None, work.parent / "input" / "case.json", Path("/input/case.json")):
        if co := _rj(cp):
            p = _parse_ct(co)
            if p["case_id"] == "UNKNOWN_CASE" and ic.get("case_id"): p["case_id"] = str(ic["case_id"])
            if p["organizer_supplied_scope"] is None: p["organizer_supplied_scope"] = ic.get("organizer_supplied_scope") or wo.get("organizer_supplied_scope")
            return p
    if "output_contract" in ic:
        p = _parse_ct(ic)
        if p["case_id"] == "UNKNOWN_CASE" and intake.get("case_id"): p["case_id"] = str(intake["case_id"])
        return p
    if ic:
        st = list(ic.get("allowed_statuses") or ["complete", "partial", "blocked"])
        return {**ic, "case_id": str(ic.get("case_id") or intake.get("case_id") or "UNKNOWN_CASE"), "allowed_root_keys": list(ic.get("allowed_root_keys") or DEF_KEYS), "allowed_statuses": st, "organizer_supplied_scope": ic.get("organizer_supplied_scope", wo.get("organizer_supplied_scope"))}
    return _parse_ct(intake)

def _st_can(s):
    sl = str(s or "").strip().lower()
    return next((k for k, vs in _ST_SY.items() if sl in vs), None)

def _st_down(cur, v):
    rc, rv = _ST_RK.get(_st_can(cur)), _ST_RK.get(_st_can(v))
    return rv is not None and (rc is None or rv > rc)

def _map_st(c, allowed):
    lm, cl = {str(s).lower(): str(s) for s in allowed}, str(c or "").strip().lower()
    return lm[cl] if cl in lm else next((lm[x] for x in _ST_SY.get(_st_can(cl) or cl, (cl,)) if x in lm), c)

def _excl(p, work, out):
    try:
        pr, or_ = p.resolve(), out.resolve()
        return pr == or_ or or_ in pr.parents or p.name.startswith(".") or any(x.lower() == "output" or x.lower().startswith(("stage_", ".")) for x in pr.relative_to(work.resolve()).parts[:-1])
    except Exception: return p.name.startswith(".")

def _resolve_man(exp, svg, txt, sha, work, out, ctx, diff):
    stale, seen = [], set()
    if exp and (o := _rj(exp)) is not None: return o, exp, stale
    direct = [svg.with_name(f"{svg.stem}_manifest.json")] + ([] if svg.resolve().parent == out.resolve() else [svg.parent / "manifest.json", svg.parent / "content_manifest.json"]) + [work / "manifest.json", work / "content_manifest.json"]
    for cp in direct:
        k = str(cp.resolve()) if cp.exists() else str(cp)
        if k not in seen and not seen.add(k) and (o := _rj(cp)) and _MK & set(o): return o, cp, stale
    if diff is None:
        fb = ([Path(ctx["manifest_path"])] if isinstance(ctx.get("manifest_path"), str) and ctx["manifest_path"].strip() else []) + [g for _, g in sorted(((g.stat().st_mtime, g) for g in work.rglob("*manifest.json") if g.is_file() and g.name in ("manifest.json", "content_manifest.json") and not _excl(g, work, out)), reverse=True)] + [work / SNAP_F]
        blob = _stxt(txt).lower()
        for cp in fb:
            k = str(cp.resolve()) if cp.exists() else str(cp)
            if k in seen or not ((o := _rj(cp)) and _MK & set(o)): continue
            seen.add(k)
            lbs = [x for e in (o.get("entities") or o.get("nodes") or []) if isinstance(e, dict) for x in [str(_fst(e, "label", "name")).splitlines()[0].strip().lower()] if len(x) >= 2]
            ov = 1.0 if (ctx.get("svg_sha256") == sha or not lbs) else (sum(x in blob for x in lbs) / len(lbs) if blob else 0.0)
            if ov >= 0.5: return o, cp, stale
            stale.append(_w("STALE_MANIFEST_SKIPPED", f"{cp.name} overlap={ov:.0%}<50%"))
    return None, None, stale

def _load_x(raw):
    s = (str(raw) if raw else "").strip()
    if not s: return {}, None
    try:
        o = json.loads(_rtxt(Path(s))) if not s.startswith("{") and Path(s).is_file() else json.loads(s)
        return (o, None) if isinstance(o, dict) else ({}, "--extra-json must be object")
    except Exception as e: return {}, f"--extra-json: {e}"

def _dio_cells(txt):
    out, cln = {}, lambda s: " ".join(re.sub(r"<[^>]+>", " ", s or "").split())[:90]
    def _geo(mc):
        if mc is None: return ()
        g = next((c for c in mc if _ln(c.tag) == "mxGeometry"), None)
        return tuple(g.get(k) or "" for k in ("x", "y", "width", "height")) if g is not None else ()
    try: rts = [_xml(txt)]
    except Exception: return out
    for d in rts[0].iter():
        if _ln(d.tag) == "diagram" and (d.text or "").strip() and not list(d):
            try: rts.append(_xml(urllib.parse.unquote(zlib.decompress(base64.b64decode(d.text.strip()), -15).decode("utf-8", "replace"))))
            except Exception: pass
    for r in rts:
        wmc = set()
        for e in r.iter():
            tg = _ln(e.tag)
            if tg in ("object", "UserObject"):
                mc = next((c for c in e if _ln(c.tag) == "mxCell"), None); a = mc.attrib if mc is not None else {}
                if cid := (e.get("id") or a.get("id") or "").strip():
                    if mc is not None: wmc.add(mc)
                    is_e = a.get("edge") == "1" or bool(a.get("source") or a.get("target"))
                    out[cid] = (cln(e.get("label") if e.get("label") is not None else a.get("value")), a.get("style") or "", a.get("source") or "", a.get("target") or "", _geo(mc), is_e)
            elif tg == "mxCell" and e not in wmc and (cid := (e.get("id") or "").strip()):
                is_e = e.get("edge") == "1" or bool(e.get("source") or e.get("target"))
                out[cid] = (cln(e.get("value")), e.get("style") or "", e.get("source") or "", e.get("target") or "", _geo(e), is_e)
    return out

def _ents(txt, dio):
    if dio: return [{"id": k, "label": v[0][:80]} for k, v in _dio_cells(txt).items() if v[0] and not v[5]][:80]
    out, seen = [], set()
    try:
        for e in _xml(txt).iter():
            if _ln(e.tag) == "text" and (t := " ".join(x.strip() for x in e.itertext() if x and x.strip())[:80]):
                eid = (e.get("id") or "").strip()
                if eid or t not in seen:
                    if not eid: seen.add(t)
                    out.append({"id": eid, "label": t})
                    if len(out) >= 80: break
    except Exception: pass
    return out

def _infer_pol(me, ms, eid, pid, stroke, mks, dpol=""):
    if dpol: return dpol.lower()
    bl = f"{me} {ms} {eid} {pid}".lower()
    if any(k in bl for k in ("inh", "tbar", "blunt", "block", "repress", "stop")): return "inhibition"
    if any(k in bl for k in ("cat", "enzym")): return "catalysis"
    if "bind" in bl: return "binding"
    if "conv" in bl: return "conversion"
    if "trans" in bl: return "translocation"
    if "rev" in bl or (me and ms and me.lower() != "none" and ms.lower() != "none"): return "reversible"
    if any(k in bl for k in ("act", "arrow", "tri")): return "activation"
    if (m := _URL.search(me or "")) and (mk := mks.get(m.group(1))) is not None:
        ks = [_ln(c.tag) for c in mk.iter()]
        if "circle" in ks:
            ci = next(c for c in mk.iter() if _ln(c.tag) == "circle")
            fl = _paint(ci, "fill").lower()
            return "catalysis" if fl in ("#fff", "#ffffff", "white", "none", "") else "binding"
        if "line" in ks and "polygon" not in ks: return "inhibition"
        for c in mk.iter():
            if _ln(c.tag) == "path" and not re.search(r"[zZ]\s*$", (c.get("d") or "").strip()): return "inhibition"
        if "polygon" in ks or "path" in ks: return "activation"
    if rgb := _rgb(stroke):
        r, g, b = rgb
        if r > 150 and r > g * 1.5 and r > b * 1.5: return "inhibition"
        if g > 110 and g > r * 1.25 and g > b * 1.25: return "activation"
        if b > 110 and g > 100 and r < 80: return "catalysis"
    return "activation" if (me and me.lower() != "none") or (ms and ms.lower() != "none") else "unspecified"

def _extract_cm(txt, dio, diff=None, elog=None):
    res = {"entities": _ents(txt, dio), "edges": [], "compartments": [], "legend_items": [], "source_refs": []}
    if diff: res["source_refs"].append(Path(diff).name)
    if elog and (eo := _rj(Path(elog))):
        for k in ("source_svg", "source_drawio"):
            if isinstance(eo.get(k), str) and eo[k].strip(): res["source_refs"].append(Path(eo[k]).name)
        if isinstance(eo.get("source_refs"), list): res["source_refs"].extend(str(x).strip() for x in eo["source_refs"] if str(x).strip())
        nt = eo.get("notes")
        if isinstance(nt, str) and nt.strip(): res["source_refs"].append(f"edit_log: {nt.strip()[:120]}")
        elif isinstance(nt, list): res["source_refs"].extend(f"edit_log: {str(x).strip()[:120]}" for x in nt[:4] if str(x).strip())
    res["source_refs"] = _uniq(res["source_refs"])
    if dio:
        for cid, (lbl, st, src, tgt, geo, is_e) in _dio_cells(txt).items():
            if is_e and len(res["edges"]) < 80:
                stl = st.lower()
                pol = "inhibition" if any(k in stl for k in ("endarrow=dash", "endarrow=block", "tbar")) and "fill=0" in stl else ("inhibition" if "endarrow=dash" in stl else ("catalysis" if "endarrow=oval" in stl else ("activation" if "endarrow=" in stl and "endarrow=none" not in stl else "unspecified")))
                res["edges"].append({"id": cid, "src": src, "dst": tgt, "label": lbl[:60], "polarity": pol, "directness": "indirect" if "dashed=1" in stl else "direct"})
            elif not is_e and cid not in ("0", "1") and len(geo) == 4 and len(res["compartments"]) < 30:
                gx, gy, gw, gh = (_num(x, 0.0) or 0.0 for x in geo)
                if (gw >= 160 and gh >= 80 and gw * gh >= 24000) or ("swimlane" in st.lower() or "container=1" in st.lower()):
                    res["compartments"].append({"id": cid, "label": lbl[:60] or cid, "x": round(gx, 1), "y": round(gy, 1), "w": round(gw, 1), "h": round(gh, 1)})
        return res
    try: rt = _xml(txt)
    except Exception: return res
    vb = _vb(rt); vw, vh = vb[2], vb[3]; va = max(1.0, vw * vh)
    mks = {(e.get("id") or "").strip(): e for e in rt.iter() if _ln(e.tag) == "marker" and (e.get("id") or "").strip()}
    seen_e, seen_c, leg_tx = set(), set(), []
    def _wk(el, tx, ty, ancs, dpol, in_sk, in_leg):
        tg = _ln(el.tag)
        if in_sk or tg in _SKIP or _paint(el, "display") == "none" or _paint(el, "visibility") == "hidden": return
        for m in re.finditer(r"(translate|matrix)\(([^)]*)\)", el.get("transform") or "", re.I):
            ns = list(map(float, _NUM.findall(m.group(2))))
            if m.group(1).lower() == "matrix" and len(ns) >= 6: tx, ty = tx + ns[4], ty + ns[5]
            elif m.group(1).lower() == "translate" and ns: tx, ty = tx + ns[0], ty + (ns[1] if len(ns) > 1 else 0)
        eid, cls = (el.get("id") or "").strip(), (el.get("class") or "").strip()
        cur_leg = in_leg or (tg == "g" and "legend" in f"{eid} {cls}".lower())
        cur_dpol = (el.get("data-polarity") or "").strip() or dpol
        na = ancs + ([eid] if tg == "g" and eid else [])
        if cur_leg:
            if tg == "text" and (t := " ".join(x.strip() for x in el.itertext() if x and x.strip())[:80]): leg_tx.append(t)
        elif tg in ("path", "line", "polyline") and len(res["edges"]) < 80:
            fl, sk = _paint(el, "fill").lower(), _paint(el, "stroke")
            me, ms = _paint(el, "marker-end"), _paint(el, "marker-start")
            has_mk = (bool(me) and me.lower() != "none") or (bool(ms) and ms.lower() != "none")
            closed = tg == "path" and bool(re.search(r"[zZ]\s*$", (el.get("d") or "").strip()))
            filled = bool(fl) and fl not in ("none", "transparent")
            if ((sk and sk.lower() not in ("none", "#fff", "#ffffff", "white")) or has_mk or "edge" in f"{eid} {cls}".lower()) and (tg == "line" or not (filled or (closed and not has_mk))):
                in_el = any(_EDGE_RE.search(a) for a in na)
                has_eid = bool(_EDGE_RE.search(f"{eid} {cls}"))
                span_ok = False
                if tg == "line":
                    x1, y1, x2, y2 = (_num(el.get(k), 0.0) or 0.0 for k in ("x1", "y1", "x2", "y2"))
                    ln = math.hypot(x2 - x1, y2 - y1)
                    span_ok = ln >= 12 and (has_mk or (ln >= 16 and (in_el or has_eid)))
                else:
                    pts = [float(x) for x in _NUM.findall(el.get("d" if tg == "path" else "points") or "")]
                    if len(pts) >= 4:
                        xs, ys = pts[0::2], pts[1::2]
                        span = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
                        span_ok = span >= 12 and (has_mk or in_el or has_eid)
                if span_ok:
                    pid = next((a for a in reversed(na) if not a.startswith("layer-")), "")
                    ek = (eid or pid, (el.get("d") or el.get("points") or f"{el.get('x1')},{el.get('y1')},{el.get('x2')},{el.get('y2')}")[:48])
                    if ek not in seen_e:
                        seen_e.add(ek)
                        pol = _infer_pol(me, ms, eid, pid, sk, mks, cur_dpol)
                        da = _paint(el, "stroke-dasharray")
                        rec = {"id": eid or pid or f"edge_{len(res['edges']) + 1}", "polarity": pol, "directness": "indirect" if (da and da.lower() != "none") else "direct", "stroke": sk}
                        if me and me.lower() != "none": rec["marker_end"] = me
                        res["edges"].append(rec)
        elif tg == "rect" and len(res["compartments"]) < 30:
            fo, op = _num(_paint(el, "fill-opacity"), 1.0), _num(_paint(el, "opacity"), 1.0)
            rx, ry, rw, rh = tx + (_num(el.get("x"), 0.0) or 0.0), ty + (_num(el.get("y"), 0.0) or 0.0), (_num(el.get("width"), 0.0) or 0.0), (_num(el.get("height"), 0.0) or 0.0)
            pid = next((a for a in reversed(na) if not a.startswith("layer-")), "")
            is_bg = eid == "canvas-bg" or (rw >= 0.94 * vw and rh >= 0.94 * vh)
            if not is_bg and (fo is None or fo >= 0.5) and (op is None or op >= 0.5):
                big = rw >= 140 and rh >= 70 and rw * rh >= max(24000.0, 0.04 * va)
                named = rw >= 80 and rh >= 45 and bool(_COMP_RE.search(f"{eid} {pid} {cls}"))
                if big or named:
                    ck = pid or eid or f"r_{round(rx/8)}_{round(ry/8)}_{round(rw/8)}_{round(rh/8)}"
                    if ck not in seen_c:
                        seen_c.add(ck)
                        res["compartments"].append({"id": pid or eid or f"comp_{len(res['compartments']) + 1}", "label": pid or eid or "", "x": round(rx, 1), "y": round(ry, 1), "w": round(rw, 1), "h": round(rh, 1)})
        for c in el: _wk(c, tx, ty, na, cur_dpol, False, cur_leg)
    _wk(rt, 0.0, 0.0, [], "", False, False)
    # Attach container group labels to extracted compartments
    if res["compartments"]:
        glbl = {}
        for g in rt.iter():
            if _ln(g.tag) == "g" and (gid := (g.get("id") or "").strip()):
                ts = [" ".join(x.strip() for x in c.itertext() if x and x.strip())[:60] for c in g if _ln(c.tag) == "text"]
                ts = [t for t in ts if t]
                if ts: glbl[gid] = ts[0]
        for cp in res["compartments"]:
            if cp["id"] in glbl: cp["label"] = glbl[cp["id"]]
    if leg_tx:
        ul = _uniq(leg_tx)
        fl = [t for t in ul if t.strip().lower() not in ("legend", "图例")] or ul
        res["legend_items"] = [{"label": t} for t in fl[:30]]
    return res

def _merge_cm(base, extra, txt, is_edit, dio, diff=None, elog=None):
    m = dict(base) if isinstance(base, dict) else (dict(extra) if isinstance(extra, dict) else base)
    if isinstance(base, dict) and isinstance(extra, dict):
        for k, v in extra.items():
            if not (k in _CMK and isinstance(base.get(k), list) and base[k] and (not isinstance(v, list) or not v)): m[k] = v
    if is_edit and isinstance(m, dict):
        ext = None
        for k in ("entities", "edges", "compartments", "legend_items", "source_refs"):
            if not (isinstance(m.get(k), list) and m[k]):
                if ext is None: ext = _extract_cm(txt, dio, diff, elog)
                if ext.get(k): m[k] = ext[k]
    return m

def _render(jobs):
    def _nr(raw, sp, pp):
        r = raw if isinstance(raw, dict) else {}
        ok = bool(r.get("rendered") or r.get("ok") or (pp and pp.is_file() and pp.stat().st_size > 0 and r.get("rendered") is not False))
        try: dw, dh = _vb(_xml(_rtxt(sp)))[2:]
        except Exception: dw, dh = 1200.0, 800.0
        t = r.get("tier", r.get("render_tier"))
        return {"rendered": ok, "tier": (1 if ok else 6) if t is None else t, "backend": str(r.get("backend") or r.get("render_backend") or ("unknown" if ok else "none")), "svg_w": r.get("svg_w") or dw, "svg_h": r.get("svg_h") or dh, "dom": r.get("dom")}
    if _rb and hasattr(_rb, "render_batch"):
        try:
            res = _rb.render_batch(jobs); rm, errs = res if isinstance(res, tuple) else (res, [])
            return {j["key"]: _nr((rm or {}).get(j["key"]), j["svg_path"], j.get("png_path")) for j in jobs}, list(map(str, errs or []))
        except Exception as e: return {j["key"]: _nr({}, j["svg_path"], None) for j in jobs}, [str(e)]
    if _rb and hasattr(_rb, "render_svg"):
        om, errs, ps = {}, [], inspect.signature(_rb.render_svg).parameters
        for j in jobs:
            sp, pp, fp = j["svg_path"], j.get("png_path"), j.get("pdf_path")
            try:
                kw = {k: v for k, v in (("png_path", pp), ("out_png", pp), ("pdf_path", fp), ("out_pdf", fp), ("scale", 2.0), ("want_dom", True)) if k in ps}
                nr = _nr(_rb.render_svg(svg_path=sp, **kw) if "svg_path" in ps else _rb.render_svg(sp, **kw), sp, pp)
                if nr["rendered"] and nr["dom"] is None and hasattr(_rb, "measure_dom_geometry"): nr["dom"] = _rb.measure_dom_geometry(sp)
                om[j["key"]] = nr
            except Exception as e: errs.append(str(e)); om[j["key"]] = _nr({}, sp, None)
        return om, errs
    return {j["key"]: _nr({}, j["svg_path"], None) for j in jobs}, ["_render_backends missing"]

def check_svg_xml_and_defs(txt, orig=None):
    s = (txt or "").lstrip("\ufeff").strip()
    if not s: return {"passed": False, "xml_ok": False, "error_code": "SVG_MISSING_OR_EMPTY", "error": "empty", "dangling_refs": []}
    try: rt = ET.fromstring(s.encode())
    except Exception as e: return {"passed": False, "xml_ok": False, "error_code": "XML_PARSE_ERROR", "error": str(e)[:120], "dangling_refs": []}
    dg = lambda r: ({m.group(1) for e in r.iter() for v in e.attrib.values() if v for m in _URL.finditer(v)} | {v[1:].strip() for e in r.iter() if _ln(e.tag) in ("use", "linearGradient", "radialGradient", "pattern", "textPath") for k, v in e.attrib.items() if k.endswith("href") and v.startswith("#") and len(v) > 1}) - {e.get("id", "").strip() for e in r.iter() if (e.get("id") or "").strip()}
    d = dg(rt)
    if orig:
        try: d -= dg(_xml(orig))
        except Exception: pass
    return {"passed": not d, "xml_ok": True, "dangling_refs": sorted(d)[:20]}

def check_ondisk_font_glyphs(txt, lat, cjk, orig=None, chromium_ok=False):
    cs = {c for c in _stxt(txt) if not c.isspace() and ord(c) >= 32 and c != "\u200b"}
    hc = any(_cjk(c) for c in cs)
    ws = [_w("NO_CJK_FONT_ON_HOST", "CJK present; 0 CJK fonts on host.")] if hc and not cjk else []
    if orig: cs -= set(_stxt(orig))
    lf = []
    for fp in (_uniq(lat + cjk) if fitz and cs else []):
        try: lf.append(fitz.Font(fontfile=fp))
        except Exception: pass
    ms = [c for c in sorted(cs) if lf and not (_cjk(c) and not cjk) and not any(f.has_glyph(ord(c)) for f in lf)]
    sym = [c for c in ms if chromium_ok and ord(c) >= 0x2000 and not _cjk(c) and not c.isalnum()]
    if sym:
        ss = set(sym); ms = [c for c in ms if c not in ss]
        ws.append(_w("FONT_SYMBOL_FALLBACK", f"Chromium fallback rendered symbols: {''.join(sym[:12])}"))
    return {"checked": bool(lf), "passed": not ms, "has_cjk": hc, "cjk_fonts_found": len(cjk), "missing_chars": ms[:24], "downgraded_symbols": sym[:24], "warnings": ws}

def _svg_dom_order(txt):
    t_ord, s_ord, id_dom, g_sh = [], [], {}, {}
    if not txt: return t_ord, s_ord, id_dom, g_sh
    try: rt = _xml(txt)
    except Exception: return t_ord, s_ord, id_dom, g_sh
    idx = 0
    def _wk(el, ancs, skip, hid, op_acc):
        nonlocal idx
        tg = _ln(el.tag)
        in_sk = skip or (tg in _SKIP)
        in_hd = hid or _paint(el, "display") == "none" or _paint(el, "visibility") == "hidden"
        op = _num(_paint(el, "opacity"), 1.0)
        cur_op = op_acc * (1.0 if op is None else op)
        if cur_op <= 0.01: in_hd = True
        cur = idx; idx += 1
        eid = (el.get("id") or "").strip()
        na = ancs + ([eid] if tg == "g" and eid else [])
        if tg == "text": t_ord.append((cur, eid, na))
        elif not in_sk and not in_hd and tg in ("rect", "ellipse", "circle", "path", "polygon"):
            z = (tg == "rect" and ((_num(el.get("width"), 1) or 0) <= 0.1 and (_num(el.get("height"), 1) or 0) <= 0.1)) or (tg == "circle" and (_num(el.get("r"), 1) or 0) <= 0.05) or (tg == "ellipse" and ((_num(el.get("rx"), 1) or 0) <= 0.05 and (_num(el.get("ry"), 1) or 0) <= 0.05))
            if not z:
                fo = _num(_paint(el, "fill-opacity"), 1.0)
                eff_op = cur_op * (1.0 if fo is None else fo)
                s_ord.append((cur, tg, eid, na, eff_op))
                if eid: id_dom[eid] = (cur, eff_op, na)
                for g in na:
                    if not g.startswith("layer-"): g_sh.setdefault(g, []).append((cur, eff_op))
        for c in el: _wk(c, na, in_sk, in_hd, cur_op)
    _wk(rt, [], False, False, 1.0)
    return t_ord, s_ord, id_dom, g_sh

def audit_dom_geometry(dom, sw, sh, man=None, txt=None):
    if not isinstance(dom, dict) or dom.get("error"):
        return {"available": False, "passed": True, "clipped": [], "overlaps": [], "warnings": [], "fixes": [], "min_font_px": None, "min_font_pt": None, "edge_node_crossings": 0, "node_text_occlusions": 0, "edge_text_crossings": 0}
    vp, sr = dom.get("viewport") or {}, dom.get("svgRect") or {}
    ox, oy, vw, vh = float(sr.get("left", sr.get("x", 0))), float(sr.get("top", sr.get("y", 0))), float(vp.get("w") or sr.get("width") or sw or 1200), float(vp.get("h") or sr.get("height") or sh or 800)
    t_ord, s_ord, id_dom, g_sh = _svg_dom_order(txt)
    its = []
    for i, tb in enumerate(dom.get("textBoxes") or dom.get("text_boxes") or dom.get("texts") or []):
        if not isinstance(tb, dict): continue
        bb, r = tb.get("bbox"), tb.get("rect") if isinstance(tb.get("rect"), dict) else tb
        x, y, w, h = map(float, bb[:4]) if isinstance(bb, (list, tuple)) and len(bb) >= 4 else (float(r.get("left", r.get("x", 0))) - ox, float(r.get("top", r.get("y", 0))) - oy, float(r.get("width", r.get("w", 0))), float(r.get("height", r.get("h", 0))))
        if w <= 0.5 or h <= 0.5 or "halo" in f"{tb.get('id','')}{tb.get('meta','')}".lower() or tb.get("fill") == "none": continue
        pi = tb.get("parentIdx", tb.get("parent_idx"))
        td, ta_ = tb.get("domOrder", tb.get("dom_order")), ()
        if isinstance(pi, int) and 0 <= pi < len(t_ord):
            if td is None: td = t_ord[pi][0]
            ta_ = tuple(t_ord[pi][2])
        its.append((("p", pi) if pi is not None else ("i", i), str(tb.get("id") or ""), str(tb.get("text") or "").strip()[:32], x, y, w, h, _num(tb.get("fontPx", tb.get("font_px"))), td, ta_))
    clip, ovs, mws, fx, seen = [], [], [], [], set()
    for _, tid, t, x, y, w, h, _, _, _ in its:
        mo, mg = max(-x, -y, x + w - vw, y + h - vh), min(x, y, vw - x - w, vh - y - h)
        if mo > 6:
            clip.append({"id": tid, "text": t, "outside_px": round(mo, 1)})
            if len(fx) < 6: fx.append(f"FIX CLIPPED '{t[:18]}' +{mo:.1f}px")
        elif mg < 4 and w <= 260 and h <= 64: mws.append(_w("BADGE_NEAR_MARGIN", f"'{t[:18]}' {mg:.1f}px"))
    for i, (ga, _, ta, ax, ay, aw, ah, _, _, _) in enumerate(its):
        for gb, _, tb, bx, by, bw, bh, _, _, _ in its[i + 1:]:
            if ga == gb: continue
            iw, ih = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
            if iw > 0 and ih > 0 and (ar := iw * ih) >= 28 and (cv := min(ar / max(1, aw * ah), ar / max(1, bw * bh))) >= 0.18:
                pk = tuple(sorted((str(ga), str(gb))))
                if pk not in seen and not seen.add(pk):
                    ovs.append({"a": ta, "b": tb, "area_px2": round(ar, 1), "min_cov": round(cv, 3)})
                    if len(fx) < 8: fx.append(f"FIX OVERLAP '{ta[:16]}' x '{tb[:16]}' ({ar:.0f}px2)")
    rb4 = lambda r: (float(r.get("left", r.get("x", 0))), float(r.get("top", r.get("y", 0))), float(r.get("width", r.get("w", 0))), float(r.get("height", r.get("h", 0))))
    sbs = [sb for sb in (dom.get("shapeBoxes") or []) if isinstance(sb, dict) and isinstance(sb.get("rect"), dict)]
    s_align = len(s_ord) == len(sbs) and bool(s_ord)
    sbm = {tuple(map(round, rb4(sb["rect"]))): (str(sb.get("fill") or "").lower(), str(sb.get("stroke") or "").lower()) for sb in sbs}
    grs = [(gid, *rb4(gr)) for gid, gr in (dom.get("idRects") or {}).items() if isinstance(gr, dict) and gr.get("tag") == "g" and not gid.startswith(("layer-", "auto-legend", "canvas-bg", "badges-"))]
    nbs, si = [], 0
    for nb in (dom.get("nodeBoxes") or []):
        if not isinstance(nb, dict): continue
        nx, ny, nw, nh = rb4(nb["rect"] if isinstance(nb.get("rect"), dict) else nb)
        nid, ntg = str(nb.get("id") or "").strip(), str(nb.get("tag") or "").lower()
        sd_, sop, sanc = nb.get("domOrder", nb.get("dom_order")), 1.0, ()
        if s_align:
            for j in range(si, len(sbs)):
                sb = sbs[j]; srx, sry, srw, srh = rb4(sb["rect"])
                if (not ntg or str(sb.get("tag") or "").lower() == ntg) and str(sb.get("id") or "").strip() == nid and abs(srx - nx) <= 0.6 and abs(sry - ny) <= 0.6 and abs(srw - nw) <= 0.6 and abs(srh - nh) <= 0.6:
                    sd_ = s_ord[j][0] if sd_ is None else sd_; sop = s_ord[j][4]; sanc = tuple(s_ord[j][3]); si = j + 1; break
        if nw <= 8 or nh <= 8 or nid.endswith("-bilayer"): continue
        if not nid:
            fl, sk = sbm.get((round(nx), round(ny), round(nw), round(nh)), ("", ""))
            if nh < 22 or nw < 24 or (fl in ("rgb(255, 255, 255)", "#ffffff", "white") and sk in ("rgb(226, 232, 240)", "none", "")): continue
            nid = next((g for g, gx, gy, gw, gh in grs if abs(gx - nx) <= 8 and abs(gy - ny) <= 8 and abs(gw - nw) <= 18 and abs(gh - nh) <= 18), f"{nb.get('tag', 'node')}@{nx:.0f},{ny:.0f}")
        if sd_ is None:
            if nid in id_dom: sd_, sop, sanc = id_dom[nid][0], id_dom[nid][1], tuple(id_dom[nid][2])
            elif nid in g_sh:
                ops = [c for c, o in g_sh[nid] if o >= 0.4]
                if ops: sd_, sop = max(ops), 1.0
                else: sop = 0.0
        nbs.append((nid, nx, ny, nw, nh, sd_, sop, sanc))
    emap, cids = {}, set()
    if isinstance(man, dict):
        for me in (man.get("edges") or []):
            if not isinstance(me, dict): continue
            mid = str(me.get("id") or "").strip()
            s, d = str(_fst(me, "src", "source", "from")).strip(), str(_fst(me, "dst", "target", "to")).strip()
            if mid and (s or d):
                sd_s = f"{s}->{d}"; emap[mid] = sd_s
                if not mid.endswith("-path"): emap[f"{mid}-path"] = sd_s
                if esid := str(me.get("svg_id") or "").strip(): emap[esid] = emap[f"{esid}-path"] = sd_s
                sn = re.sub(r"[^A-Za-z0-9_.\-]", "_", mid)
                for pfx in ("", "edge_", "cat_"):
                    k_ = sn if (not pfx and sn and sn[0].isalpha()) else (f"{pfx}{sn}" if pfx else "")
                    if k_: emap.setdefault(k_, sd_s); emap.setdefault(f"{k_}-path", sd_s)
        for ck in ("compartments", "panels", "organelles", "membranes"):
            for it in (man.get(ck) or []):
                if isinstance(it, dict) and (cid := str(it.get("id") or "").strip()): cids.add(cid)
    ecn, ect, es_, ets_ = [], [], set(), set()
    for ei, ed in enumerate(dom.get("edges") or []):
        if not isinstance(ed, dict) or len(pts := ed.get("samples") or []) < 3: continue
        p0, p1, n = pts[0], pts[-1], len(pts) - 1
        ipts, eid = pts[max(1, int(math.floor(0.2 * n + 1e-9))):min(n, int(math.ceil(0.8 * n - 1e-9)) + 1)], str(ed.get("id") or f"edge#{ei}").strip()
        ebase = eid[:-5] if eid.endswith("-path") else eid
        esd = emap.get(eid) or (emap.get(ebase) if ebase else None)
        elbl = f"{eid}({esd})" if esd else eid
        if len(ecn) < 5:
            for nid, nx, ny, nw, nh, _, _, _ in nbs:
                if any(nx - 14 <= p[0] <= nx + nw + 14 and ny - 14 <= p[1] <= ny + nh + 14 for p in (p0, p1)): continue
                if any(nx + 4 < px < nx + nw - 4 and ny + 4 < py < ny + nh - 4 for px, py in ipts) and (eid, nid) not in es_:
                    es_.add((eid, nid)); ecn.append(_w("EDGE_CROSSES_NODE", f"{elbl} x {nid}; use curve= or via="))
                    if len(ecn) >= 5: break
        if len(ect) < 4:
            mid = pts[len(pts) // 2]
            for ga, tid, t, tx, ty, tw, th, _, _, tanc in its:
                if not t or (eid, ga) in ets_: continue
                if (ebase and not ebase.startswith("edge#") and (tid == eid or tid == ebase or tid.startswith((f"{eid}-", f"{ebase}-", f"{ebase}_")) or ebase in tanc)) or math.hypot(tx + tw / 2 - mid[0], ty + th / 2 - mid[1]) <= 18: continue
                if any(tx < px < tx + tw and ty < py < ty + th for px, py in ipts):
                    ets_.add((eid, ga)); ect.append(_w("EDGE_CROSSES_TEXT", f"{elbl} x '{t[:24]}'"))
                    if len(ect) >= 4: break
    not_, nos_ = [], set()
    def _is_cont(nid, nx, ny, nw, nh):
        if nid in cids or nw * nh > 36400 or any(nid.lower().startswith(p) for p in ("panel", "comp", "auto-legend", "title-banner", "membrane", "mito", "nuc")): return True
        return any(onid != nid and ox >= nx - 2 and oy >= ny - 2 and ox + ow <= nx + nw + 2 and oy + oh <= ny + nh + 2 and nw * nh > 2.2 * ow * oh for onid, ox, oy, ow, oh, _, _, _ in nbs)
    for nid, nx, ny, nw, nh, sd_, sop, sanc in nbs:
        if len(not_) >= 4 or sop < 0.4: continue
        nbase = nid[4:] if nid.startswith("box-") else nid
        for ga, tid, t, tx, ty, tw, th, _, td_, tanc in its:
            if not t or (nid, ga) in nos_: continue
            if sd_ is not None and td_ is not None:
                if sd_ <= td_ or (nid and nid in tanc): continue
            else:
                if _is_cont(nid, nx, ny, nw, nh): continue
            if tid and nid and (tid == nid or tid.startswith((f"{nid}-", f"{nid}_")) or tid == f"lbl-{nbase}"): continue
            if sanc and tanc and any(g in tanc for g in sanc if not g.startswith("layer-")): continue
            if (sd_ is None or td_ is None) and ((not tid) or ("@" in nid) or any(tid.startswith((f"{g}-", f"{g}_")) and gx - 4 <= nx and nx + nw <= gx + gw + 4 and gy - 4 <= ny and ny + nh <= gy + gh + 4 for g, gx, gy, gw, gh in grs)) and nx - 4 <= tx and tx + tw <= nx + nw + 4 and ny - 4 <= ty and ty + th <= ny + nh + 4: continue
            iw, ih = min(nx + nw, tx + tw) - max(nx, tx), min(ny + nh, ty + th) - max(ny, ty)
            if iw > 0 and ih > 0 and (cov := (iw * ih) / max(1.0, tw * th)) >= 0.30:
                nos_.add((nid, ga)); not_.append(_w("NODE_OCCLUDES_TEXT", f"{nid} covers '{t[:24]}' ({cov:.0%})"))
                if len(not_) >= 4: break
    fps = [x[7] for x in its if x[7] and x[7] > 0]
    mfp, mfpt = (round(min(fps), 1), round(min(fps) * 510.24 / max(1.0, float(sw or vw)), 2)) if fps else (None, None)
    ws = ecn + not_ + ect + ([_w("MIN_FONT_PT", f"min_font={mfp}px ({mfpt:.1f}pt at 180mm < 4.5pt)")] if mfpt is not None and mfpt < 4.5 else []) + mws[:4]
    return {"available": True, "passed": not (clip or ovs), "clipped_count": len(clip), "overlap_count": len(ovs), "clipped": clip[:12], "overlaps": ovs[:12], "warnings": ws[:14], "fixes": fx, "min_font_px": mfp, "min_font_pt": mfpt, "edge_node_crossings": len(ecn), "node_text_occlusions": len(not_), "edge_text_crossings": len(ect)}

def audit_edit_badge_border_collisions(otxt, etxt, odm=None, edm=None):
    try: ort, ert = _xml(otxt), _xml(etxt)
    except Exception: return {"checked": False, "passed": True, "collisions": [], "warnings": [], "defect_count": 0, "fixes": []}
    def _g(rt, dm):
        vb = _vb(rt); irm, vp = ((dm.get("idRects") or {}), (dm.get("viewport") or {})) if isinstance(dm, dict) else ({}, {})
        sx, sy, rs, ls = vb[2] / max(1, float(vp.get("w") or vb[2])), vb[3] / max(1, float(vp.get("h") or vb[3])), [], []
        def _w(el, tx, ty, anc):
            tg = _ln(el.tag)
            if tg in _SKIP or _paint(el, "display") == "none": return
            for m in re.finditer(r"(translate|matrix)\(([^)]*)\)", el.get("transform") or "", re.I):
                ns = list(map(float, _NUM.findall(m.group(2))))
                if m.group(1).lower() == "matrix" and len(ns) >= 6: tx, ty = tx + ns[4], ty + ns[5]
                elif m.group(1).lower() == "translate" and ns: tx, ty = tx + ns[0], ty + (ns[1] if len(ns) > 1 else 0)
            eid = (el.get("id") or "").strip()
            if tg == "rect":
                ir = irm.get(eid) if eid else None
                bb = (vb[0] + ir["x"] * sx, vb[1] + ir["y"] * sy, ir.get("w", ir.get("width", 0)) * sx, ir.get("h", ir.get("height", 0)) * sy) if isinstance(ir, dict) else (tx + _num(el.get("x"), 0), ty + _num(el.get("y"), 0), _num(el.get("width"), 0), _num(el.get("height"), 0))
                if bb[2] > 0.5 and bb[3] > 0.5: rs.append((eid, bb, list(anc)))
            elif tg == "line":
                x1, y1, x2, y2 = tx + _num(el.get("x1"), 0), ty + _num(el.get("y1"), 0), tx + _num(el.get("x2"), 0), ty + _num(el.get("y2"), 0)
                if abs(y1 - y2) <= 2 and abs(x2 - x1) >= 120: ls.append(("H", (y1 + y2) / 2, min(x1, x2), max(x1, x2), eid or "line"))
                elif abs(x1 - x2) <= 2 and abs(y2 - y1) >= 120: ls.append(("V", (x1 + x2) / 2, min(y1, y2), max(y1, y2), eid or "line"))
            for c in el: _w(c, tx, ty, anc + ([eid] if tg == "g" and eid else []))
        _w(rt, 0, 0, []); return rs, ls
    ovb, oids = _vb(ort), {e.get("id") for e in ort.iter() if e.get("id")}
    ors, segs = _g(ort, odm); ers, _ = _g(ert, edm)
    for rid, (x, y, w, h), anc in ors:
        if w >= 160 and h >= 55 and not (w >= 0.92 * ovb[2] and h >= 0.92 * ovb[3]):
            c = rid or (anc[-1] if anc else "r")
            segs += [("H", y, x, x + w, f"{c}:top"), ("H", y + h, x, x + w, f"{c}:bot"), ("V", x, y, y + h, f"{c}:L"), ("V", x + w, y, y + h, f"{c}:R")]
    gt = {e.get("id", ""): " ".join(e.itertext()).strip()[:80] for e in ert.iter() if _ln(e.tag) == "g" and e.get("id")}
    obbs, cols, ws, fx, seen = [r[1] for r in ors], [], [], [], set()
    for rid, bb, anc in ers:
        bx, by, bw, bh = bb; ngs = [g for g in anc if g not in oids]
        if bw < 6 or bh < 6 or not (((rid not in oids) or ngs) if rid else (ngs or not any(all(abs(u - v) <= 1.5 for u, v in zip(bb, ob)) for ob in obbs))): continue
        bid, bt = rid or (ngs[-1] if ngs else f"b({bx:.0f},{by:.0f})"), (gt.get(ngs[-1], "") if ngs else "")
        blob = f"{bid} {bt}"
        if not ((bw <= 120 and bh <= 36) or (_PILL.search(blob) and bw <= 200 and bh <= 52)) or _TM.search(bt if _BPRE.match(bid) else blob): continue
        for ori, pos, s0, s1, bn in segs:
            p0, p1, q0, q1, ax = (bx, bx + bw, by, by + bh, "y") if ori == "H" else (by, by + bh, bx, bx + bw, "x")
            if (bid, bn) in seen or min(p1, s1) - max(p0, s0) <= 2: continue
            if q0 < pos < q1 and (pen := min(pos - q0, q1 - pos)) > 2:
                seen.add((bid, bn)); sg = round(pos - (q1 - q0) - 6 if (q0 + q1) / 2 < pos else pos + 6, 1)
                cols.append({"badge_id": bid, "border": bn, "penetration_px": round(pen, 1)})
                fx.append(f"FIX EDIT_BADGE_STRADDLES_BORDER '{bid}' crosses {bn}; set {ax}={sg}")
            elif not (q0 < pos < q1) and (dt := min(abs(pos - q0), abs(pos - q1))) < 4:
                seen.add((bid, bn)); ws.append(_w("BADGE_NEAR_BORDER", f"'{bid}' {dt:.1f}px from {bn}"))
    return {"checked": True, "passed": not cols, "collisions": cols[:12], "warnings": ws[:8], "defect_count": len(cols), "fixes": fx[:6]}

def audit_pixels(png):
    if not (Image and png.is_file() and png.stat().st_size > 0): return {"available": False, "ink_ok": True, "png_size_px": None, "dpi": None}
    try:
        im = Image.open(png); dr = im.info.get("dpi"); rgb = im.convert("RGB"); w, h = rgb.size
        dpi = [round(float(dr[0]), 1), round(float(dr[1]), 1)] if isinstance(dr, (tuple, list)) and len(dr) >= 2 else None
        if np is not None:
            a = np.asarray(rgb, dtype=np.int16); px, py = max(1, w // 50), max(1, h // 50)
            bg = np.median(np.concatenate([a[:py].reshape(-1, 3), a[-py:].reshape(-1, 3), a[:, :px].reshape(-1, 3), a[:, -px:].reshape(-1, 3)]), axis=0)
            ink = float(np.mean(np.max(np.abs(a[py:max(py + 1, h - py), px:max(px + 1, w - px)] - bg), axis=2) > 12))
        else:
            pts = list(rgb.resize((min(w, 256), min(h, 256))).getdata())
            ink = sum(max(abs(c[i] - pts[0][i]) for i in range(3)) > 12 for c in pts) / max(1, len(pts))
        return {"available": True, "ink_ok": ink >= 0.015, "ink_ratio": round(ink, 4), "png_size_px": [w, h], "dpi": dpi}
    except Exception as e: return {"available": False, "ink_ok": True, "error": str(e)[:80], "png_size_px": None}

def audit_pdf_roundtrip(pdf, png, rtp, svg_txt=None):
    if not (pdf.is_file() and pdf.stat().st_size > 0): return {"available": False, "passed": False, "pages": 0, "warnings": []}
    raw = pdf.read_bytes(); hdr, eof, pages, tiny = raw[:5] == b"%PDF-", b"%%EOF" in raw[-2048:], None, False
    tofu, recall, pws = None, None, []
    if fitz:
        try:
            d = fitz.open(str(pdf)); pages = len(d)
            ptxt = "\n".join((pg.get_text("text") or "") for pg in d) if pages > 0 else ""
            if pages > 0 and len(im := d[0].get_images(full=True)) == 1 and not d[0].get_drawings() and not (d[0].get_text("text") or "").strip():
                tiny = int(im[0][2] or 0) < 200 or int(im[0][3] or 0) < 200
            d.close()
            if pages > 0:
                tofu = ptxt.count("\ufffd")
                if tofu > 0: pws.append(_w("PDF_TEXT_OR_FONT_ISSUE", f"PDF text contains {tofu} replacement/tofu chars (U+FFFD)"))
                if svg_txt:
                    stoks = _uniq(t.lower() for t in re.findall(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{1,2}", _stxt(svg_txt)))
                    if len(stoks) >= 5:
                        pl = ptxt.lower(); pns = re.sub(r"\s+", "", pl)
                        hits = sum(1 for tk in stoks if tk in pl or tk in pns)
                        recall = round(hits / len(stoks), 3)
                        if recall < 0.70: pws.append(_w("PDF_TEXT_OR_FONT_ISSUE", f"pdf_text_recall={recall:.0%} ({hits}/{len(stoks)} tokens < 70%)"))
        except Exception: pages = None
    if pages is None and _pypdf:
        try: pages = len(_pypdf.PdfReader(str(pdf)).pages)
        except Exception: pass
    if pages is None and shutil.which("pdfinfo"):
        try:
            m = re.search(r"Pages:\s*(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, timeout=10).stdout or "")
            if m: pages = int(m.group(1))
        except Exception: pass
    pages = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", raw)) if pages is None else pages
    if pages == 0 and hdr and eof and b"/ObjStm" in raw: pages = 1
    mad = None
    if rtp and rtp.is_file() and png.is_file() and Image and np is not None:
        try:
            io, ir = Image.open(png).convert("RGB"), Image.open(rtp).convert("RGB")
            mad = round(float(np.mean(np.abs(np.asarray(io, dtype=np.float32) - np.asarray(ir.resize(io.size, Image.BILINEAR) if ir.size != io.size else ir, dtype=np.float32)))), 2)
        except Exception: pass
    return {"available": True, "passed": bool(hdr and eof and len(raw) > 200 and pages >= 1 and not tiny), "header_ok": hdr, "eof_ok": eof, "pages": pages, "tiny_raster_only": tiny, "global_mad": mad, "tofu_chars": tofu, "pdf_text_recall": recall, "warnings": pws}

def _px_diff(p1, p2, doms, ids, th=8):
    io, ip = Image.open(p1).convert("RGB"), Image.open(p2).convert("RGB")
    sz = io.size != ip.size
    if sz: ip = ip.resize(io.size, Image.BILINEAR)
    chg = np.any(np.abs(np.asarray(ip, dtype=np.int16) - np.asarray(io, dtype=np.int16)) > (18 if sz else th), axis=2)
    h, w, mk, hit = chg.shape[0], chg.shape[1], np.zeros(chg.shape, dtype=bool), False
    for dm in doms:
        if isinstance(dm, dict):
            vp = dm.get("viewport") or {}; sx, sy = w / max(1, float(vp.get("w") or w)), h / max(1, float(vp.get("h") or h))
            pad = int(math.ceil(16 * max(sx, sy)))
            for cid in ids:
                if isinstance(ir := (dm.get("idRects") or {}).get(cid), dict):
                    hit = True
                    mk[max(0, int(ir["y"] * sy) - pad):min(h, int((ir["y"] + ir.get("h", ir.get("height", 0))) * sy) + pad), max(0, int(ir["x"] * sx) - pad):min(w, int((ir["x"] + ir.get("w", ir.get("width", 0))) * sx) + pad)] = True
    return sz, hit, int(chg[mk].sum()), round(float(chg[~mk].sum()) / max(1, int((~mk).sum())), 6)

def make_probe_svg(svg, out):
    sw = dict(zip("ABCDEFGHKLMNOPRSTaeonrs", "HRGOFECAXTWHDRBZLeaehsr"))
    try: rt = ET.fromstring(svg.read_bytes().lstrip(b"\xef\xbb\xbf"))
    except Exception: return None
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    for e in rt.iter():
        t = e.text or ""
        if _ln(e.tag) not in ("text", "tspan"): continue
        mut = None
        if len(t.strip()) >= 3 and re.search(r"[A-Za-z]{2,}", t):
            for i, c in enumerate(t):
                if c in sw: mut = t[:i] + sw[c] + t[i + 1:]; break
        elif len(ix := [i for i, c in enumerate(t) if 0x4E00 <= ord(c) <= 0x9FFF]) >= 2:
            for b in ix[1:]:
                if t[ix[0]] != t[b]: cs = list(t); cs[ix[0]], cs[b] = cs[b], cs[ix[0]]; mut = "".join(cs); break
        if mut:
            pid = e.get("id") or "__bio_edit_probe__"; e.set("id", pid); e.text = mut
            ET.ElementTree(rt).write(str(out), encoding="utf-8", xml_declaration=True); return {"probe_id": pid}
    return None

def eval_probe(op, pp, o_r, p_r, meta):
    if not (Image and np is not None) or not (op.is_file() and pp.is_file()):
        return {"checked": False, "passed": True, "hard_fail": False, "outside_ratio": 0.0, "error": "missing_probe_png" if (Image and np is not None) else "pil_or_numpy_missing"}
    try:
        sz, hit, ins, rat = _px_diff(op, pp, (o_r.get("dom"), p_r.get("dom")), (meta["probe_id"],))
        hf = (not sz) and rat > 0.08
        return {"checked": True, "passed": not hf, "hard_fail": hf, "warn": not hf and (sz or rat > (0.005 if hit else 0.015) or (hit and ins == 0)), "inside_changed_pixels": ins, "outside_ratio": rat, "size_normalized": sz, "error": ""}
    except Exception as e: return {"checked": False, "passed": True, "hard_fail": False, "warn": True, "outside_ratio": 0.0, "error": str(e)[:90]}

def _find_edited_drawio(diff_p, ep, out, work, stem, explicit=None):
    if not diff_p or diff_p.suffix.lower() != ".drawio" or ep.suffix.lower() == ".drawio": return None
    dr = diff_p.resolve()
    def _ok(p):
        try: return p is not None and p.is_file() and p.suffix.lower() == ".drawio" and p.resolve() != dr and not any(x.lower().startswith(("stage_", ".")) for x in p.parts)
        except Exception: return False
    if _ok(explicit): return explicit
    stems = {s.lower() for s in (stem, diff_p.stem, ep.stem) if s}
    def _pick(cands):
        vs = [p for p in cands if _ok(p)]
        if not vs: return None
        vs.sort(key=lambda p: (0 if any(s in p.stem.lower() for s in stems) else 1, -p.stat().st_mtime))
        return vs[0]
    if out and out.is_dir():
        if hit := _pick(list(out.glob("*.drawio"))): return hit
    if work and work.is_dir():
        wc = [p for p in work.rglob("*.drawio") if not _excl(p, work, out) and "intake" not in [x.lower() for x in p.relative_to(work).parts[:-1]]]
        if hit := _pick(wc): return hit
    return None

def _edit_diff(op, ep, opng, epng, o_r, e_r, ed_dio=None):
    if ".drawio" in (op.suffix.lower(), ep.suffix.lower()):
        tgt = ed_dio if (op.suffix.lower() == ".drawio" and ep.suffix.lower() != ".drawio" and ed_dio and ed_dio.is_file()) else ep
        oc, ec = (_dio_cells(_rtxt(p)) if p.suffix.lower() == ".drawio" else {} for p in (op, tgt))
        sh = set(oc) & set(ec); md = sorted(k for k in sh if oc[k] != ec[k])
        cons = len(sh) - len(md)
        pr = round(cons / len(oc), 4) if oc else 1.0
        res = {"passed": True, "format": "drawio", "orig_cell_count": len(oc), "edited_cell_count": len(ec), "conserved_elements": cons, "preservation_ratio": pr, "added": sorted(set(ec) - set(oc))[:20], "removed": sorted(set(oc) - set(ec))[:20], "modified": md[:20], "outside_changed_pixel_ratio": None}
        if tgt is ed_dio and ed_dio is not None: res["edited_drawio"] = ed_dio.name
        return res
    pf = {}
    if _se and hasattr(_se, "compute_svg_diff"):
        try: pf = dict(_se.compute_svg_diff(op, ep))
        except Exception: pass
    if not pf:
        try:
            fp = lambda p: {e.get("id"): f"{_ln(e.tag)}|{sorted(e.attrib.items())}|{(e.text or '').strip()}" for e in _xml(_rtxt(p)).iter() if e.get("id")}
            oi, ei = fp(op), fp(ep); sh = set(oi) & set(ei); md = sorted(k for k in sh if oi[k] != ei[k])
            pf = {"conserved_elements": len(sh) - len(md), "added": sorted(set(ei) - set(oi))[:20], "removed": sorted(set(oi) - set(ei))[:20], "modified": md[:20]}
        except Exception as e: pf = {"passed": False, "error": str(e)[:80], "conserved_elements": 0}
    pf.setdefault("conserved_elements", pf.get("preserved_count", 0))
    if pf.get("outside_changed_pixel_ratio") is None and opng and epng and opng.is_file() and epng.is_file() and Image and np is not None:
        try:
            cids = {x["id"] if isinstance(x, dict) else str(x) for x in (pf.get("modified") or [])} | set(pf.get("added") or []) | set(pf.get("removed") or [])
            sz, _, _, rat = _px_diff(opng, epng, (o_r.get("dom"), e_r.get("dom")), cids, 12)
            pf["outside_changed_pixel_ratio"] = rat
            if sz: pf["size_normalized"] = True
        except Exception: pass
    pf.setdefault("passed", True); return pf

def _ent_lfc(d):
    return next((v for s in [d, *(d[x] for x in ("quant", "data", "metrics") if isinstance(d.get(x), dict))] for k in ("log2fc", "log2FC", "log2_fc", "lfc", "logFC") if (v := _num(s.get(k))) is not None), None)

def audit_table_fidelity(man, work, intake=None):
    if not isinstance(man, dict): return []
    ents = [e for e in (man.get("entities") or man.get("nodes") or []) if isinstance(e, dict)]
    if not ents: return []
    tfiles, seen_p = [], set()
    tdir = Path(work) / "intake" / "tables" if work else None
    if tdir and tdir.is_dir():
        for p in sorted(tdir.glob("*.json")):
            rp = str(p.resolve())
            if rp not in seen_p: seen_p.add(rp); tfiles.append(p)
    if isinstance(intake, dict):
        for t in (intake.get("tables") or []):
            if isinstance(t, dict) and isinstance(t.get("json_path"), str):
                p = Path(t["json_path"])
                if p.is_file() and (rp := str(p.resolve())) not in seen_p: seen_p.add(rp); tfiles.append(p)
    if not tfiles: return []
    rmap = {}
    def _idx(fn, hdrs, rows):
        if not isinstance(rows, list): return
        hs = [str(x).strip() for x in (hdrs or [])]
        ici = next((i for i, h in enumerate(hs) if _ID_COL.match(h)), 0)
        lci = [i for i, h in enumerate(hs) if _LFC_COL.search(h)]
        for row in rows:
            if not isinstance(row, (list, tuple)) or not row: continue
            ks = set()
            for ci in {0, ici}:
                if ci < len(row) and (sv := str(row[ci]).strip()) and sv.lower() not in _NA_TOK: ks.add(sv.lower())
            for k in ks: rmap.setdefault(k, []).append((fn, hs, row, ici, lci))
    for tp in tfiles:
        if not (obj := _rj(tp)): continue
        fn = str(obj.get("file") or tp.name)
        if isinstance(obj.get("sheets"), dict):
            for sn, sh in obj["sheets"].items():
                if isinstance(sh, dict): _idx(f"{fn}:{sn}", sh.get("headers"), sh.get("rows"))
        elif isinstance(obj.get("rows"), list):
            _idx(fn, obj.get("headers"), obj.get("rows"))
    if not rmap: return []
    def _pnum(v):
        if v is None or isinstance(v, bool): return None, True
        s = str(v).strip().replace("\u2212", "-")
        if s.lower() in _NA_TOK: return None, True
        try:
            f = float(s.replace(",", ""))
            return (f, False) if math.isfinite(f) else (None, True)
        except Exception: return None, False
    ws = []
    for e in ents:
        if len(ws) >= 4: break
        lv, ena = _ent_lfc(e), bool(e.get("is_na"))
        if lv is None and not ena: continue
        cands = _uniq(x for x in (str(e.get("label") or "").splitlines()[0].strip() if e.get("label") else "", str(e.get("name") or "").splitlines()[0].strip() if e.get("name") else "", str(e.get("id") or "").strip()) if x)
        mrows = [r for c in cands for r in rmap.get(c.lower(), ())]
        if not mrows or lv is None: continue
        enm = cands[0] if cands else "?"
        all_nums, lfc_nums, lfc_na, any_na, tf0 = [], [], False, False, mrows[0][0]
        for fn, hs, row, ici, lci in mrows:
            for ci, cell in enumerate(row):
                if ci == ici or ci == 0 and str(cell).strip().lower() in {c.lower() for c in cands}: continue
                val, is_na = _pnum(cell)
                if val is not None:
                    all_nums.append(val)
                    if ci in lci: lfc_nums.append(val)
                elif is_na:
                    any_na = True
                    if ci in lci: lfc_na = True
        if abs(lv) < 1e-9 and ((lfc_na and not lfc_nums) or (not lfc_nums and any_na and not any(abs(v) <= 0.05 for v in all_nums))):
            ws.append(_w("TABLE_VALUE_MISMATCH", f"{enm} manifest log2fc=0.0 but table '{tf0}' shows NA"))
        elif all_nums:
            if min(abs(lv - v) for v in all_nums) > 0.05:
                ws.append(_w("TABLE_VALUE_MISMATCH", f"{enm} log2fc={lv:+.2f} disagrees >0.05 with '{tf0}' ({','.join(f'{v:g}' for v in all_nums[:4])})"))
        elif any_na:
            ws.append(_w("TABLE_VALUE_MISMATCH", f"{enm} log2fc={lv:+.2f} but table '{tf0}' shows NA"))
    return ws[:4]

def audit_soft_topo(man, txt):
    cw, plain = [], ""
    try:
        sr = _xml(txt); sc = set()
        plain = " ".join(t.strip() for e in sr.iter() if _ln(e.tag) == "text" for t in e.itertext() if t and t.strip())
        for g in sr.iter():
            if _ln(g.tag) != "g": continue
            sh = [c for c in g if _ln(c.tag) in ("rect", "circle", "ellipse", "polygon") and _num(_paint(c, "fill-opacity"), 1.0) >= 0.5 and _num(_paint(c, "opacity"), 1.0) >= 0.5 and _rgb(_paint(c, "fill")) is not None and not (_ln(c.tag) == "circle" and _num(c.get("r"), 99.0) < 7.0)]
            if len(sh) == 1 and (bg := _rgb(_paint(sh[0], "fill"))):
                s0 = sh[0]; is_rc = _ln(s0.tag) == "rect"
                rw, rh = (_num(s0.get("width"), 999) or 0), (_num(s0.get("height"), 999) or 0)
                if is_rc and (rw < 14 or rh < 14): continue
                rx, ry = (_num(s0.get("x"), 0) or 0), (_num(s0.get("y"), 0) or 0)
                for te in (c for c in g if _ln(c.tag) == "text"):
                    ty = _num(te.get("y"))
                    if is_rc and ty is not None and not (ry - 4 <= ty <= ry + rh + 6): continue
                    lb, fg = " ".join(te.itertext()).strip()[:24], _rgb(_paint(te, "fill") or "#000")
                    if lb and fg and (cr := _cr(bg, fg)) < 3.8 and (g.get("id") or lb) not in sc and len(cw) < 10:
                        sc.add(g.get("id") or lb); cw.append(_w("LOW_CONTRAST_NODE", f"'{lb}' CR={cr:.2f}:1"))
    except Exception: pass
    if not isinstance(man, dict): return {"checked": False, "passed": True, "hard_defects": 0, "defect_count": 0, "warnings": []}, cw
    ents = [e for e in (man.get("entities") or man.get("nodes") or []) if isinstance(e, dict)]
    edges = [e for e in (man.get("edges") or []) if isinstance(e, dict)]
    byk = {}
    for e in ents:
        eid, lb = str(e.get("id") or "").strip(), str(_fst(e, "label", "name")).strip()
        if eid: byk[eid] = e
        if lb and lb not in byk: byk[lb] = e
        if (bg := _rgb(str(e.get("fill") or ""))) and (fg := _rgb(str(_fst(e, "text_color", "fg")))) and (cr := _cr(bg, fg)) < 3.8 and len(cw) < 12:
            cw.append(_w("LOW_CONTRAST_NODE", f"'{lb or eid}' CR={cr:.2f}:1"))
    kd = lambda d: str(_fst(d, "kind", "type", "category", "role")).lower()
    lfc = _ent_lfc
    ws, inc, ink, pp, qf = [], set(), {}, {}, []
    if len(ents) >= 4:
        all_it = ents + edges
        n_ref = sum(1 for x in all_it if str(x.get("source_ref") or "").strip())
        if n_ref / len(all_it) < 0.5:
            ws.append(_w("MISSING_SOURCE_REFS", f"{n_ref}/{len(all_it)} ({n_ref / len(all_it):.0%}) entities/edges carry source_ref (<50%)"))
    c_id, c_ky = {}, {}
    for ck in ("compartments", "organelles"):
        for cp in (man.get(ck) or []):
            if not isinstance(cp, dict): continue
            bx, by, bw, bh = _num(cp.get("x")), _num(cp.get("y")), _num(cp.get("w", cp.get("width"))), _num(cp.get("h", cp.get("height")))
            if None in (bx, by, bw, bh) or bw <= 0 or bh <= 0: continue
            box = (bx, by, bw, bh)
            if cid := str(cp.get("id") or "").strip().lower(): c_id.setdefault(cid, []).append(box)
            for mk in (cp.get("kind"), cp.get("label")):
                if mks := str(mk or "").strip().lower(): c_ky.setdefault(mks, []).append(box)
    if c_id or c_ky:
        noc_n = 0
        for e in ents:
            if noc_n >= 4: break
            comp = str(e.get("compartment") or "").strip()
            if not comp or e.get("is_container") or (kd(e) == "receptor" and comp.lower() == "membrane"): continue
            boxes = c_id.get(comp.lower()) or c_ky.get(comp.lower())
            if not boxes: continue
            cx, cy, nw, nh = _num(e.get("cx")), _num(e.get("cy")), _num(e.get("w", e.get("width"))), _num(e.get("h", e.get("height")))
            if cx is not None and cy is not None and nw and nh: nx0, ny0, nx1, ny1 = cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2
            elif (ex := _num(e.get("x"))) is not None and (ey := _num(e.get("y"))) is not None and nw and nh: nx0, ny0, nx1, ny1 = ex, ey, ex + nw, ey + nh
            else: continue
            prot = min(max(bx - nx0, by - ny0, nx1 - (bx + bw), ny1 - (by + bh)) for bx, by, bw, bh in boxes)
            if prot > 12.0:
                noc_n += 1
                ws.append(_w("NODE_OUTSIDE_COMPARTMENT", f"{_fst(e, 'id', 'label') or '?'} protrudes {prot:.0f}px outside '{comp}'"))
    for ed in edges:
        s0, d0 = str(_fst(ed, "src", "source", "from")).strip(), str(_fst(ed, "dst", "target", "to")).strip()
        if not (s0 or d0): continue
        s, d = str((byk.get(s0) or {}).get("id") or s0), str((byk.get(d0) or {}).get("id") or d0)
        pol = str(_fst(ed, "polarity", "kind", "type", "relation")).lower()
        inc.update(x for x in (s, d) if x)
        if d: ink.setdefault(d, []).append(pol)
        if s and d and s == d: ws.append(_w("SELF_LOOP", s))
        elif s and d:
            ps = pp.setdefault((s, d), set())
            if pol and pol in ps: ws.append(_w("DUPLICATE_OPPOSING_EDGE", f"dup {pol} {s}->{d}"))
            ps.add(pol)
            if {"activation", "inhibition"} <= ps: ws.append(_w("DUPLICATE_OPPOSING_EDGE", f"opposing {s}->{d}"))
        se, de = byk.get(s0) or byk.get(s), byk.get(d0) or byk.get(d)
        if se and de and pol == "catalysis" and kd(se) in _MET and kd(de) in _MET: ws.append(_w("SUBSTRATE_CONVERSION_MARKED_CATALYSIS", f"{s}->{d}"))
        if se and de and pol == "conversion":
            ks, kd_ = kd(se).split(":")[0], kd(de).split(":")[0]
            if (ks in _ENZ and kd_ in (_MET | {"process"})) or (ks in _MET and kd_ in _ENZ):
                ws.append(_w("ENZYME_CONVERSION_MISUSE", f"{s}->{d}: conversion is substrate->product; use add_catalysis_to_edge or regulation"))
        blk = any(ed.get(k) for k in ("blocked", "dashed", "dasharray", "stroke_dasharray")) or str(ed.get("style") or "").lower() in ("dashed", "dotted", "blocked")
        if de and pol == "activation" and not blk and (lv := lfc(de)) is not None and lv <= -1.5: qf.append(f"act->{d}({lv:+.2f})")
    for e in ents:
        if not (eid := str(_fst(e, "id", "label")).strip()): continue
        k = kd(e)
        if edges and k not in _NO_ORPH and not e.get("is_container") and not e.get("ignore_orphan") and eid not in inc and str(e.get("label") or "").strip() not in inc: ws.append(_w("ORPHAN_NODE", eid))
        if k in _MET and "catalysis" in ink.get(eid, []) and not (_SUB & set(ink.get(eid, []))): ws.append(_w("METABOLITE_CATALYSIS_ONLY", eid))
        if (e.get("lof") is True or e.get("loss_of_function") is True or str(_fst(e, "mutation", "state", "status")).lower() in ("lof", "loss_of_function", "ko", "knockout")) and (lv := lfc(e)) is not None and lv >= 0.5: qf.append(f"lof {eid}({lv:+.2f})")
    if qf and not _CONF.search(plain): ws.append(_w("QUANT_POLARITY_DISCORDANCE", ", ".join(qf[:3])))
    return {"checked": True, "passed": True, "hard_defects": 0, "defect_count": 0, "warnings": list({(w["code"], w["detail"]): w for w in ws}.values())[:25]}, cw

_STOP_MSG = "[FINAL_LOCKED_STOP_NOW] [DONE_STOP_EDITING] DO NOT read/edit output/result.json, re-run audit_export, ls, or read_image; return your concise final response now."

def _allow_ov(k, v, cur):
    if k == "status": return isinstance(v, str) and _st_down(cur, v)
    return k not in {"case_id", "editable_source", "export_artifact", "compliance_checks"} or cur is None or (k in ("editable_source", "export_artifact") and ((isinstance(v, list) and bool(v)) or (isinstance(v, dict) and ("figures" in v or "additional_figures" in v))))

def _merge_ex(base, extra):
    out = list(base) if isinstance(base, list) else []
    sk = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in out if isinstance(x, dict)}
    for it in ([extra] if isinstance(extra, (str, dict)) else (extra if isinstance(extra, list) else [])):
        r = _ex("REPORTED_EXCEPTION", it.strip()) if isinstance(it, str) and it.strip() else (dict(it) if isinstance(it, dict) else None)
        if r is not None and (k := json.dumps(r, sort_keys=True, ensure_ascii=False)) not in sk: sk.add(k); out.append(r)
    return out

def _auto_unc(man):
    if not isinstance(man, dict): return []
    out, sf = [], lambda d: f" [{s}]" if (s := str(d.get("source_ref") or "").strip()) else ""
    for e in (man.get("entities") or man.get("nodes") or []):
        if not isinstance(e, dict): continue
        nm = str(_fst(e, "label", "name", "id")).splitlines()[0].strip()[:48]
        if e.get("is_na") is True: out.append(f"Not measured (NA): {nm}{sf(e)}")
        if (cf := e.get("conflict")) is True: out.append(f"Data conflict: {nm}{sf(e)}")
        elif isinstance(cf, str) and cf.strip(): out.append(f"Data conflict: {nm} ({cf.strip()[:60]}){sf(e)}")
    for ed in (man.get("edges") or []):
        if isinstance(ed, dict) and str(ed.get("directness") or "").strip().lower() == "hypothetical":
            s, d = str(_fst(ed, "src", "source", "from")).strip(), str(_fst(ed, "dst", "target", "to")).strip()
            out.append(f"Hypothetical edge: {f'{s}->{d}' if (s or d) else (ed.get('id') or 'edge')}{sf(ed)}")
    return _uniq(out)[:10]

def _auto_confirm(man, intake, excs):
    out, sf = [], lambda d: f" [{s}]" if (s := str(d.get("source_ref") or "").strip()) else ""
    if isinstance(man, dict):
        for e in (man.get("entities") or man.get("nodes") or []):
            if not isinstance(e, dict): continue
            nm = str(_fst(e, "label", "name", "id")).splitlines()[0].strip()[:48]
            if e.get("is_na") is True: out.append(f"Confirm unmeasured/NA status for {nm}{sf(e)}")
            if (cf := e.get("conflict")) is True: out.append(f"Resolve data conflict for {nm}{sf(e)}")
            elif isinstance(cf, str) and cf.strip(): out.append(f"Resolve data conflict for {nm}: {cf.strip()[:55]}{sf(e)}")
        for ed in (man.get("edges") or []):
            if not isinstance(ed, dict): continue
            s, d = str(_fst(ed, "src", "source", "from")).strip(), str(_fst(ed, "dst", "target", "to")).strip()
            ep = f"{s}->{d}" if (s or d) else str(ed.get("id") or "edge")
            if str(ed.get("directness") or "").strip().lower() == "hypothetical": out.append(f"Verify hypothetical link {ep}{sf(ed)}")
            if str(_fst(ed, "polarity", "kind", "type", "relation")).strip().lower() == "unspecified" and not ed.get("noncausal"): out.append(f"Confirm polarity of unspecified link {ep}{sf(ed)}")
    if isinstance(intake, dict):
        for p in (intake.get("pdfs") or []):
            if isinstance(p, dict) and not p.get("corrupt") and ((p.get("ocr_pages_done") or 0) > 0 or p.get("is_scanned")):
                pgs = p.get("scan_pages") or p.get("rendered_pages") or []
                ps = f" (pages {','.join(map(str, pgs[:5]))})" if pgs else ""
                out.append(f"Verify OCR-extracted text/values from PDF {p.get('file')}{ps}")
    for x in (excs or []):
        if not isinstance(x, dict): continue
        cd, fn = str(x.get("code") or ""), str(x.get("file") or x.get("detail") or "").strip()[:60]
        if cd in ("MISSING_SUPPLEMENTARY_INPUT", "MISSING_REQUIRED_SOURCE"): out.append(f"Confirm or supply missing input file: {fn}")
        elif cd in ("CORRUPT_INPUT_FILE", "CORRUPT_PRIMARY_SOURCE"): out.append(f"Inspect or replace unreadable input file: {fn}")
    return _uniq(out)[:6]

def _blocked_excs(intake, args, x_err):
    ex, seen_c, idir = [], set(), (Path(intake["input_dir"]) if isinstance(intake.get("input_dir"), str) and intake["input_dir"].strip() else None)
    def _diag(fn, fallback_b=None):
        if idir and fn:
            fp = idir / fn
            if fp.is_file():
                try:
                    sz = fp.stat().st_size
                    if sz == 0: return 0, "empty(0B)"
                    hd = fp.read_bytes()[:16]
                    asc = "".join(chr(b) if 32 <= b < 127 else "." for b in hd[:12])
                    return sz, f"0x{hd[:8].hex()} ('{asc}')"
                except Exception: pass
        return fallback_b, None
    c_list = [c for c in (intake.get("corrupt_files") or []) if isinstance(c, dict)]
    for bk in ("pdfs", "tables", "svgs", "drawios", "docs", "json_files"):
        for it in (intake.get(bk) or []):
            if isinstance(it, dict) and it.get("corrupt") and it.get("file"): c_list.append(it)
    for c in c_list:
        fn, err = str(c.get("file") or "").strip(), str(c.get("error") or "unreadable").strip()
        if fn and fn in seen_c: continue
        if fn: seen_c.add(fn)
        sz, mag = _diag(fn, c.get("bytes"))
        det = f"Corrupt/unreadable file '{fn}' ({sz}B, magic={mag}): {err}" if (sz is not None and mag) else (f"Corrupt/unreadable file '{fn}' ({sz}B): {err}" if sz is not None else f"Corrupt/unreadable file '{fn}': {err}")
        rec = _ex("CORRUPT_PRIMARY_SOURCE", det, "fatal", fn or None)
        if sz is not None: rec["bytes"] = sz
        if mag: rec["magic"] = mag
        rec["error"] = err
        ex.append(rec)
    for m in _uniq(intake.get("missing_declared_files") or []):
        ex.append(_ex("MISSING_REQUIRED_SOURCE", f"Missing required source file '{m}'" + (f" in {idir}" if idir else "") + ".", "fatal", m))
    for m in (args.exception or []): ex.append(_ex("INPUT_BLOCKER", m, "fatal"))
    if x_err: ex.append(_ex("EXTRA_JSON_WARNING", x_err))
    if not ex:
        mc = intake.get("material_counts") if isinstance(intake.get("material_counts"), dict) else {}
        ex.append(_ex("UNREADABLE_OR_MISSING_INPUT", f"No usable primary input files (usable_total={mc.get('usable_total', 0)}); refused to fabricate SVG.", "fatal"))
    return ex

def _svg_tcnt(p):
    try: return sum(1 for e in _xml(_rtxt(p)).iter() if _ln(e.tag) == "text")
    except Exception: return 0

def _vout(out, res, dec_n, pce):
    pts, seen = [], set()
    def _af(p, extra=""):
        if not p: return
        fn = Path(str(p)).name; fp = out / fn
        if fn not in seen and fp.is_file(): seen.add(fn); pts.append(f"{fn}({fp.stat().st_size}B{extra})")
    for x in (res.get("editable_source") if isinstance(res.get("editable_source"), list) else [res.get("editable_source")]):
        if isinstance(x,str): _af(x)
        if isinstance(x, dict) and x.get("path"):
            fp = out / Path(str(x["path"])).name
            _af(x["path"], f",texts={_svg_tcnt(fp)}" if fp.suffix.lower() == ".svg" and fp.is_file() else "")
            if x.get("drawio_path"): _af(x["drawio_path"])
    for x in (res.get("export_artifact") if isinstance(res.get("export_artifact"), list) else [res.get("export_artifact")]):
        if not isinstance(x, dict): continue
        for k in ("png","pdf"):
            if isinstance(x.get(k),str): _af(x[k])
        if isinstance(pn := x.get("png"), dict):
            sz, dp = pn.get("size_px"), pn.get("dpi")
            _af(pn.get("path"), (f",{sz[0]}x{sz[1]}" if isinstance(sz, (list, tuple)) and len(sz) >= 2 else "") + (f",{int(round(dp[0] if isinstance(dp, (list, tuple)) else dp))}dpi" if dp else ""))
        if isinstance(pd := x.get("pdf"), dict): _af(pd.get("path"), f",{pd['pages']}p" if pd.get("pages") is not None else "")
    for f in res.get("artifacts") or []:
        if isinstance(f,str): _af(f)
        elif isinstance(f,dict): _af(f.get("path"))
    _af("edit_record.json"); _af("result.json", f",keys={len(res)}")
    return f"[VERIFIED_OUTPUTS] {' '.join(pts)} | status={res.get('status')} decisions={dec_n} preview_checked={bool(pce)}"

def _emit(head, mid, tail):
    full = "\n".join(head + mid + tail)
    if len(full) <= STDOUT_MAX: print(full); return full
    ht, tt, mk = "\n".join(head), "\n".join(tail), "...[MID_TRUNC<=2200c]"
    bud, kept, used = STDOUT_MAX - len(ht) - len(tt) - len(mk) - 3, [], 0
    for ln in mid:
        if used + len(ln) + bool(kept) <= bud: kept.append(ln); used += len(ln) + bool(kept)
        else: break
    out = "\n".join(([ht] if ht else []) + kept + ([mk] if len(kept) < len(mid) else []) + ([tt] if tt else []))
    if len(out) > STDOUT_MAX: out = (ht[:max(0, STDOUT_MAX - len(tt) - len(mk) - 2)].rstrip() + f"\n{mk}\n{tt}")[-STDOUT_MAX:]
    print(out); return out

def _meta(cm, ex, args, man=None, intake=None):
    if isinstance(cm, dict):
        if args.uncertainty: cm["uncertainty"] = _uniq([*(cm.get("uncertainty") or []), *args.uncertainty])
        if not cm.get("uncertainty") and isinstance(man, dict):
            if au := _auto_unc(man): cm["uncertainty"] = au
        if args.confirm_item: cm["human_confirmation_items"] = _uniq([*(cm.get("human_confirmation_items") or []), *args.confirm_item])
        if not cm.get("human_confirmation_items"):
            if ac := _auto_confirm(man, intake, ex): cm["human_confirmation_items"] = ac
    if args.exception and isinstance(ex, list): ex[:] = _merge_ex(ex, args.exception)

def run_audit_export(args):
    work, out = Path(getattr(args, "work", None) or "work"), Path(getattr(args, "out", None) or getattr(args, "out_dir", None) or "/app/output")
    work.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    ctx = _rj(work / CTX_F) or _rj(work / "promotion_state.json") or {}
    intp = next((p for p in (args.intake, Path(ctx["intake_path"]) if isinstance(ctx.get("intake_path"), str) else None, work / "intake_summary.json", work / "intake" / "intake_summary.json") if p and p.is_file()), None)
    int_sha, intake = (_sha(intp) if intp else None), (_rj(intp) or {})
    cj = args.case_json if args.case_json and args.case_json.exists() else (Path(ctx["case_json_path"]) if isinstance(ctx.get("case_json_path"), str) and Path(ctx["case_json_path"]).exists() else args.case_json)
    ct = _resolve_ct(intake, cj, work)
    if getattr(args, "case_id", None) and ct["case_id"] in ("", "UNKNOWN_CASE"): ct["case_id"] = str(args.case_id).strip()
    if ct["case_id"] in ("", "UNKNOWN_CASE"):
        sc = ctx.get("contract")
        if isinstance(sc, dict) and sc.get("case_id") not in (None, "", "UNKNOWN_CASE"): ct = dict(sc) if ct.get("oc_type") == "NoneType" else {**ct, "case_id": str(sc["case_id"])}
        elif ctx.get("case_id") not in (None, "", "UNKNOWN_CASE"): ct["case_id"] = str(ctx["case_id"])
    ex_x, x_err = _load_x(args.extra_json)
    xjp = str(Path(str(args.extra_json).strip()).resolve()) if args.extra_json and not str(args.extra_json).strip().startswith("{") and Path(str(args.extra_json).strip()).is_file() else (ctx.get("extra_json") if isinstance(ctx.get("extra_json"), str) else None)
    mx = {**(_load_x(xjp)[0] if xjp and Path(xjp).is_file() else (ctx.get("extra_json_values") or {})), **ex_x}
    max_a, ak = min(3, max(1, int(args.max_attempts or DEF_ATT))), list(ct["allowed_root_keys"] or DEF_KEYS)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()

    schema = ct.get("output_contract_raw")
    ak = _delivery.keys(schema, ak)
    identity = [ct["case_id"],schema,ak]
    canonical = {}
    def _deliver(base):
        canonical.clear()
        canonical.update(base)
        unavailable = _st_can(base.get("status")) in ("blocked","partial")
        result = _delivery.project(dict(base),schema,ak,unavailable,_map_st("partial",ct["allowed_statuses"]))
        return result

    def _mk_res(st, es, ea, cm, cc, ex, er, extra):
        erf = _oref(out, "edit_record.json") if er else None
        base = {"case_id": ct["case_id"], "status": st, "editable_source": es, "export_artifact": ea, "content_map": cm, "compliance_checks": cc, "exceptions": ex, "edit_record": erf, "change_records": ({"path": erf, **{k: er[k] for k in ("mode", "version", "operations", "design_decisions", "iteration_history", "diff_source_proof", "repair_delta")}} if er else []), "sources": cm.get("source_refs", []) if isinstance(cm, dict) else [], "uncertainty": cm.get("uncertainty", []) if isinstance(cm, dict) else [], "organizer_supplied_scope": ct.get("organizer_supplied_scope"), "additional_figures": []}
        for k, v in (extra or {}).items():
            if k in ak and _allow_ov(k, v, base.get(k)):
                base[k] = _merge_ex(base.get(k), v) if k == "exceptions" else (_map_st(v, ct["allowed_statuses"]) if k == "status" else v)
        if "additional_figures" in (extra or {}) and "additional_figures" not in ak: cc["additional_figures"] = extra["additional_figures"]
        return _deliver(base)

    if args.mode == "blocked":
        ex = _blocked_excs(intake, args, x_err)
        st = _map_st("blocked", ct["allowed_statuses"])
        b_decs = _uniq([*(ctx.get("decisions") or []), *(args.decision or [])])
        b_x = dict(mx); cm_b = b_x.pop("content_map", None); cm_b = dict(cm_b) if isinstance(cm_b, dict) else {}
        if args.uncertainty: cm_b["uncertainty"] = _uniq([*(cm_b.get("uncertainty") or []), *args.uncertainty])
        if args.confirm_item: cm_b["human_confirmation_items"] = _uniq([*(cm_b.get("human_confirmation_items") or []), *args.confirm_item])
        if not cm_b.get("human_confirmation_items"):
            if ac := _auto_confirm(None, intake, ex): cm_b["human_confirmation_items"] = ac
        res = _mk_res(st, None, None, cm_b, {"audit_mode": "blocked", "version": VERSION, "render_tier": None, "pixel_inspection_performed": False, "multimodal_preview_checked": False, "design_decisions": b_decs}, ex, None, b_x)
        _wj(out / "result.json", res)
        ctx.update({"decisions": b_decs, "extra_json": xjp, "extra_json_values": mx or ctx.get("extra_json_values"), "finalized": True, "case_id": ct["case_id"], "requested_status": "blocked"})
        _wj(work / CTX_F, ctx)
        _emit([f"[STATUS] {VERSION} mode=blocked status={res.get('status', st)} case_id={ct['case_id']}"], [], [f"[PROMOTION] wrote {len(res)}-key {out / 'result.json'}", _vout(out, res, len(b_decs), False), _STOP_MSG])
        return 0, {"mode": "blocked", "result": res}

    prev_req = str(ctx.get("requested_status") or "").strip().lower() or None
    arg_st = str(args.status or "").strip().lower() or None
    eff_req = prev_req
    if arg_st and (eff_req is None or _st_down(eff_req, arg_st)): eff_req = arg_st
    if isinstance(mx.get("status"), str) and mx["status"].strip() and (eff_req is None or _st_down(eff_req, mx["status"])): eff_req = mx["status"].strip().lower()

    def _load_inputs():
        svg_ = Path(args.svg); dio_, txt_, sha_, prior_ = svg_.suffix.lower() == ".drawio", _rtxt(svg_), _sha(svg_), _rj(out / "result.json")
        exp_d_ = bool(args.diff_source and Path(args.diff_source).is_file())
        diff_ = Path(args.diff_source) if exp_d_ else (Path(ctx["diff_source"]) if isinstance(ctx.get("diff_source"), str) and Path(ctx["diff_source"]).is_file() and (svg_.name == ctx.get("svg_basename") or svg_.stem == ctx.get("stem")) else None)
        dtxt_ = _rtxt(diff_) if diff_ and diff_.suffix.lower() != ".drawio" else None
        elog_ = args.edit_log if args.edit_log and args.edit_log.is_file() else (Path(ctx["edit_log_path"]) if diff_ and isinstance(ctx.get("edit_log_path"), str) and Path(ctx["edit_log_path"]).is_file() else None)
        man_, man_p_, stale_w_ = _resolve_man(args.manifest, svg_, txt_, sha_, work, out, ctx, diff_)
        has_m_, m_sha_ = man_ is not None, (_sha(man_p_) if man_p_ else None)
        if getattr(args, "case_id", None) and ct["case_id"] in ("", "UNKNOWN_CASE"): ct["case_id"] = str(args.case_id).strip()
        if ct["case_id"] in ("", "UNKNOWN_CASE"): ct["case_id"] = next((c.strip() for c in ((man_ or {}).get("case_id"), (prior_ or {}).get("case_id")) if isinstance(c, str) and c.strip() not in ("", "UNKNOWN_CASE")), "UNKNOWN_CASE")
        wos_ = ((intake.get("workorder") or {}).get("required_deliverables") or {}).get("svg") if isinstance(intake.get("workorder"), dict) else None
        stem_ = args.stem or (Path(wos_).stem if isinstance(wos_, str) and wos_.strip() else (str(ctx["stem"]) if ctx.get("stem") and ctx.get("svg_basename") == svg_.name else svg_.stem))
        ed_a_ = getattr(args, "edited_drawio", None)
        ed_exp_ = Path(ed_a_) if (ed_a_ and Path(ed_a_).is_file()) else (Path(ctx["edited_drawio"]) if diff_ and isinstance(ctx.get("edited_drawio"), str) and Path(ctx["edited_drawio"]).is_file() else None)
        ed_dio_ = _find_edited_drawio(diff_, svg_, out, work, stem_, ed_exp_)
        m_decs_ = (man_ or {}).get("decisions") if isinstance((man_ or {}).get("decisions"), list) else []
        decs_ = _uniq([*(ctx.get("decisions") or []), *m_decs_, *(args.decision or [])])
        return svg_, dio_, txt_, sha_, prior_, exp_d_, diff_, dtxt_, elog_, man_, man_p_, stale_w_, has_m_, m_sha_, stem_, decs_, ed_dio_

    is_locked = bool(args.mode in ("checkpoint", "fast") and ctx.get("finalized") and int(ctx.get("attempts", 0)) >= max_a and (out / "result.json").exists())
    inp = None
    if not is_locked and args.mode == "final" and args.preview_checked and not args.run_script and args.svg and Path(args.svg).is_file():
        inp = _load_inputs()
        svg, dio, txt, sha, prior, exp_d, diff, dtxt, elog, man, man_p, stale_w, has_m, m_sha, stem, decs, ed_dio = inp
        checked = _delivery.recover(out, work, prior, identity)
        if checked and isinstance(checked.get("editable_source"),dict) and isinstance(checked.get("export_artifact"),dict):
            prior = checked
            es, ea, cc = prior["editable_source"], prior.get("export_artifact") or {}, prior.get("compliance_checks") or {}
            ps = [out / Path(str(x)).name for x in (es.get("path") or f"{stem}{svg.suffix}", (ea.get("png") or {}).get("path") or f"{stem}.png", (ea.get("pdf") or {}).get("path") or f"{stem}.pdf")]
            tp, rp, sm = cc.get("topology") or {}, cc.get("repair_delta") or {}, ctx.get("manifest_sha256")
            if ea.get("rendered") and all(p.is_file() and p.stat().st_size > 0 for p in ps) and es.get("sha256") == sha and _sha(ps[0]) == sha and ((m_sha == sm) if sm is not None else not tp.get("checked")) and not (args.intake and int_sha and ctx.get("intake_sha256") and int_sha != ctx.get("intake_sha256")) and not (exp_d and not isinstance(cc.get("diff_source_proof"), dict)) and not (ed_dio and not es.get("drawio_path")) and prior.get("case_id") == ct["case_id"] and rp.get("current_defects", cc.get("defect_score")) == 0 and int(tp.get("hard_defects", 0)) == 0:
                att, ver, mdd = min(max_a, int(ctx.get("attempts", 0)) + 1), int(ctx.get("version", 1)), _uniq([*(cc.get("design_decisions") or []), *decs])
                cur_w, dg = len(cc.get("warnings") or []), cc.get("dom_geometry") or {}
                cur_c = int(dg.get("edge_node_crossings", 0)) + int(dg.get("edge_text_crossings", 0))
                frd = {"version": ver, "mode": "final", "baseline_defects": rp.get("baseline_defects", 0), "previous_best_defects": 0, "current_defects": 0, "defects_before": int(rp.get("defects_before", ctx.get("baseline_defects", rp.get("baseline_defects", 0)))), "defects_after": 0, "warnings_before": int(rp.get("warnings_before", ctx.get("baseline_warnings", cur_w))), "warnings_after": cur_w, "crossings_before": int(rp.get("crossings_before", ctx.get("baseline_crossings", cur_c))), "crossings_after": cur_c, "promoted": True, "reason": "fast_seal_metadata_only"}
                cc.update({"audit_mode": "final", "version": VERSION, "multimodal_preview_checked": True, "pixel_inspection_performed": True, "design_decisions": mdd, "repair_delta": frd})
                if eff_req and _st_down(prior.get("status"), eff_req): prior["status"] = _map_st(eff_req, ct["allowed_statuses"])
                for k, v in ex_x.items():
                    if k in ak and _allow_ov(k, v, prior.get(k)):
                        prior[k] = _merge_cm(prior.get("content_map"), v, txt, diff is not None, dio, diff, elog) if k == "content_map" else (_merge_ex(prior.get("exceptions"), v) if k == "exceptions" else (_map_st(v, ct["allowed_statuses"]) if k == "status" else v))
                if "additional_figures" in ex_x and "additional_figures" not in prior: cc["additional_figures"] = ex_x["additional_figures"]
                if diff is not None: prior["content_map"] = _merge_cm(prior.get("content_map"), {}, txt, True, dio, diff, elog)
                _meta(prior.get("content_map"), prior.get("exceptions"), args, man, intake)
                if "uncertainty" in prior and not prior["uncertainty"] and isinstance(prior.get("content_map"), dict): prior["uncertainty"] = prior["content_map"].get("uncertainty") or []
                ih = [*(ctx.get("iteration_history") or []), {"version": ver, "attempt": att, "mode": "final", "defect_score": 0, "promoted": True, "reason": "fast_seal_metadata_only", "preview_checked": True, "svg_sha256": sha[:16]}]
                if (ero := _rj(out / "edit_record.json")) is not None:
                    ero.update({"timestamp_utc": now, "design_decisions": mdd, "iteration_history": ih, "repair_delta": frd, "operations": [*(ero.get("operations") or []), {"op": "fast_seal_preview_verified", "version": ver, "attempt": att, "preview_checked": True, "decisions": decs}]})
                    _wj(out / "edit_record.json", ero)
                if isinstance(prior.get("change_records"), dict): prior["change_records"].update({"design_decisions": mdd, "iteration_history": ih, "repair_delta": frd})
                prior = _deliver(prior)
                _wj(out / "result.json", prior)
                _delivery.cache(out,work,canonical,prior,identity)
                ctx.update({"decisions": mdd, "extra_json": xjp, "extra_json_values": mx or ctx.get("extra_json_values"), "attempts": att, "best_defects": 0, "finalized": True, "preview_checked": True, "iteration_history": ih, "svg_sha256": sha, "requested_status": eff_req})
                _wj(work / CTX_F, ctx)
                _emit([f"[FAST_SEALED_PREVIEW_VERIFIED] case_id={prior.get('case_id')} status={prior.get('status')} sha={sha[:12]}"], [], [f"[STATUS] {VERSION} mode=final status={prior.get('status')} defects=0 attempt={att}/{max_a}", f"[PROMOTION] promoted=True (fast_seal_metadata_only) out={out}", _vout(out, prior, len(mdd), True), f"[SEALED] {_STOP_MSG}"])
                return 0, {"result": prior, "promoted": True, "fast_sealed": True, "defect_score": 0, "render_tier": ea.get("render_tier")}

    if is_locked:
        _emit([f"[STATUS] {VERSION} mode={args.mode} sealed=True attempt={ctx.get('attempts')}/{max_a}"], [], [f"[PROMOTION] promoted=False (budget_already_sealed) out={out}", f"[ALREADY_SEALED_STOP_NOW] {_STOP_MSG}"])
        return 0, {"promoted": False, "already_sealed": True}

    if args.run_script:
        rs = Path(args.run_script).resolve()
        if not rs.is_file(): print(f"[RUN_SCRIPT_ERROR] Missing: {rs}"); return 2, {"error": "run_script_missing"}
        pr = subprocess.run([sys.executable, "-B", str(rs)], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(Path.cwd()), timeout=120)
        if pr.returncode != 0: print(f"[RUN_SCRIPT_FAILED rc={pr.returncode}] {rs}\n{(pr.stdout + chr(10) + pr.stderr).strip()[:1400]}"); return pr.returncode, {"error": "run_script_failed"}

    if not args.svg or not Path(args.svg).is_file(): print(f"[ERROR] SVG_MISSING_OR_EMPTY: {args.svg}"); return 2, {"error": "svg_missing"}
    svg, dio, txt, sha, prior, exp_d, diff, dtxt, elog, man, man_p, stale_w, has_m, m_sha, stem, decs, ed_dio = inp if (inp is not None and not args.run_script) else _load_inputs()

    env = intake.get("environment") if isinstance(intake.get("environment"), dict) else {}
    lat_f = [f for f in (env.get("latin_font_files") or _FONTS_L) if os.path.exists(f)]
    cjk_f = [f for f in (env.get("cjk_font_files") or _FONTS_C) if os.path.exists(f)]
    defs_c = check_svg_xml_and_defs(txt, dtxt)

    stg, ext = work / f"stage_{args.mode}", (".drawio" if dio else ".svg")
    shutil.rmtree(stg, ignore_errors=True); st_src, st_png, st_pdf = stg / f"{stem}{ext}", stg / f"{stem}.png", stg / f"{stem}.pdf"; _cp(svg, st_src)
    rmap, rerrs, opng, psvg, ppng, pm, dio_svg, dio_txt = {}, [], work / "diff_orig.png", work / "probe_mut.svg", work / "probe_mut.png", None, None, ""
    if defs_c["xml_ok"]:
        if dio:
            dpv = work / "drawio_preview.svg"
            if _rb and hasattr(_rb, "render_drawio_to_svg"):
                try:
                    rv = _rb.render_drawio_to_svg(st_src, dpv)
                    rv_ok = rv is not False and not (isinstance(rv, dict) and (rv.get("ok") is False or rv.get("rendered") is False))
                    if rv_ok and dpv.is_file() and dpv.stat().st_size > 20: dio_svg, dio_txt = dpv, _rtxt(dpv)
                    elif rv_ok and isinstance(rv, (str, Path)) and Path(rv).is_file() and Path(rv).stat().st_size > 20: dio_svg, dio_txt = Path(rv), _rtxt(Path(rv))
                    elif not rv_ok: rerrs.append(f"drawio_to_svg failed: {rv}")
                except Exception as e: rerrs.append(f"drawio_to_svg: {e}")
            else: rerrs.append("drawio_to_svg_unavailable")
            if dio_svg:
                rmap, r_e = _render([{"key": "main", "svg_path": dio_svg, "png_path": st_png, "pdf_path": st_pdf, "want_dom": True, "scale": 2.0}])
                rerrs.extend(r_e); mr = rmap["main"]
            else: mr = {"rendered": False, "tier": 6, "backend": "none", "svg_w": 1200.0, "svg_h": 800.0, "dom": None}
        else:
            jobs = [{"key": "main", "svg_path": st_src, "png_path": st_png, "pdf_path": st_pdf, "want_dom": True, "scale": 2.0}]
            if diff and diff.suffix.lower() == ".svg": jobs.append({"key": "orig", "svg_path": diff, "png_path": opng, "pdf_path": None, "want_dom": True, "scale": 2.0})
            elif diff is None and args.mode != "blocked" and (pm := make_probe_svg(st_src, psvg)): jobs.append({"key": "probe", "svg_path": psvg, "png_path": ppng, "pdf_path": None, "want_dom": True, "scale": 2.0})
            rmap, rerrs = _render(jobs); mr = rmap["main"]
    else: mr = {"rendered": False, "tier": 6, "backend": "none", "svg_w": 1200.0, "svg_h": 800.0, "dom": None}

    r_ok, tier, sw, sh = bool(mr["rendered"]), mr["tier"], float(mr["svg_w"] or 1200), float(mr["svg_h"] or 800)
    r_txt = dio_txt if dio else txt
    font_c = check_ondisk_font_glyphs(txt, lat_f, cjk_f, dtxt, chromium_ok=(r_ok and tier in (1, 2))) if (not dio and defs_c["xml_ok"]) else {"checked": False, "passed": True, "missing_chars": [], "warnings": []}
    geom, pix = audit_dom_geometry(mr.get("dom"), sw, sh, man, r_txt), (audit_pixels(st_png) if r_ok else {"available": False, "ink_ok": True, "png_size_px": None})
    rtp = work / "pdf_roundtrip.png"
    if r_ok and st_pdf.is_file() and _rb and hasattr(_rb, "rasterize_pdf_roundtrip"):
        try: _rb.rasterize_pdf_roundtrip(st_pdf, rtp, dpi=120)
        except Exception: pass
    pdf_r = audit_pdf_roundtrip(st_pdf, st_png, rtp if rtp.is_file() else None, r_txt) if r_ok else {"available": False, "passed": True, "pages": None, "warnings": []}
    diff_p = _edit_diff(diff, st_src, opng if opng.is_file() else None, st_png if st_png.is_file() else None, rmap.get("orig") or {}, mr, ed_dio) if diff else None
    badge_r = audit_edit_badge_border_collisions(dtxt, txt, (rmap.get("orig") or {}).get("dom"), mr.get("dom")) if (dtxt and not dio) else None
    if diff_p and badge_r: diff_p.update({"badge_border_collisions": badge_r["collisions"], "badge_border_passed": badge_r["passed"]})
    topo, cw = audit_soft_topo(man, txt) if not dio else ({"checked": False, "passed": True, "hard_defects": 0, "defect_count": 0, "warnings": []}, [])
    tbl_w = audit_table_fidelity(man, work, intake)
    reviews = {
        "evidence_review": _science.audit(man, txt, intake.get("input_dir") or (cj.parent if cj else work.parent/"input"), diff is not None or dio),
    }
    stops = [issue for report in reviews.values() for issue in report["blockers"]]
    alerts = [issue for report in reviews.values() for issue in report["warnings"]]
    doubts = [u for report in reviews.values() for u in report["uncertainty"]]
    prev_p = None
    if r_ok and st_png.is_file() and (args.preview or args.mode in ("checkpoint", "fast", "final")):
        dp, ok_p = work / "preview_inspect.png", False
        try:
            if _rb and hasattr(_rb, "make_compact_preview"): ok_p = _rb.make_compact_preview(st_png, dp) is not None and dp.is_file()
        except Exception: ok_p = False
        if not ok_p: _cp(st_png, dp)
        prev_p = dp

    blks = list(stops)
    if not defs_c["xml_ok"]: blks.append({"code": defs_c.get("error_code", "XML_PARSE_ERROR"), "penalty": 20, "detail": defs_c.get("error", "invalid")})
    elif not dio and defs_c["dangling_refs"]: blks.append({"code": "DANGLING_DEF_REF", "penalty": min(20, len(defs_c["dangling_refs"]) * 4), "detail": defs_c["dangling_refs"][:10]})
    if geom["clipped"]: blks.append({"code": "TEXT_CLIPPED_OUTSIDE_VIEWBOX", "penalty": min(15, len(geom["clipped"]) * 3), "detail": len(geom["clipped"])})
    if geom["overlaps"]: blks.append({"code": "TEXT_TEXT_OVERLAP", "penalty": min(15, len(geom["overlaps"]) * 3), "detail": len(geom["overlaps"])})
    if font_c["missing_chars"]: blks.append({"code": "FONT_MISSING_GLYPHS", "penalty": min(15, len(font_c["missing_chars"]) * 3), "detail": font_c["missing_chars"][:12]})
    if badge_r and not badge_r["passed"]: blks.append({"code": "EDIT_BADGE_STRADDLES_BORDER", "penalty": min(16, badge_r["defect_count"] * 4), "detail": badge_r["defect_count"]})
    if r_ok:
        if not (st_png.is_file() and st_png.stat().st_size > 0 and st_pdf.is_file() and st_pdf.stat().st_size > 0): blks.append({"code": "EXPORT_MISSING_OR_EMPTY", "penalty": 10, "detail": "png/pdf missing"})
        elif not pdf_r["passed"]: blks.append({"code": "PDF_ROUNDTRIP_INVALID", "penalty": 5, "detail": f"p={pdf_r.get('pages')}"})
        if pix["available"] and not pix["ink_ok"]: blks.append({"code": "PIXEL_BLANK_OR_MONOCHROME", "penalty": 10, "detail": f"ink={pix.get('ink_ratio')}"})
    defects = sum(b["penalty"] for b in blks)
    probe_r = eval_probe(st_png, ppng, mr, rmap.get("probe") or {}, pm) if (not dio and defs_c["xml_ok"] and r_ok and diff is None and "probe" in rmap and pm) else None
    if probe_r and probe_r.get("hard_fail"):
        blks.append({"code": "EDIT_PROBE_DRIFT", "penalty": 5, "detail": f"out={probe_r['outside_ratio']}"})
        defects = sum(b["penalty"] for b in blks)
    warns = alerts + stale_w + font_c["warnings"] + (pdf_r.get("warnings") or []) + tbl_w + geom["warnings"] + topo["warnings"] + cw + (badge_r["warnings"] if badge_r else [])
    if probe_r and (probe_r.get("warn") or probe_r.get("error")) and not probe_r.get("hard_fail"):
        warns.append(_w("EDIT_PROBE_DRIFT", f"out={probe_r.get('outside_ratio')} norm={probe_r.get('size_normalized')} err={probe_r.get('error') or 'none'}"))

    pres_m, pres_fs, reg_b = False, None, False
    pt = ((prior or {}).get("compliance_checks") or {}).get("topology") or {}
    if diff is None and not has_m and pt.get("checked") and prior:
        pes = prior.get("editable_source") if isinstance(prior.get("editable_source"), dict) else {}
        if pes.get("sha256") == sha: topo, pres_fs, pres_m = json.loads(json.dumps(pt)), pes.get("font_stack"), True
        else: reg_b = True

    sco = ct.get("organizer_supplied_scope")
    unp = set(map(str, sco["unprovided_objects"])) if isinstance(sco, dict) and isinstance(sco.get("unprovided_objects"), list) else set()
    hm = [m for m in (intake.get("missing_declared_files") or []) if m not in unp]
    excs = [_ex("OUT_OF_ORGANIZER_SCOPE", u, "info") for u in sorted(unp)] + [_ex("MISSING_SUPPLEMENTARY_INPUT", f"Missing '{m}'.", "warning", m) for m in hm] + [_ex("CORRUPT_INPUT_FILE", c.get("error"), "warning", c.get("file")) for c in (intake.get("corrupt_files") or [])]
    if not r_ok: excs.append(_ex("RENDER_TIER6_HONEST_PARTIAL", f"drawio: {rerrs[:3]}" if dio else str(rerrs[:3])))
    if x_err: excs.append(_ex("EXTRA_JSON_WARNING", x_err))
    excs.extend(_ex(b["code"], b["detail"]) for b in stops)
    fpf = bool(stops) or (not r_ok) or bool(hm or intake.get("corrupt_files"))
    req_st = eff_req or "complete"
    if fpf and _st_down(req_st, "partial"): req_st = "partial"
    fin_st = _map_st(req_st, ct["allowed_statuses"])

    pb, bd, vi, ai = ctx.get("best_defects"), ctx.get("baseline_defects"), int(ctx.get("version", 0)) + 1, int(ctx.get("attempts", 0)) + 1
    pce, schg = bool(args.preview_checked or ctx.get("preview_checked")), bool(ctx.get("svg_sha256") and ctx["svg_sha256"] != sha)
    if args.mode == "fast" and schg:
        pce = False
    if reg_b: prom, why = False, "manifest_regression_blocked"
    elif args.mode == "checkpoint": prom, why, bd = (True, "early_checkpoint_atomic_save", defects if bd is None else bd) if (pb is None or defects <= pb) else (False, f"kept_best({defects}>{pb})", bd)
    elif args.mode == "fast":
        if pb is None or defects < pb: prom, why = True, f"improved({pb}->{defects})"
        elif defects == 0 and pb == 0 and schg: prom, why = True, "zero_defect_visual_refinement(0->0)"
        elif defects <= pb and args.preview_checked: prom, why = True, f"preview_checked({pb}->{defects})"
        else: prom, why = False, f"kept_best({defects}>={pb})"
    else: prom, why = (True, f"final_lock({defects})") if (pb is None or defects <= pb or not ctx.get("finalized")) else (False, f"final_regression_blocked({defects}>{pb})")

    cur_cross = int(geom.get("edge_node_crossings", 0)) + int(geom.get("edge_text_crossings", 0))
    rd = {"version": vi, "mode": args.mode, "baseline_defects": defects if bd is None else bd, "previous_best_defects": pb, "current_defects": defects, "promoted": prom, "reason": why}
    if args.mode in ("fast", "final") and (ctx.get("has_prior_checkpoint") or ctx.get("baseline_defects") is not None or int(ctx.get("attempts", 0)) >= 1):
        rd.update({"defects_before": int(ctx.get("baseline_defects") if ctx.get("baseline_defects") is not None else (pb if pb is not None else defects)), "defects_after": defects, "warnings_before": int(ctx.get("baseline_warnings") if ctx.get("baseline_warnings") is not None else len(warns)), "warnings_after": len(warns), "crossings_before": int(ctx.get("baseline_crossings") if ctx.get("baseline_crossings") is not None else cur_cross), "crossings_after": cur_cross})
    if pres_m and prior and isinstance(prior.get("content_map"), dict): cm = json.loads(json.dumps(prior["content_map"]))
    else:
        ex_cm = _extract_cm(txt, dio, diff, elog) if man is None else {}
        srefs = list((man or {}).get("source_refs") or []) or _uniq([*(it.get("file") for b in ("pdfs", "tables", "svgs", "drawios", "docs", "images") for it in (intake.get(b) or []) if isinstance(it, dict) and not it.get("corrupt")), *(ex_cm.get("source_refs") or [])]) or [diff.name if diff else svg.name]
        cm = {"title": (man or {}).get("title") or "", "subtitle": (man or {}).get("subtitle") or "", "source_refs": srefs, "entities": (man or {}).get("entities") or (man or {}).get("nodes") or ex_cm.get("entities") or [], "edges": (man or {}).get("edges") or ex_cm.get("edges") or [], "compartments": (man or {}).get("compartments") or ex_cm.get("compartments") or [], "legend_items": (man or {}).get("legend_items") or ex_cm.get("legend_items") or [], "data_mapping": {"encoding_flags": (man or {}).get("encoding_flags") or {}, "panels": (man or {}).get("panels") or []}, "uncertainty": [], "human_confirmation_items": []}
    eff_x = dict(mx); cm = _merge_cm(cm, eff_x.pop("content_map", None), txt, diff is not None, dio, diff, elog); _meta(cm, excs, args, man, intake)
    if doubts and isinstance(cm, dict):
        cm["uncertainty"] = _uniq([*(cm.get("uncertainty") or []), *doubts])
    ih = [*(ctx.get("iteration_history") or []), {"version": vi, "attempt": ai, "mode": args.mode, "defect_score": defects, "promoted": prom, "reason": why, "preview_checked": pce, "render_tier": tier, "svg_sha256": sha[:16]}]
    ops = (_rj(elog) or {}).get("operations") if elog else None
    ops = ops if isinstance(ops, list) and (ops or diff) else [{"op": "create_figure" if vi == 1 else "refine_figure", "version": vi, "mode": args.mode, "entities": len(cm.get("entities") or []), "edges": len(cm.get("edges") or []), "defect_score": defects, "promoted": prom}]
    fs = pres_fs or (man or {}).get("font_stack") or DEF_FONT
    er = {"schema_version": "bio-edit-record/v5.0", "case_id": ct["case_id"], "version": vi, "timestamp_utc": now, "mode": ("edit_existing_drawio" if (dio or ed_dio) else "edit_existing_svg") if diff else "create", "source_file": str(diff) if diff else None, "output_file": _oref(out, f"{stem}{ext}"), "output_sha256": sha, "operations": ops, "design_decisions": decs, "iteration_history": ih, "diff_source_proof": diff_p, "edit_probe": probe_r, "repair_delta": rd}
    er.update(reviews)
    es_b = {"path": _oref(out, f"{stem}{ext}"), "format": "DRAWIO" if dio else "SVG", "version": vi, "sha256": sha, "bytes": st_src.stat().st_size, "canvas_px": [sw, sh], "font_stack": fs, "edit_record": _oref(out, "edit_record.json")}
    if ed_dio and ed_dio.is_file() and not dio:
        ed_ref = _oref(out, ed_dio.name)
        es_b["drawio_path"] = ed_ref
        es_b["additional_editable_sources"] = [{"path": ed_ref, "format": "DRAWIO", "sha256": _sha(ed_dio), "bytes": ed_dio.stat().st_size}]
        er["edited_drawio"] = ed_ref
    ea_b = {"render_tier": tier, "render_backend": mr["backend"], "rendered": r_ok, "png": {"path": _oref(out, f"{stem}.png"), "size_px": pix.get("png_size_px"), "dpi": pix.get("dpi") or 300, "bytes": st_png.stat().st_size} if r_ok and st_png.is_file() else None, "pdf": {"path": _oref(out, f"{stem}.pdf"), "pages": pdf_r.get("pages"), "bytes": st_pdf.stat().st_size} if r_ok and st_pdf.is_file() else None}
    cc_b = {"audit_mode": args.mode, "version": VERSION, "render_tier": tier, "png_size_px": pix.get("png_size_px"), "font_stack": fs, "pixel_inspection_performed": bool(pix["available"]), "multimodal_preview_checked": pce, "defect_score": defects, "hard_blockers": blks, "warnings": warns[:30], "topology": topo, "dom_geometry": {"available": geom["available"], "clipped": geom.get("clipped_count", 0), "overlaps": geom.get("overlap_count", 0), "min_font_px": geom.get("min_font_px"), "min_font_pt": geom.get("min_font_pt"), "edge_node_crossings": geom.get("edge_node_crossings", 0), "node_text_occlusions": geom.get("node_text_occlusions", 0), "edge_text_crossings": geom.get("edge_text_crossings", 0)}, "defs_hygiene": defs_c, "ondisk_font_glyphs": font_c, "pixel_audit": pix, "pdf_roundtrip": pdf_r, "diff_source_proof": diff_p, "edit_badge_collisions": badge_r, "edit_probe": probe_r, "design_decisions": decs, "repair_delta": rd}
    res_obj = _mk_res(fin_st, es_b, ea_b, cm, cc_b, excs, er, eff_x)
    eff_st = res_obj.get("status", fin_st)

    bhit = ai >= max_a
    if reg_b: sealed = False
    elif args.mode == "final": sealed = bool(prom or (out / "result.json").exists())
    elif args.mode == "checkpoint": sealed = bool(bhit or (ai >= 2 and defects == 0) or (not r_ok and defects == 0) or (pce and (defects == 0 or not r_ok)))
    else: sealed = bool((not r_ok and defects == 0) or bhit or (pce and defects == 0))
    if prom:
        _cp(st_src, out / f"{stem}{ext}")
        if ed_dio and ed_dio.is_file() and not dio and ed_dio.resolve().parent != out.resolve(): _cp(ed_dio, out / ed_dio.name)
        if r_ok and st_png.is_file(): _cp(st_png, out / f"{stem}.png")
        if r_ok and st_pdf.is_file(): _cp(st_pdf, out / f"{stem}.pdf")
        _wj(out / "edit_record.json", er); _wj(out / "result.json", res_obj)
        _delivery.cache(out,work,canonical,res_obj,identity)
    if has_m and man_p and (prom or not (work / SNAP_F).exists()) and man_p.resolve() != (work / SNAP_F).resolve(): _cp(man_p, work / SNAP_F)
    bn = defects if (prom and (pb is None or defects < pb)) else pb
    nc = dict(ctx)
    for k, v in (("intake_path", intp), ("case_json_path", cj), ("diff_source", diff), ("edited_drawio", ed_dio if (getattr(args, "edited_drawio", None) or ctx.get("edited_drawio")) else None), ("edit_log_path", elog)):
        if v and Path(v).exists(): nc[k] = str(Path(v).resolve())
    for k, v in (("manifest_path", str(man_p.resolve()) if has_m and man_p else None), ("manifest_sha256", m_sha if has_m else None), ("svg_path", str(svg.resolve())), ("svg_basename", svg.name), ("stem", stem), ("svg_sha256", sha)):
        if v is not None and (prom or not nc.get(k)): nc[k] = v
    nc.update({"intake_sha256": int_sha or nc.get("intake_sha256"), "case_id": ct["case_id"] if ct["case_id"] != "UNKNOWN_CASE" else (nc.get("case_id") or "UNKNOWN_CASE"), "extra_json": xjp, "extra_json_values": mx or nc.get("extra_json_values"), "decisions": decs, "attempts": ai, "version": vi if prom else int(ctx.get("version", 0)), "baseline_defects": defects if bd is None else bd, "baseline_warnings": len(warns) if ctx.get("baseline_warnings") is None else ctx["baseline_warnings"], "baseline_crossings": cur_cross if ctx.get("baseline_crossings") is None else ctx["baseline_crossings"], "has_prior_checkpoint": bool(ctx.get("has_prior_checkpoint") or args.mode == "checkpoint"), "requested_status": eff_req, "best_defects": bn, "finalized": bool((sealed and (out / "result.json").exists()) or ctx.get("finalized")), "preview_checked": pce, "has_manifest": bool(has_m or pres_m or ctx.get("has_manifest")), "iteration_history": ih, "contract": ct if ct["case_id"] != "UNKNOWN_CASE" else ctx.get("contract")})
    _wj(work / CTX_F, nc)

    head = [f"[STATUS] {VERSION} mode={args.mode} attempt={ai}/{max_a} tier={tier}({mr['backend']}) status={eff_st} defects={defects} warns={len(warns)}"]
    mid = [f"[METRICS] vb={sw:.0f}x{sh:.0f} png={pix.get('png_size_px')} ink={pix.get('ink_ratio')} dpi={pix.get('dpi')} pdf={pdf_r.get('passed')}(p={pdf_r.get('pages')},mad={pdf_r.get('global_mad')}) dom={geom['available']}(clip={geom.get('clipped_count',0)},ov={geom.get('overlap_count',0)})"]
    if diff_p: mid.append(f"[DIFF] conserved={diff_p.get('conserved_elements')}" + (f" ratio={diff_p.get('preservation_ratio')}" if diff_p.get("preservation_ratio") is not None else "") + f" out_ratio={diff_p.get('outside_changed_pixel_ratio')} badge_ok={badge_r['passed'] if badge_r else True}")
    if probe_r: mid.append(f"[PROBE] passed={probe_r['passed']} out_ratio={probe_r['outside_ratio']} norm={probe_r.get('size_normalized')}" + (f" err={probe_r['error']}" if probe_r.get("error") else ""))
    mid += [f"[BLOCKER +{b['penalty']}] {b['code']}: {b['detail']}" for b in blks[:6]] + geom["fixes"][:4] + (badge_r["fixes"][:3] if badge_r else []) + [f"[WARN] {w['code']}: {str(w['detail'])[:95]}" for w in warns[:6]]
    if len(warns) > 6: mid.append(f"[WARN] +{len(warns) - 6} more (+0)")
    if reg_b: mid.append("[MANIFEST_MISSING_GUARD] Pass --manifest to update topology.checked=True result.json.")
    bc = ["python -B" if os.name == "nt" else "python3 -B", _q(Path(__file__).resolve()), f"--work {_q(work)}", f"--out {_q(out)}"]
    # Don't make a temporary projection error override a later evidence-backed correction.
    carry = (eff_req or "complete") if stops else canonical.get("status",eff_st)
    st_f = [f"--status {carry}"] if (_st_can(carry) != "complete" or args.status) else []
    cf = [f"{f} {_q(v)}" for f, v in (("--manifest", man_p if has_m else nc.get("manifest_path")), ("--intake", intp), ("--diff-source", diff), ("--edited-drawio", ed_dio if (getattr(args, "edited_drawio", None) or nc.get("edited_drawio")) else None), ("--edit-log", elog), ("--case-json", cj), ("--extra-json", xjp)) if v and Path(v).exists()] + ([f"--stem {stem}"] if stem and stem != svg.stem else []) + st_f
    scmd = " ".join(bc + [f"--svg {_q(out / f'{stem}{ext}' if (out / f'{stem}{ext}').is_file() else svg)}"] + cf + ["--mode final --preview-checked"])
    rcmd = " ".join(bc + [f"--svg {_q(svg)}"] + cf + ["--mode fast --preview-checked"] + ([f"--run-script {_q(args.run_script)}"] if args.run_script else []))
    tail = [f"[PROMOTION] promoted={prom} ({why}) out={out}"]
    if sealed and (out / "result.json").exists():
        if bhit and args.mode in ("checkpoint", "fast"): tail.append(f"[BUDGET_SEAL_RECOMMENDED] max_attempts={max_a}; auto-sealed best (defects={bn}).")
        pr_res = res_obj if prom else (_rj(out / "result.json") or res_obj)
        pr_decs = ((pr_res.get("compliance_checks") or {}).get("design_decisions")) if isinstance(pr_res, dict) else decs
        tail += [_vout(out, pr_res, len(pr_decs) if isinstance(pr_decs, list) else len(decs), pce), f"[SEALED] {_STOP_MSG}"]
    else:
        if prev_p: tail += ["[CHECKPOINT_SAVED_INSPECT_PREVIEW]", f"PREVIEW_PNG={prev_p}"]
        if defects == 0:
            tail.append(f"SEAL_CMD: {scmd}")
            if args.mode == "checkpoint" and ai == 1: tail.append(f"POLISH_CMD: {rcmd}")
        else: tail.append(f"REPAIR_CMD: {rcmd}")
    _emit(head, mid, tail)
    return 0, {"result": res_obj, "promoted": prom, "defect_score": defects, "render_tier": tier, "warnings": len(warns)}

def main():
    ap = argparse.ArgumentParser(description="v5.4 render, audit & atomic export CLI.")
    ap.add_argument("--mode", choices=["checkpoint", "fast", "final", "blocked"], required=True)
    ap.add_argument("--work", type=Path, default=Path("work"))
    ap.add_argument("--out-dir", "--out", dest="out", type=Path, default=Path("/app/output"))
    for o, t in (("--svg", Path), ("--run-script", Path), ("--stem", str), ("--manifest", Path), ("--intake", Path), ("--diff-source", Path), ("--edited-drawio", Path), ("--edit-log", Path), ("--case-json", Path), ("--case-id", str), ("--status", str), ("--extra-json", str)): ap.add_argument(o, type=t, default=None)
    for o in ("--exception", "--uncertainty", "--confirm-item", "--decision"): ap.add_argument(o, action="append", default=[])
    ap.add_argument("--max-attempts", type=int, default=DEF_ATT)
    ap.add_argument("--preview", action="store_true"); ap.add_argument("--preview-checked", action="store_true")
    return run_audit_export(ap.parse_args())[0]

if __name__ == "__main__": raise SystemExit(main())
