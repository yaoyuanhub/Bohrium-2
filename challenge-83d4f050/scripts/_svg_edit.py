#!/usr/bin/env python3
"""Lossless lxml SVG & .drawio surgical editor with diff tracking."""
import base64 as _b64, hashlib, json, re, sys, urllib.parse as _up, zlib
from collections import Counter
from pathlib import Path
sys.dont_write_bytecode = True
try:
  from lxml import etree as _ET
  USING_LXML = True
except ImportError:
  import xml.etree.ElementTree as _ET
  USING_LXML = False
SVG_NS, XLINK_NS = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"
_FONT = "Arial,Helvetica,'Liberation Sans','DejaVu Sans','Noto Sans','Noto Sans CJK SC','Source Han Sans SC','WenQuanYi Micro Hei','WenQuanYi Zen Hei','Microsoft YaHei','SimHei',sans-serif"
_CSS = frozenset("stroke fill stroke-width stroke-dasharray opacity marker-end marker-start marker-mid font-family font-size font-weight font-style text-anchor display visibility".split())
_LV = frozenset("rect circle ellipse polygon polyline line path text image use".split())
_CAM = {"viewbox": "viewBox", "refx": "refX", "refy": "refY", "markerwidth": "markerWidth", "markerheight": "markerHeight", "markerunits": "markerUnits", "preserveaspectratio": "preserveAspectRatio"}
_MKS = {
  "inhibition": ("10", "14", "5", "7", "path", "M5,1 L5,13"),
  "catalysis": ("10", "10", "5", "5", "circle", "3.8"),
  "binding": ("10", "10", "5", "5", "circle", "3.6"),
  "unspecified": None,
  "activation": ("10", "10", "9", "5", "path", "M0,1 L10,5 L0,9 Z"),
}
_ln = lambda t: (t.split("}", 1)[1] if "}" in t else t) if isinstance(t, str) else ""
_st = lambda n: f"{{{SVG_NS}}}{n}"
_rt = lambda o: o.getroot() if hasattr(o, "getroot") else o
_xp = lambda: _ET.XMLParser(remove_comments=False, strip_cdata=False, resolve_entities=False, huge_tree=True)
_sha = lambda b: hashlib.sha256(b).hexdigest()
_ps = lambda s: [(k.strip(), v.strip()) for x in (s or "").split(";") if ":" in x for k, v in [x.split(":", 1)] if k.strip()]
def _rns(raw):
  if not USING_LXML:
    for m in re.finditer(r'xmlns(?::([\w.-]+))?\s*=\s*["\']([^"\']+)["\']', raw[:16384].decode("utf-8", "ignore")):
      try: _ET.register_namespace(m[1] or "", m[2])
      except Exception: pass
def _pb(raw):
  raw = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
  _rns(raw)
  el = _ET.fromstring(raw, parser=_xp()) if USING_LXML else _ET.fromstring(raw)
  return _ET.ElementTree(el), el
def _ser(tree, orig):
  md = re.match(rb"\s*(<\?xml[^?]*\?>\s*)", orig.lstrip(b"\xef\xbb\xbf"))
  et = tree if hasattr(tree, "getroot") else _ET.ElementTree(tree)
  b = _ET.tostring(et, encoding="utf-8", xml_declaration=False) if USING_LXML else _ET.tostring(_rt(tree), encoding="utf-8")
  d = ((md[1] + b) if md else b).replace(b"\r\n", b"\n").replace(b"\r", b"\n")
  return d if d.endswith(b"\n") else d + b"\n"
def _wj(p, o):
  q = Path(p); q.parent.mkdir(parents=True, exist_ok=True)
  q.write_text(json.dumps(o, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")
def load_svg(path):
  p = Path(path); _rns(p.read_bytes()[:16384])
  t = _ET.parse(str(p), parser=_xp()) if USING_LXML else _ET.parse(str(p))
  return t, t.getroot()
def find_by_id(root, eid):
  return next((e for e in _rt(root).iter() if _ln(e.tag) and e.get("id") == eid), None)
def find_text(root, query, regex=False, case_sensitive=True):
  pat = re.compile(query, 0 if case_sensitive else re.I) if regex else None
  hit = (lambda s: bool(pat.search(s))) if pat else (lambda s: query in s if case_sensitive else query.lower() in s.lower())
  out = []
  for el in _rt(root).iter():
    if _ln(el.tag) != "text": continue
    lts = [c for c in el.iter() if c is not el and _ln(c.tag) == "tspan" and not any(_ln(k.tag) == "tspan" for k in c)]
    if len(lts) > 1 or (len(lts) == 1 and ((el.text or "").strip() or (lts[0].tail or "").strip())):
      if sh := [c for c in lts if hit("".join(c.itertext()))]: out.extend(sh); continue
    tx = "".join(el.itertext())
    if hit(tx) or hit(" ".join(tx.split())): out.append(el)
  return out
def set_style_prop(elem, prop, val):
  pl, fd, out = prop.strip().lower(), False, []
  for k, v in _ps(elem.get("style")):
    if k.lower() == pl:
      fd = True
      if val is not None: out.append((k, str(val)))
    else: out.append((k, v))
  if not fd and val is not None: out.append((prop.strip(), str(val)))
  elem.set("style", ";".join(f"{k}:{v}" for k, v in out)) if out else elem.attrib.pop("style", None)
  return elem
def set_attr(elem, **attrs):
  for rk, val in attrs.items():
    k = f"{{{XLINK_NS}}}{rk[6:]}" if rk.startswith("xlink_") else (_CAM.get(rk.lower(), rk) if "_" not in rk else rk.replace("_", "-"))
    kl, sv = k.lower(), (None if val is None else str(val))
    elem.attrib.pop(k, None) if sv is None else elem.set(k, sv)
    if kl in _CSS:
      ov = "none" if sv is None and kl in ("stroke-dasharray", "marker-end", "marker-start") else sv
      if any(pk.lower() == kl for pk, _ in _ps(elem.get("style"))) or elem.get("class") or (sv is None and ov == "none"):
        set_style_prop(elem, k, ov)
  return elem
def _fit(node, txt, toks):
  pat = re.compile(rf"(?<!\w)({'|'.join(re.escape(t) for t in sorted(set(toks), key=len, reverse=True))})(?!\w)")
  pos, last, node.text = 0, None, ""
  for m in pat.finditer(txt):
    if pre := txt[pos:m.start()]:
      if last is None: node.text += pre
      else: last.tail = (last.tail or "") + pre
    sp = _ET.SubElement(node, _st("tspan"), **{"font-style": "italic"})
    sp.text, last, pos = m[1], sp, m.end()
  if pos < len(txt):
    if last is None: node.text += txt[pos:]
    else: last.tail = (last.tail or "") + txt[pos:]
def set_text(elem, new_text, italic_tokens=None):
  toks = [str(t) for t in (italic_tokens or ()) if str(t).strip()]
  cts, lns = [c for c in elem if _ln(c.tag) == "tspan"], str(new_text).split("\n")
  fx, fy = (cts[0].get("x"), cts[0].get("y")) if cts else (None, None)
  if len(lns) == 1 and not toks and len(elem) and _ln(elem.tag) in ("text", "tspan"):
    from _label_runs import revise
    if revise(elem, lns[0]): return elem
  if len(lns) == 1 and not toks and cts:
    m = re.match(r"^([^(]+?)(\s*\([^)]+\)\s*)$", lns[0]) if len(cts) == 2 else None
    if m: cts[0].text, cts[1].text, cts[0].tail, cts[1].tail = m[1], m[2], "", ""
    else:
      cts[0].text, cts[0].tail = lns[0], ""
      for ex in cts[1:]: ex.text = ex.tail = ""
    if (elem.text or "").strip(): elem.text = ""
    return elem
  for c in cts: elem.remove(c)
  if fx and not elem.get("x"): elem.set("x", fx)
  if fy and not elem.get("y"): elem.set("y", fy)
  if len(lns) == 1:
    _fit(elem, lns[0], toks) if toks else setattr(elem, "text", lns[0])
    return elem
  px, p_ = None, elem.getparent() if hasattr(elem, "getparent") else None
  par = p_ if p_ is not None and _ln(p_.tag) in ("text", "tspan") else None
  while p_ is not None and px is None and _ln(p_.tag) in ("text", "tspan"):
    px, p_ = p_.get("x"), p_.getparent()
  elem.text, xa = None, elem.get("x") or px or fx or "0"
  fs = elem.get("font-size") or next((v for k, v in _ps(elem.get("style")) if k.lower() == "font-size"), None)
  if not fs and par is not None: fs = par.get("font-size") or next((v for k, v in _ps(par.get("style")) if k.lower() == "font-size"), None)
  mf = re.search(r"[\d.]+", fs or "12")
  lh = f"{(float(mf[0]) if mf else 12.0) * 1.25:.1f}"
  for i, ln in enumerate(lns):
    ts = _ET.SubElement(elem, _st("tspan"), x=xa, dy="0" if i == 0 else lh)
    _fit(ts, ln, toks) if toks else setattr(ts, "text", ln)
  return elem
def ensure_marker(root, mid, kind="inhibition", color="#B91C1C"):
  r = _rt(root)
  if (ex := find_by_id(r, mid)) is not None: return ex
  kl = kind.strip().lower()
  k = "inhibition" if kl in ("inhibition", "tbar", "blunt", "block", "repress") else ("catalysis" if kl in ("catalysis", "circle", "open_circle") else ("binding" if kl in ("binding", "filled_circle", "dot") else ("unspecified" if kl in ("unspecified", "plain", "none", "headless") else "activation")))
  if (sp := _MKS[k]) is None: return None
  defs = next((c for c in r if _ln(c.tag) == "defs"), None)
  if defs is None: defs = _ET.Element(_st("defs")); r.insert(0, defs)
  mw, mh, rx, ry, ct, geo = sp
  mk = _ET.SubElement(defs, _st("marker"), id=mid, markerWidth=mw, markerHeight=mh, refX=rx, refY=ry, orient="auto", markerUnits="userSpaceOnUse")
  ca = {"d": geo, "stroke": color, "stroke-width": "2.6", "stroke-linecap": "round"} if k == "inhibition" else ({"cx": "5", "cy": "5", "r": geo, "fill": "#FFF" if k == "catalysis" else color, **({"stroke": color, "stroke-width": "1.8"} if k == "catalysis" else {})} if ct == "circle" else {"d": geo, "fill": color})
  _ET.SubElement(mk, _st(ct), **ca)
  return mk
def set_edge_marker(root, edge_elem, marker_end=None, marker_start=None, stroke=None, dasharray=None):
  r = _rt(root)
  col = stroke or edge_elem.get("stroke") or next((v for k, v in _ps(edge_elem.get("style")) if k.lower() == "stroke"), None)
  upd = ({} if stroke is None else {"stroke": stroke}) | ({} if dasharray is None else {"stroke-dasharray": None if str(dasharray).strip().lower() in ("", "none") else dasharray})
  for at, sp in (("marker-end", marker_end), ("marker-start", marker_start)):
    if sp is None: continue
    s = sp.strip()
    if not s or s.lower() in ("none", "unspecified", "plain", "headless"): upd[at] = None; continue
    m = re.match(r"^url\(\s*#([^)\s\"']+)\s*\)$", s)
    mid = m[1] if m else s.lstrip("#"); lo = mid.lower()
    if "unspec" in lo: upd[at] = None; continue
    k = "inhibition" if any(t in lo for t in ("inh", "tbar", "blunt", "block")) else ("catalysis" if any(t in lo for t in ("cat", "circ")) else ("binding" if "bind" in lo else "activation"))
    ensure_marker(r, mid, k, col or ("#B91C1C" if k == "inhibition" else "#1E293B"))
    upd[at] = f"url(#{mid})"
  return set_attr(edge_elem, **upd)
def add_ptm_badge(root, parent, bid, text, x, y, w=None, h=22.0, fill="#FEF3C7", stroke="#D97706", text_color="#92400E", avoid_borders=None, font_size=10.5):
  r = _rt(root); remove_by_id(r, bid)
  tw = sum(1.02 if ord(c) > 0x2E7F else (0.72 if c.isupper() else (0.36 if c in "ilI1.,:;|! " else 0.58)) for c in text) * font_size
  bw, bh, cx, cy = (max(28.0, round(tw + 16.0, 1)) if w is None else float(w)), float(h), float(x), float(y)
  ys = [float(b["y"] if isinstance(b, dict) else (b[0] if isinstance(b, (tuple, list)) else b)) for b in (avoid_borders or ())]
  req = bh / 2 + 16.0
  if ys and not all(abs(cy - by) >= req - 1e-6 for by in ys):
    pts = re.split(r"[\s,]+", (r.get("viewBox") or "").strip())
    try: vb = (float(pts[1]), float(pts[1]) + float(pts[3])) if len(pts) == 4 and pts[0] else None
    except ValueError: vb = None
    ok = lambda v: all(abs(v - by) >= req - 1e-6 for by in ys)
    cs = [v for by in ys for v in (by - req - .5, by + req + .5)] + [cy + s * k * 4 for k in range(1, 32) for s in (-1, 1)]
    cy = min([c for c in cs if ok(c) and (not vb or vb[0] <= c - bh / 2 and c + bh / 2 <= vb[1])] or [c for c in cs if ok(c)] or [cy], key=lambda c: abs(c - cy))
  g = _ET.SubElement(r if parent is None else parent, _st("g"), id=bid)
  _ET.SubElement(g, _st("rect"), id=f"{bid}-bg", x=f"{cx-bw/2:.1f}", y=f"{cy-bh/2:.1f}", width=f"{bw:.1f}", height=f"{bh:.1f}", rx=f"{bh/2:.1f}", ry=f"{bh/2:.1f}", fill=fill, stroke=stroke, **{"stroke-width": "1.3"})
  _ET.SubElement(g, _st("text"), id=f"{bid}-txt", x=f"{cx:.1f}", y=f"{cy+font_size*.35:.1f}", **{"text-anchor": "middle", "font-family": _FONT, "font-size": f"{font_size:.1f}", "font-weight": "700", "fill": text_color}).text = text
  return g
def add_element(parent, xml_str):
  kids = list(_pb(f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}">{xml_str.strip()}</svg>'.encode())[1])
  if not kids: raise ValueError("Empty XML fragment")
  for c in kids: parent.append(c)
  return kids[0] if len(kids) == 1 else kids[-1]
def remove_by_id(root, eid):
  r = _rt(root); el = find_by_id(r, eid)
  p = None if el is None else (el.getparent() if USING_LXML else next((q for q in r.iter() if _ln(q.tag) and any(c is el for c in q)), None))
  if p is None: return False
  p.remove(el); return True
def _fp(el):
  s = lambda n: [_ln(n.tag), sorted((k, " ".join(v.split())) for k, v in n.attrib.items()), " ".join((n.text or "").split()), " ".join((n.tail or "").split()), [s(c) for c in n if _ln(c.tag)]]
  return _sha(json.dumps(s(el), ensure_ascii=False, separators=(",", ":")).encode())[:16]
def _diff_b(ob, eb):
  o, e = _pb(ob)[1], _pb(eb)[1]
  oi = {x.get("id"): x for x in o.iter() if _ln(x.tag) and x.get("id")}
  ei = {x.get("id"): x for x in e.iter() if _ln(x.tag) and x.get("id")}
  top = {x.get("id") for x in (o, *o) if _ln(x.tag) and x.get("id")}
  os_, es_ = (set(oi) - top, set(ei) - top) if (set(oi) - top) else (set(oi), set(ei))
  add, rem, com, mod = sorted(es_ - os_), sorted(os_ - es_), sorted(os_ & es_), []
  for i in com:
    if _fp(oi[i]) == _fp(ei[i]): continue
    oe, ne = oi[i], ei[i]
    ot, nt = " ".join("".join(oe.itertext()).split()), " ".join("".join(ne.itertext()).split())
    ac = {k: {"before": oe.get(k), "after": ne.get(k)} for k in sorted(set(oe.attrib) | set(ne.attrib)) if oe.get(k) != ne.get(k)}
    mod.append({"id": i, "tag": _ln(ne.tag), **({"text_before": ot[:160], "text_after": nt[:160]} if ot != nt else {}), **({"attrs_changed": ac} if ac else {})})
  ip, it = len(com) - len(mod), len(os_)
  obg, ebg = Counter((_ln(x.tag), _fp(x)) for x in o.iter() if _ln(x.tag) in _LV), Counter((_ln(x.tag), _fp(x)) for x in e.iter() if _ln(x.tag) in _LV)
  sp, st = sum((obg & ebg).values()), sum(obg.values())
  sb, sa = _sha(ob), _sha(eb)
  return {"sha256_before": sb, "sha256_after": sa, "changed_bytes": sb != sa, "non_empty_diff": bool(mod or add or rem or _fp(o) != _fp(e)), "orig_id_count": it, "edited_id_count": len(es_), "preserved_count": sp if it < 3 else ip, "preservation_ratio": round(sp / st, 4) if it < 3 and st else (round(ip / it, 4) if it else 1.0), "modified_count": len(mod), "modified": mod[:50], "added": add[:50], "removed": rem[:50]}
def compute_svg_diff(orig_path, edited_path):
  """Element-level ID/text/attr diff and SHA-256 hashes."""
  return _diff_b(Path(orig_path).read_bytes(), Path(edited_path).read_bytes())
def save_svg_and_diff(tree, orig_path, out_svg_path, edit_record_path=None, notes=None):
  """Write UTF-8 no-BOM LF-only SVG, compute diff, optionally write edit record."""
  op, ep = Path(orig_path), Path(out_svg_path); ob = op.read_bytes(); data = _ser(tree, ob)
  if edit_record_path is not None:
    log = Path(edit_record_path)
    if any(log.resolve() == p.resolve() or (log.exists() and p.exists() and log.samefile(p)) for p in (op,ep)):
      raise ValueError("The edit record needs its own file.")
  if op.resolve() == ep.resolve() or (ep.exists() and op.samefile(ep)):
    raise ValueError("Keep the source. Write to a separate editable copy.")
  changes = _diff_b(ob, data)
  ep.parent.mkdir(parents=True, exist_ok=True); ep.write_bytes(data)
  rec = {"mode": "EDIT_EXISTING_SVG", "source_svg": str(op), "edited_svg": str(ep), "lxml_used": USING_LXML, "notes": notes, **changes,
         "operations": [{"op": "modify", **m} for m in changes["modified"]] +
                       [{"op": action, "id": key} for action in ("added", "removed") for key in changes[action]] or
                       ([{"op": "edit_svg", "detail": "Inspect unlabeled or top-level objects"}] if changes["non_empty_diff"] else [])}
  if edit_record_path is not None: _wj(edit_record_path, rec)
  return rec
def edit_drawio(src_path, out_path, edits, record_path=None):
  """Surgically edit .drawio (compressed/uncompressed) + optional record JSON."""
  sp, op = Path(src_path), Path(out_path); ob = sp.read_bytes(); tree, root = _pb(ob)
  def _dec(d):
    if len(d): return d[0], False
    rw = (d.text or "").strip()
    try: return _pb(_up.unquote(zlib.decompress(_b64.b64decode(rw), -15).decode()).encode())[1], True
    except Exception: return _pb(_up.unquote(rw).encode())[1], False
  def _df(gr, cid):
    for ch in gr:
      c = ch.find("mxCell") if _ln(ch.tag) in ("object", "UserObject") else (ch if _ln(ch.tag) == "mxCell" else None)
      if c is not None and cid in (ch.get("id"), c.get("id")): return ch, c
    return None, None
  pgs = [(None, "Page-1", root, False)] if _ln(root.tag) == "mxGraphModel" else [(d, d.get("name") or f"P{i+1}", *_dec(d)) for i, d in enumerate(root.findall(".//diagram"))]
  if not pgs: raise ValueError(f"No diagram in {sp}")
  touched=set()
  ocnt = sum(sum(1 for c in (m if m.find("root") is None else m.find("root")) if _ln(c.tag) in ("mxCell", "object", "UserObject")) for _, _, m, _ in pgs)
  app, skp, add, rem, mods, seq = [], [], [], [], set(), 1
  for i, ed in enumerate(edits):
    act, ps, cid = str(ed.get("op", "")).lower(), ed.get("page"), str(ed.get("id", ""))
    from _patches import page_number
    try:ix=page_number(pgs,ps)
    except ValueError:
      skp.append(dict(i=i,op=act,id=cid,reason="missing/ambiguous page"));continue
    m_=pgs[ix][2]
    gr = m_ if (r_ := m_.find("root")) is None else r_
    lbl = str(ed.get("label", ed.get("value", "")))
    if act in ("add_cell", "add_edge"):
      touched.add(ix)
      while not cid or _df(gr, cid)[0] is not None: cid, seq = f"edit-{act[4:]}-{seq}", seq + 1
      if act == "add_cell":
        c = _ET.SubElement(gr, "mxCell", id=cid, value=lbl, style=str(ed.get("style") or "rounded=1;whiteSpace=wrap;html=1;"), vertex="1", parent=str(ed.get("parent") or "1"))
        _ET.SubElement(c, "mxGeometry", x=str(ed.get("x", 0)), y=str(ed.get("y", 0)), width=str(ed.get("width", ed.get("w", 120))), height=str(ed.get("height", ed.get("h", 48))), **{"as": "geometry"})
      else:
        at = {"id": cid, "value": lbl, "style": str(ed.get("style") or "edgeStyle=orthogonalEdgeStyle;html=1;endArrow=classic;"), "edge": "1", "parent": str(ed.get("parent") or "1"), **{k: str(ed[k]) for k in ("source", "target") if ed.get(k)}}
        gm = _ET.SubElement(_ET.SubElement(gr, "mxCell", **at), "mxGeometry", relative="1", **{"as": "geometry"})
        if ed.get("waypoints"):
          ar = _ET.SubElement(gm, "Array", **{"as": "points"})
          for x_, y_ in ed["waypoints"]: _ET.SubElement(ar, "mxPoint", x=str(x_), y=str(y_))
      add.append(cid); app.append({"op": act, "id": cid,"page_index":ix}); continue
    w, c = _df(gr, cid)
    if c is None or act not in ("set_label", "set_style", "set_geometry", "remove_cell"):
      skp.append({"i": i, "op": act, "id": cid}); continue
    if sum(cid in (q.get("id"),q.find("mxCell").get("id") if q.find("mxCell") is not None else None) for q in gr)!=1:
      skp.append(dict(i=i,id=cid,reason="ambiguous cell"));continue
    if act == "set_label":
      old=w.get("label",c.get("value",""))
      if old!=ed.get("before",old) or old==lbl:
        skp.append(dict(i=i,id=cid,reason="old label mismatch/no change"));continue
    touched.add(ix)
    if act == "set_label":
      (w.set("label", lbl) if _ln(w.tag) in ("object", "UserObject") else c.set("value", lbl)); mods.add(str(ix)+":"+cid)
    elif act == "set_style":
      if isinstance(ed.get("props"), dict):
        kv = dict(tk.split("=", 1) for tk in c.get("style", "").split(";") if "=" in tk)
        flags = [tk for tk in c.get("style", "").split(";") if tk.strip() and "=" not in tk]
        for k, v in ed["props"].items():
          if v is None: kv.pop(k, None); flags = [f for f in flags if f != k]
          else: kv[k] = str(v)
        c.set("style", ";".join(flags + [f"{k}={v}" for k, v in kv.items()]) + ";")
      else: c.set("style", str(ed.get("style", "")))
      mods.add(str(ix)+":"+cid)
    elif act == "set_geometry":
      gm = c.find("mxGeometry")
      if gm is None: gm = _ET.SubElement(c, "mxGeometry", **{"as": "geometry"})
      for k in ("x", "y", "width", "height"):
        if ed.get(k) is not None: gm.set(k, str(ed[k]))
      mods.add(str(ix)+":"+cid)
    else:
      gr.remove(w); rem.append(cid)
    app.append({"op": act, "id": cid,"page_index":ix})
  for ix,(d, _, m_, comp) in enumerate(pgs):
    if ix not in touched:continue
    if d is None: continue
    if comp:
      for ch in list(d): d.remove(ch)
      co = zlib.compressobj(9, zlib.DEFLATED, -15)
      d.text = _b64.b64encode(co.compress(_up.quote(_ET.tostring(m_, encoding="utf-8").decode(), safe="~()*!.'").encode()) + co.flush()).decode("ascii")
    elif not len(d): d.text = None; d.append(m_)
  data = _ser(tree, ob); op.parent.mkdir(parents=True, exist_ok=True); op.write_bytes(data)
  pres = max(0, ocnt - len(mods) - len(rem))
  rec = {"mode": "EDIT_EXISTING_DRAWIO", "source_drawio": str(sp), "edited_drawio": str(op), "sha256_before": _sha(ob), "sha256_after": _sha(data), "orig_cell_count": ocnt, "preserved_count": pres, "preservation_ratio": round(pres / ocnt, 4) if ocnt else 1.0, "applied_count": len(app), "skipped_count": len(skp), "modified_ids": sorted(mods), "added_ids": add, "removed_ids": rem, "applied": app, "skipped": skp}
  if record_path is not None: _wj(record_path, rec)
  return rec
