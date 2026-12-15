#!/usr/bin/env python3
"""5-tier process-group SVG->PNG/PDF renderer + Tier 6 honest partial."""
from __future__ import annotations
import base64, contextlib, html, math, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.parse, zlib
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
try: from PIL import Image
except ImportError: Image = None  # type: ignore
try: import fitz
except ImportError: fitz = None  # type: ignore

DEFAULT_TIMEOUT_S, MAX_VP, MAX_PNG, MAX_PX, MAX_FB = 45.0, 8192, 6400, 36_000_000, 4800
_AL = {"pw": "playwright", "playwright_chromium": "playwright", "browser": "browser_cli", "chrome": "browser_cli", "chromium": "browser_cli", "edge": "browser_cli", "msedge": "browser_cli", "rsvg-convert": "rsvg", "rsvg_convert": "rsvg", "inkscape_cli": "inkscape"}
_PLEG: dict[str, bool] = {}

JS_DOM = r"""()=>{
const s=document.querySelector('svg');if(!s)return{available:false,error:'no_svg'};
const sr=s.getBoundingClientRect(),sm=s.getScreenCTM&&s.getScreenCTM(),ss=sm?Math.hypot(sm.a,sm.b)||1:1,ro=r=>({left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height});
const bad=e=>!!e.closest('defs,marker,clipPath,pattern,mask');
const vis=e=>{const c=getComputedStyle(e);return c.display!=='none'&&c.visibility!=='hidden'&&parseFloat(c.opacity||'1')>0.01;};
const fld=f=>!!(f&&f!=='none'&&f!=='transparent'&&f!=='rgba(0, 0, 0, 0)');
const textBoxes=[],shapeBoxes=[],nodeBoxes=[],edges=[],idRects={},vA=Math.max(1,sr.width*sr.height);
s.querySelectorAll('text').forEach((t,i)=>{if(!vis(t)||bad(t))return;
  const cs=getComputedStyle(t),ts=[...t.querySelectorAll('tspan')].filter(x=>!x.querySelector('tspan')&&(x.textContent||'').trim());
  (ts.length?ts:((t.textContent||'').trim()?[t]:[])).forEach(l=>{const r=l.getBoundingClientRect();if(r.width<=.2&&r.height<=.2)return;
    const lc=getComputedStyle(l),lm=(l.getScreenCTM&&l.getScreenCTM())||(t.getScreenCTM&&t.getScreenCTM()),ls=lm?Math.hypot(lm.a,lm.b)||ss:ss;
    textBoxes.push({parentIdx:i,id:l.id||t.id||'',text:(l.textContent||'').trim(),fontPx:parseFloat(lc.fontSize||cs.fontSize||'12')*(ls/ss),fontStyle:lc.fontStyle||cs.fontStyle||'normal',rect:ro(r)});});});
s.querySelectorAll('rect,ellipse,circle,path,polygon').forEach(sh=>{if(!vis(sh)||bad(sh))return;
  const r=sh.getBoundingClientRect();if(r.width<=.1&&r.height<=.1)return;
  const tg=sh.tagName.toLowerCase(),cs=getComputedStyle(sh),fl=(cs.fill||'').toLowerCase(),sk=(cs.stroke||'').toLowerCase();
  const fa=(fl.match(/^rgba\([^,]+,[^,]+,[^,]+,\s*([\d.]+)\s*\)$/)||[])[1];
  if(parseFloat(cs.fillOpacity||'1')*parseFloat(cs.opacity||'1')*(fa!==undefined?parseFloat(fa):1)<=0.15&&!fld(sk))return;
  shapeBoxes.push({tag:tg,id:sh.id||'',rect:ro(r),fill:fl,stroke:sk});
  if(tg!=='path'&&fld(fl)&&r.width>=12&&r.height>=12&&r.width*r.height/vA<=.18)nodeBoxes.push({id:sh.id||'',tag:tg,x:r.left,y:r.top,w:r.width,h:r.height});});
s.querySelectorAll('path,line,polyline').forEach(ed=>{if(!vis(ed)||bad(ed))return;
  const cs=getComputedStyle(ed),me=ed.getAttribute('marker-end')||cs.markerEnd||'',ms=ed.getAttribute('marker-start')||cs.markerStart||'';
  if(fld((cs.fill||'').toLowerCase())||(ed.tagName.toLowerCase()==='path'&&/[zZ]\s*$/.test((ed.getAttribute('d')||'').trim())))return;
  if(!((me&&me!=='none')||(ms&&ms!=='none')||/edge|arrow|link/i.test(ed.id||'')))return;
  try{const L=ed.getTotalLength(),m=ed.getScreenCTM();if(L<12||!m)return;
    const pts=[];for(let i=0;i<=10;i++){const p=ed.getPointAtLength(L*i/10);pts.push([m.a*p.x+m.c*p.y+m.e,m.b*p.x+m.d*p.y+m.f]);}
    edges.push({id:ed.id||'',samples:pts,rect:ro(ed.getBoundingClientRect())});}catch(e){}});
s.querySelectorAll('[id]').forEach(e=>{if(!bad(e)){const r=e.getBoundingClientRect();if(r.width>0||r.height>0)idRects[e.id]={tag:e.tagName.toLowerCase(),x:r.left,y:r.top,w:r.width,h:r.height};}});
return{available:true,viewport:{x:sr.left,y:sr.top,w:sr.width,h:sr.height},textBoxes,shapeBoxes,nodeBoxes,edges,idRects};}"""


def parse_svg_dimensions(svg_text):
    """Return (width, height) px from SVG viewBox or root width/height."""
    hd = (re.search(r"<svg\b[^>]*>", svg_text, re.I | re.S) or [svg_text[:4096]])[0]
    if mv := re.search(r'\bviewBox\s*=\s*["\']([^"\']+)["\']', hd, re.I):
        pts = re.split(r"[\s,]+", mv[1].strip())
        if len(pts) == 4:
            try:
                if (w := float(pts[2])) > 0 and (h := float(pts[3])) > 0: return w, h
            except ValueError: pass
    u = {"px": 1.0, "pt": 96 / 72, "in": 96.0, "cm": 96 / 2.54, "mm": 96 / 25.4}
    mw, mh = re.search(r'\bwidth\s*=\s*["\']([\d.]+)\s*(px|pt|mm|cm|in)?', hd, re.I), re.search(r'\bheight\s*=\s*["\']([\d.]+)\s*(px|pt|mm|cm|in)?', hd, re.I)
    return max(1.0, float(mw[1]) * u.get((mw[2] or "px").lower(), 1.0) if mw else 1280.0), max(1.0, float(mh[1]) * u.get((mh[2] or "px").lower(), 1.0) if mh else 780.0)


def _dis(d=()):
    ts = os.environ.get("BIO_SKILL_DISABLE_BACKENDS", "").split(",") + (d.split(",") if isinstance(d, str) else [x for i in (d or ()) for x in str(i).split(",")])
    return {_AL.get(t.strip().lower(), t.strip().lower()) for t in ts if t.strip()}


def _vp_dpr(w, h, sc):
    vw, vh, d = max(16, min(MAX_VP, math.ceil(w))), max(16, min(MAX_VP, math.ceil(h))), max(0.5, float(sc))
    if max(vw, vh) * d > MAX_PNG: d = MAX_PNG / max(vw, vh)
    if vw * vh * d * d > MAX_PX: d = min(d, math.sqrt(MAX_PX / (vw * vh)))
    return vw, vh, max(0.5, round(d, 3))


def _ok(p, kd):
    try:
        if (sz := p.stat().st_size) < 64: return False
        with p.open("rb") as f: hd = f.read(16); f.seek(max(0, sz - 1024)); tl = f.read(1024)
        return (hd.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in tl[-64:]) if kd == "png" else (hd.startswith(b"%PDF-") and b"%%EOF" in tl)
    except OSError: return False


def _kill(pr):
    try: subprocess.run(["taskkill", "/T", "/F", "/PID", str(pr.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10) if sys.platform == "win32" else os.killpg(os.getpgid(pr.pid), signal.SIGKILL)
    except Exception:
        try: pr.kill()
        except Exception: pass
    try: pr.wait(timeout=2)
    except Exception: pass


def _run(cmd, to=DEFAULT_TIMEOUT_S, env=None, watch=None):
    cf, ns = (subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0), sys.platform != "win32"
    if watch:
        op, kd = watch
        pr = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=cf, start_new_session=ns, env=env)
        t0, lsz, st = time.monotonic(), -1, None
        while True:
            if (rc := pr.poll()) is not None: return (0, "") if _ok(op, kd) else (rc, f"EXIT_{rc}")
            if _ok(op, kd):
                sz, now = (op.stat().st_size if op.exists() else -1), time.monotonic()
                if sz > 0 and sz == lsz and st is not None and now - st >= 0.35: _kill(pr); return 0, ""
                if sz != lsz: lsz, st = sz, now
            if time.monotonic() - t0 >= to: ok = _ok(op, kd); _kill(pr); return (0, "") if ok else (-9, f"TIMEOUT_{to:.1f}s")
            time.sleep(0.1)
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=cf, start_new_session=ns, env=env)
    try: _, err = pr.communicate(timeout=to); return pr.returncode, err
    except subprocess.TimeoutExpired: _kill(pr); return -9, f"TIMEOUT_{to:.1f}s"


@contextlib.contextmanager
def _tmp(pre):
    d = Path(tempfile.mkdtemp(prefix=pre))
    try: yield d
    finally: shutil.rmtree(str(d), ignore_errors=True)


def _stamp(p):
    if Image is None or not p.exists(): return None
    try:
        with Image.open(p) as im:
            sz = [im.width, im.height]
            if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                bg = Image.new("RGBA", im.size, (255, 255, 255, 255)); bg.alpha_composite(im.convert("RGBA")); rgb = bg.convert("RGB")
            else: rgb = im.convert("RGB")
            rgb.save(p, format="PNG", dpi=(300, 300)); return sz
    except Exception: return None


def _html(txt, vw, vh):
    b = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", txt.lstrip("\ufeff"))
    return f"<!doctype html><html><head><meta charset='utf-8'><style>@page{{size:{vw*.75:.2f}pt {vh*.75+.5:.2f}pt;margin:0;}}html,body{{margin:0;padding:0;width:{vw}px;height:{vh}px;background:#fff;overflow:hidden;}}body>svg{{display:block;width:{vw}px;height:{vh}px;}}</style></head><body>{b}</body></html>"


def _res(t, be, w, h, vw, vh, sc, pp, dp, psz, dom=None):
    return {"rendered": True, "tier": t, "backend": be, "svg_w": w, "svg_h": h, "vp_w": vw, "vp_h": vh, "scale": sc, "png_path": str(pp) if pp else None, "pdf_path": str(dp) if dp else None, "png_size": psz, "pdf_is_vector": bool(dp), "dom": dom}


def find_playwright_browser():
    """Scan Playwright Chromium caches (Linux & Windows)."""
    bs = [Path.home() / ".cache/ms-playwright", Path("/root/.cache/ms-playwright"), Path("/ms-playwright")]
    if (ep := os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()) and ep != "0": bs.insert(0, Path(ep))
    if la := os.environ.get("LOCALAPPDATA", "").strip(): bs.append(Path(la) / "ms-playwright")
    pts = ("chromium-*/chrome-win*/chrome.exe", "chromium_headless_shell-*/chrome-*/*shell*.exe") if sys.platform == "win32" else ("chromium-*/chrome-linux*/chrome", "chromium_headless_shell-*/chrome-*/*shell*")
    return next((str(h) for b in dict.fromkeys(bs) if b.is_dir() for pt in pts for h in sorted(b.glob(pt), reverse=True) if h.is_file() and (sys.platform == "win32" or os.access(str(h), os.X_OK))), None)


def find_system_browser():
    """Locate Chrome/Chromium/Edge CLI binary (system paths, then PW cache)."""
    cs = [shutil.which(n) for n in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "msedge")] + ["/usr/bin/chromium", "/usr/bin/google-chrome", "/opt/google/chrome/chrome", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    return next((c for c in cs if c and os.path.isfile(c)), None) or find_playwright_browser()


def _t1_pw(jobs, to):
    from playwright.sync_api import sync_playwright
    la = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--font-render-hinting=none"]
    tms, out = int(max(5.0, to) * 1000), {}
    ltms = min(35000, tms)
    with _tmp("bpw_") as td, sync_playwright() as pw:
        try: br = pw.chromium.launch(headless=True, args=la, timeout=ltms)
        except Exception:
            if not (exe := find_playwright_browser() or find_system_browser()): raise
            br = pw.chromium.launch(headless=True, executable_path=exe, args=la, timeout=ltms)
        try:
            for i, j in enumerate(jobs):
                st = Path(j["svg_path"]).read_text("utf-8", "replace"); w, h = parse_svg_dimensions(st)
                vw, vh, dpr = _vp_dpr(w, h, float(j.get("scale", 2.0)))
                hp = td / f"j{i}.html"; hp.write_text(_html(st, vw, vh), "utf-8")
                pp, dp = (Path(j["png_path"]) if j.get("png_path") else None), (Path(j["pdf_path"]) if j.get("pdf_path") else None)
                ctx = br.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=dpr)
                try:
                    pg = ctx.new_page()
                    pg.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "about:")) else r.abort())
                    pg.goto(hp.resolve().as_uri(), wait_until="load", timeout=tms)
                    try: pg.evaluate("()=>document.fonts&&document.fonts.ready")
                    except Exception: pass
                    pg.wait_for_timeout(80)
                    dom, psz = (pg.evaluate(JS_DOM) if j.get("want_dom") else None), None
                    if pp:
                        pp.parent.mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(pp), type="png")
                        if not _ok(pp, "png"): raise RuntimeError("bad PNG")
                        psz = _stamp(pp)
                    if dp:
                        dp.parent.mkdir(parents=True, exist_ok=True); pg.pdf(path=str(dp), print_background=True, prefer_css_page_size=True, page_ranges="1")
                        if not _ok(dp, "pdf"): raise RuntimeError("bad PDF")
                finally: ctx.close()
                out[j["key"]] = _res(1, "playwright_chromium", w, h, vw, vh, dpr, pp, dp, psz, dom)
        finally: br.close()
    return out


def _t2_cli(sp, pp, dp, sc, to):
    if not (exe := find_system_browser()): raise RuntimeError("no browser CLI")
    st = sp.read_text("utf-8", "replace"); w, h = parse_svg_dimensions(st); vw, vh, dpr = _vp_dpr(w, h, sc)
    dleg = "headless" in Path(exe).name.lower()
    ds, pl = f"{dpr:.3f}".rstrip("0").rstrip("."), _PLEG.get(exe, dleg)
    with _tmp("bcli_") as td:
        hp = td / "f.html"; hp.write_text(_html(st, vw, vh), "utf-8"); uri = hp.resolve().as_uri()
        def _exp(kd, op, fm, fl):
            nonlocal pl
            op.parent.mkdir(parents=True, exist_ok=True)
            if op.exists(): op.unlink()
            es = []
            for leg, tl, sf in ((pl, to if pl else min(18.0, to), "a"), (not pl, to, "b")):
                pf = td / f"p{kd}{sf}"
                cmd = [exe, "--headless" if leg else "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--no-first-run", "--disable-crash-reporter", f"--user-data-dir={pf}", "--hide-scrollbars", *(fl if leg else fm), uri]
                try:
                    rc, err = _run(cmd, tl, watch=(op, kd))
                    if rc == 0 and _ok(op, kd): pl = _PLEG[exe] = leg; return
                    es.append(err[:60])
                finally: shutil.rmtree(str(pf), ignore_errors=True)
            raise RuntimeError(f"cli {kd}: {'|'.join(es)}")
        psz = None
        if pp: f_ = [f"--window-size={vw},{vh}", f"--force-device-scale-factor={ds}", f"--screenshot={pp.resolve()}"]; _exp("png", pp, f_, f_); psz = _stamp(pp)
        if dp: _exp("pdf", dp, ["--no-pdf-header-footer", f"--print-to-pdf={dp.resolve()}"], ["--print-to-pdf-no-header", f"--print-to-pdf={dp.resolve()}"])
    return _res(2, f"browser_cli:{Path(exe).name}", w, h, vw, vh, dpr, pp, dp, psz)


def _run_exp(cmd, op, kd, to, env=None, tag="cli"):
    op.parent.mkdir(parents=True, exist_ok=True)
    rc, err = _run(cmd, to, env)
    if rc != 0 or not _ok(op, kd): raise RuntimeError(f"{tag} {kd}: {err[:90]}")
    return _stamp(op) if kd == "png" else None


def _t3_ink(sp, pp, dp, sc, to):
    if not (ink := shutil.which("inkscape")): raise RuntimeError("no inkscape")
    w, h = parse_svg_dimensions(sp.read_text("utf-8", "replace"))
    dpi = max(72, min(220 if abs(sc - 2.0) < 0.3 else round(96 * max(1.0, sc)), max(72, int(MAX_FB * 96 / max(w, h, 1.0)))))
    with _tmp("bink_") as td:
        (td / "c").mkdir(); (td / "k").mkdir()
        env = dict(os.environ, XDG_CONFIG_HOME=str(td / "c"), XDG_CACHE_HOME=str(td / "k"), NO_AT_BRIDGE="1")
        psz = _run_exp([ink, str(sp), "--export-type=png", f"--export-dpi={dpi}", "--export-background=#ffffff", "--export-background-opacity=1.0", f"--export-filename={pp}"], pp, "png", to, env, "ink") if pp else None
        if dp: _run_exp([ink, str(sp), "--export-type=pdf", f"--export-filename={dp}"], dp, "pdf", to, env, "ink")
    return _res(3, "inkscape_cli", w, h, math.ceil(w), math.ceil(h), round(dpi / 96, 3), pp, dp, psz)


def _t4_rsvg(sp, pp, dp, sc, to):
    if not (rs := shutil.which("rsvg-convert")): raise RuntimeError("no rsvg-convert")
    w, h = parse_svg_dimensions(sp.read_text("utf-8", "replace"))
    es = min(max(0.5, sc), MAX_FB / max(w, h, 1.0))
    dim = ["-w", str(max(16, min(MAX_FB, round(w * es))))] if w >= h else ["-h", str(max(16, min(MAX_FB, round(h * es))))]
    psz = _run_exp([rs, "-f", "png", "-b", "white", *dim, "-o", str(pp), str(sp)], pp, "png", to, tag="rsvg") if pp else None
    if dp: _run_exp([rs, "-f", "pdf", "-d", "96", "-p", "96", "-b", "white", "-o", str(dp), str(sp)], dp, "pdf", to, tag="rsvg")
    return _res(4, "rsvg_convert", w, h, math.ceil(w), math.ceil(h), round(es, 3), pp, dp, psz)


_CAIRO_SC = (
    "import sys,cairosvg;from pathlib import Path\n"
    "sp,op,kd,es=sys.argv[1],sys.argv[2],sys.argv[3],float(sys.argv[4])\n"
    "raw=Path(sp).read_bytes();fn=cairosvg.svg2png if kd=='png' else cairosvg.svg2pdf;kw={'scale':es} if kd=='png' else {}\n"
    "try: fn(bytestring=raw,write_to=op,background_color='white',**kw)\n"
    "except TypeError: fn(bytestring=raw,write_to=op,**kw)\n"
)


def _t5_cairo(sp, pp, dp, sc, to):
    w, h = parse_svg_dimensions(sp.read_text("utf-8", "replace"))
    es, psz = round(min(max(0.5, sc), MAX_FB / max(w, h, 1.0)), 3), None
    for out, kd in ((pp, "png"), (dp, "pdf")):
        if not out: continue
        r = _run_exp([sys.executable, "-B", "-c", _CAIRO_SC, str(sp), str(out), kd, str(es)], out, kd, to, tag="cairosvg")
        if kd == "png": psz = r
    return _res(5, "cairosvg", w, h, math.ceil(w), math.ceil(h), es, pp, dp, psz)


def render_batch(jobs, timeout_s=DEFAULT_TIMEOUT_S, disabled=()):
    """Render SVG jobs through Tiers 1->5, or honest Tier 6 partial."""
    dis, errs = _dis(disabled), []
    if not (dis & {"all", "playwright"}):
        try: return _t1_pw(jobs, timeout_s), errs
        except Exception as e: errs.append(f"T1_playwright: {e}")
    else: errs.append("T1_playwright: disabled")
    for nm, tag, fn in (("browser_cli", "T2_browser_cli", _t2_cli), ("inkscape", "T3_inkscape", _t3_ink), ("rsvg", "T4_rsvg", _t4_rsvg), ("cairosvg", "T5_cairosvg", _t5_cairo)):
        if dis & {"all", nm}: errs.append(f"{tag}: disabled"); continue
        try: return {j["key"]: fn(Path(j["svg_path"]), Path(j["png_path"]) if j.get("png_path") else None, Path(j["pdf_path"]) if j.get("pdf_path") else None, float(j.get("scale", 2.0)), float(j.get("timeout_s", timeout_s))) for j in jobs}, errs
        except Exception as e: errs.append(f"{tag}: {e}")
    return {j["key"]: {"rendered": False, "tier": 6, "backend": "none_honest_partial", "svg_w": (wh := parse_svg_dimensions(Path(j["svg_path"]).read_text("utf-8", "replace")) if Path(j["svg_path"]).is_file() else (0.0, 0.0))[0], "svg_h": wh[1], "vp_w": math.ceil(wh[0]), "vp_h": math.ceil(wh[1]), "scale": 0.0, "png_path": None, "pdf_path": None, "png_size": None, "pdf_is_vector": False, "dom": None, "errors": list(errs)} for j in jobs}, errs


def render_svg(svg_path, png_path, pdf_path=None, scale=2.0, timeout_s=DEFAULT_TIMEOUT_S, disabled=(), want_dom=False):
    """Render one SVG to PNG (and optional vector PDF) via Tiers 1->5."""
    rm, errs = render_batch([{"key": "m", "svg_path": str(svg_path), "png_path": str(png_path) if png_path else None, "pdf_path": str(pdf_path) if pdf_path else None, "scale": scale, "timeout_s": timeout_s, "want_dom": want_dom}], timeout_s, disabled)
    r = dict(rm["m"]); r.setdefault("errors", errs)
    if errs and r.get("rendered"): r["fallback_errors"] = errs
    return r


def measure_dom_geometry(svg_path, timeout_s=30.0, disabled=()):
    """Measure exact getBoundingClientRect() geometry via Playwright Chromium."""
    sp = Path(svg_path); w, h = parse_svg_dimensions(sp.read_text("utf-8", "replace"))
    if _dis(disabled) & {"all", "playwright"}: return {"available": False, "error": "playwright disabled", "svg_w": w, "svg_h": h}
    try: return {**(_t1_pw([{"key": "d", "svg_path": str(sp), "scale": 1.0, "want_dom": True}], timeout_s)["d"].get("dom") or {"available": False}), "svg_w": w, "svg_h": h}
    except Exception as e: return {"available": False, "error": str(e), "svg_w": w, "svg_h": h}


def export_pdf_from_svg_or_png(svg_path, pdf_path, png_path=None, timeout_s=DEFAULT_TIMEOUT_S, disabled=(), allow_raster_fallback=True):
    """Export vector PDF via Tiers 1->5; raster PNG fallback only if permitted."""
    op = Path(pdf_path); r = render_svg(svg_path, None, op, 1.0, timeout_s, disabled)
    if r.get("rendered") and _ok(op, "pdf"): return {"exported": True, "tier": r["tier"], "backend": r["backend"], "is_vector": True, "pdf_path": str(op), "errors": r.get("fallback_errors", [])}
    errs, pp = list(r.get("errors") or []), (Path(png_path) if png_path else None)
    if allow_raster_fallback and "raster" not in _dis(disabled) and pp and _ok(pp, "png") and Image is not None:
        try:
            op.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(pp) as im: im.convert("RGB").save(op, format="PDF", resolution=300.0)
            if _ok(op, "pdf"): return {"exported": True, "tier": 5, "backend": "pil_raster_png", "is_vector": False, "pdf_path": str(op), "errors": errs}
        except Exception as e: errs.append(f"pil:{e}")
    return {"exported": False, "tier": 6, "backend": "none_honest_partial", "is_vector": False, "pdf_path": None, "errors": errs}


def probe_backends():
    """Probe available rendering tiers and helper binaries."""
    import importlib, importlib.util as _iu
    def _has(m):
        try: return _iu.find_spec(m) is not None
        except Exception: return False
    def _imp_ok(m):
        try: importlib.import_module(m); return True
        except Exception: return False
    pw, cairo, pwe, sb, ink, rs, dis = _has("playwright"), _imp_ok("cairosvg"), find_playwright_browser(), find_system_browser(), shutil.which("inkscape"), shutil.which("rsvg-convert"), _dis()
    av = [{"tier": t, "name": n} for t, n, ok in ((1, "playwright", pw and bool(pwe or sb)), (2, "browser_cli", bool(sb)), (3, "inkscape", bool(ink)), (4, "rsvg", bool(rs)), (5, "cairosvg", cairo)) if ok and not (dis & {"all", n})]
    return {"playwright_pkg": pw, "playwright_browser": pwe, "browser_cli": sb, "inkscape": ink, "rsvg_convert": rs, "cairosvg": cairo, "pil": Image is not None, "pymupdf": fitz is not None, "pdftoppm": shutil.which("pdftoppm"), "pdffonts": shutil.which("pdffonts"), "disabled_env": sorted(dis), "available_tiers": av, "best_tier": av[0]["tier"] if av else 6}


def rasterize_pdf_roundtrip(pdf_path, out_png, dpi=150):
    """Rasterize page 1 of a PDF to PNG."""
    pp, op = Path(pdf_path), Path(out_png); op.parent.mkdir(parents=True, exist_ok=True)
    if fitz is not None:
        try:
            with fitz.open(str(pp)) as d:
                if len(d) >= 1: d[0].get_pixmap(dpi=dpi, alpha=False).save(str(op)); return _ok(op, "png")
        except Exception: pass
    return bool((pm := shutil.which("pdftoppm")) and _run([pm, "-png", "-r", str(dpi), "-f", "1", "-l", "1", "-singlefile", str(pp), str(op.with_suffix(""))])[0] == 0 and _ok(op, "png"))


def make_compact_preview(src_png, dst_preview, max_side=1600, max_bytes=450_000):
    """Create compact RGB PNG preview <= max_side and <= max_bytes."""
    sp, dp = Path(src_png), Path(dst_preview)
    if Image is None or not sp.exists(): return None
    dp.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(sp) as im:
        rgb = im.convert("RGB")
        if max(rgb.size) > max_side: s = max_side / max(rgb.size); rgb = rgb.resize((max(1, int(rgb.width * s)), max(1, int(rgb.height * s))), Image.Resampling.LANCZOS)
        rgb.save(dp, format="PNG", optimize=True)
        for f in (0.8, 0.65, 0.5):
            if dp.stat().st_size <= max_bytes: break
            rgb.resize((max(160, int(rgb.width * f)), max(160, int(rgb.height * f))), Image.Resampling.LANCZOS).save(dp, format="PNG", optimize=True)
    return dp


_DIO_F = "Arial,Helvetica,'Liberation Sans','DejaVu Sans','Noto Sans CJK SC','Source Han Sans SC','WenQuanYi Micro Hei','WenQuanYi Zen Hei','Noto Sans SC','Droid Sans Fallback','Microsoft YaHei',sans-serif"
_dq, _dlt = (lambda s: html.escape(str(s), quote=True)), (lambda t: t.rsplit("}", 1)[-1] if isinstance(t, str) else "")
def _df(v, d=0.0):
  try: x = float(v); return x if math.isfinite(x) else d
  except Exception: return d
def _dcol(v, d):
  s = (v or "").strip()
  return "none" if not s or s.lower() == "none" else (d if s.lower() == "default" else (f"#{s}" if re.fullmatch(r"[0-9A-Fa-f]{6}", s) else s))
def _dpoly(k, x, y, w, h):
  if k == "rhombus": return [(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)]
  if k == "hexagon": dx = min(w*.16, h*.45); return [(x+dx,y),(x+w-dx,y),(x+w,y+h/2),(x+w-dx,y+h),(x+dx,y+h),(x,y+h/2)]
  return [(x,y),(x+w,y+h/2),(x,y+h)] if k == "triangle" else []
def _dborder(inf, tx, ty, rxy=None):
  x, y, w, h, k = inf
  if rxy is not None: return x+rxy[0]*w, y+rxy[1]*h
  cx, cy = x+w/2, y+h/2; dx, dy = tx-cx, ty-cy
  if math.hypot(dx, dy) < 1e-3: return cx, cy
  if k == "ellipse": t = 1/math.hypot(dx/max(w/2,1e-3), dy/max(h/2,1e-3)); return cx+dx*t, cy+dy*t
  if pts := _dpoly(k, x, y, w, h):
    bt = None
    for i, (ax, ay) in enumerate(pts):
      bx, by = pts[(i+1)%len(pts)]
      if abs(dn := dx*(by-ay)-dy*(bx-ax)) < 1e-9: continue
      t, u = ((ax-cx)*(by-ay)-(ay-cy)*(bx-ax))/dn, ((ax-cx)*dy-(ay-cy)*dx)/dn
      if t > 0 and -1e-5 <= u <= 1.00001 and (bt is None or t < bt): bt = t
    if bt is not None: return cx+dx*bt, cy+dy*bt
  t = min((w/2)/abs(dx) if abs(dx)>1e-6 else 1e9, (h/2)/abs(dy) if abs(dy)>1e-6 else 1e9)
  return cx+dx*t, cy+dy*t
def _dmark(defs, kind, col, fl, st):
  k = (kind or "").strip().lower()
  if not k or k == "none": return None
  nk = "bar" if k in ("dash","bar","erone","ermandone","tee") else next((x for x in ("diamond","block","open","oval") if k.startswith(x)), "classic")
  mid = f"dm_{nk}_{'s' if st else 'e'}_{'f' if fl else 'h'}_{re.sub(r'[^0-9A-Za-z]+','',col)[:8] or 'c'}"
  if mid not in defs:
    c, f = _dq(col), (_dq(col) if fl else "#fff")
    mw, mh, rx, ry, b = {"bar":(8,12,4,6,f'<line x1="4" y1="1" x2="4" y2="11" stroke="{c}" stroke-width="2.2" stroke-linecap="round"/>'),"diamond":(10,9,1 if st else 9,4.5,f'<path d="M0,4.5L5,1L10,4.5L5,8Z" fill="{f}" stroke="{c}" stroke-width="1.2"/>'),"oval":(9,9,1.5 if st else 7.5,4.5,f'<circle cx="4.5" cy="4.5" r="3.1" fill="{f}" stroke="{c}" stroke-width="1.2"/>'),"open":(9,8,1 if st else 8,4,f'<path d="{"M8,1L1,4L8,7" if st else "M1,1L8,4L1,7"}" fill="none" stroke="{c}" stroke-width="1.5"/>'),"block":(10,8,1 if st else 8.5,4,f'<path d="{"M9,1L0.5,4L9,7Z" if st else "M0.5,1L9,4L0.5,7Z"}" fill="{f}" stroke="{c}"/>'),"classic":(10,8,1 if st else 8.5,4,f'<path d="{"M9,1L0.5,4L9,7L6.8,4Z" if st else "M0.5,1L9,4L0.5,7L2.7,4Z"}" fill="{f}" stroke="{c}"/>')}[nk]
    defs[mid] = f'<marker id="{mid}" markerUnits="userSpaceOnUse" markerWidth="{mw}" markerHeight="{mh}" refX="{rx}" refY="{ry}" orient="auto">{b}</marker>'
  return mid
def _druns(val):
  if not val: return []
  out = []
  for rl in re.sub(r"(?i)<br\s*/?>|</?(?:div|p|li|tr|h[1-6])[^>]*>", "\n", str(val)).splitlines():
    b = it = 0; rs = []
    for tk in re.split(r"(<[^>]+>)", rl):
      if not tk: continue
      if tk[0] == "<" and tk[-1] == ">":
        tl = (tk[1:-1].strip().lower().split() or [""])[0]
        if tl in ("b","strong"): b += 1
        elif tl in ("/b","/strong"): b = max(0, b-1)
        elif tl in ("i","em"): it += 1
        elif tl in ("/i","/em"): it = max(0, it-1)
      elif t := re.sub(r"[ \t]+", " ", html.unescape(tk).replace("\xa0", " ")):
        if rs and rs[-1][1:] == (b>0, it>0): rs[-1] = (rs[-1][0]+t, b>0, it>0)
        else: rs.append((t, b>0, it>0))
    if rs:
      rs[0], rs[-1] = (rs[0][0].lstrip(), *rs[0][1:]), (rs[-1][0].rstrip(), *rs[-1][1:])
      if rs := [r for r in rs if r[0]]: out.append(rs)
  return out
def render_drawio_to_svg(drawio_path, out_svg_path, page_index=0):
  """Render .drawio (compressed/uncompressed mxGraphModel) to editable SVG."""
  src_p, out_p = Path(drawio_path), Path(out_svg_path)
  if not src_p.is_file(): return None
  out_p.parent.mkdir(parents=True, exist_ok=True)
  if cli := (shutil.which("drawio") or shutil.which("diagrams.net")):
    xv = shutil.which("xvfb-run") if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") else None
    if os.name == "nt" or os.environ.get("DISPLAY") or xv:
      with _tmp("bdio_") as td:
        ts = td/"o.svg"
        if _run(([xv,"-a",cli] if xv else [cli])+["-x","-p",str(page_index),"-f","svg","-o",str(ts),str(src_p)], 15.0)[0] == 0 and ts.is_file() and ts.stat().st_size > 120:
          st = ts.read_text("utf-8", "replace")
          if "<svg" in st and "<text" in st and not re.search(r"<foreignObject|<filter|paint-order|&#8203;|\u200b", st, re.I):
            out_p.write_text(st, encoding="utf-8", newline="\n"); w, h = parse_svg_dimensions(st)
            return {"ok":True,"svg_path":str(out_p),"backend":"drawio_cli","width":w,"height":h}
  try:
    rt = ET.fromstring(src_p.read_text("utf-8-sig", "replace").lstrip("\ufeff").encode("utf-8"))
    ms = [rt] if _dlt(rt.tag) == "mxGraphModel" else []
    for d in ([] if ms else rt.iter()):
      if _dlt(d.tag) != "diagram": continue
      if len(d): ms.append(next((c for c in d if _dlt(c.tag) == "mxGraphModel"), d[0]))
      elif td := (d.text or "").strip():
        rs = None
        for wb in (-15, 15, 47):
          try: rs = zlib.decompress(base64.b64decode(td), wb).decode("utf-8", "replace"); break
          except Exception: pass
        inn = (rs if rs.lstrip().startswith("<") else urllib.parse.unquote(rs)) if rs else urllib.parse.unquote(td)
        if inn and "<" in inn: ms.append(ET.fromstring(inn.encode("utf-8")))
    if not ms: return None
    if type(page_index)!=int or not 0<=page_index<len(ms):return None
    mr=ms[page_index]
  except Exception: return None
  gr = next((c for c in mr if _dlt(c.tag) == "root"), mr); cs, ord_ = {}, []
  for ch in gr:
    ct = _dlt(ch.tag)
    if ct in ("object","UserObject"):
      if (cl := next((c for c in ch if _dlt(c.tag) == "mxCell"), None)) is None: continue
      cid, val = ch.get("id") or cl.get("id") or f"c_{len(ord_)}", (ch.get("label") if ch.get("label") is not None else (cl.get("value") or ""))
    elif ct == "mxCell": cl, cid, val = ch, ch.get("id") or f"c_{len(ord_)}", ch.get("value") or ""
    else: continue
    tk, kv, bs = set(), {}, ""
    for p in (cl.get("style") or "").split(";"):
      if not (p := p.strip()): continue
      if "=" in p: k, v = p.split("=", 1); kv[k.strip()] = v.strip()
      else: tk.add(p); bs = bs or p
    ge = next((c for c in cl if _dlt(c.tag) == "mxGeometry"), None)
    x, y, w, h = (_df(ge.get(k)) for k in ("x","y","width","height")) if ge is not None else (0.0,0.0,0.0,0.0)
    sp = tp = None; off, wpts = (0.0,0.0), []
    for gc in (ge if ge is not None else ()):
      gt, ga = _dlt(gc.tag), gc.get("as") or ""
      if gt == "mxPoint":
        pt = (_df(gc.get("x")), _df(gc.get("y")))
        if ga == "sourcePoint": sp = pt
        elif ga == "targetPoint": tp = pt
        elif ga == "offset": off = pt
      elif gt == "Array" and ga == "points": wpts = [(_df(m.get("x")), _df(m.get("y"))) for m in gc if _dlt(m.tag) == "mxPoint"]
    src, tgt, par = cl.get("source") or "", cl.get("target") or "", cl.get("parent") or ""
    ie = cl.get("edge") == "1" or bool(src or tgt)
    iv = (not ie) and (cl.get("vertex") == "1" or (cid not in ("0","1") and ge is not None))
    r = {"id":cid,"v":val,"tk":tk,"kv":kv,"sh":(kv.get("shape") or bs).lower(),"p":par,"s":src,"t":tgt,"ie":ie,"iv":iv,"x":x,"y":y,"w":w,"h":h,"rel":ge is not None and ge.get("relative")=="1","sp":sp,"tp":tp,"off":off,"pts":wpts,"i":len(ord_)}
    cs[cid] = r; ord_.append(r)
  rc = {}
  def _ar(cid, seen=()):
    if cid in rc: return rc[cid]
    c = cs[cid]; pid = c["p"]
    if pid in cs and pid not in ("0","1") and pid not in seen and not cs[pid]["ie"]:
      px, py, pw, ph = _ar(pid, (*seen, cid))
      ax, ay = (px+c["x"]*pw+c["off"][0], py+c["y"]*ph+c["off"][1]) if c["rel"] else (px+c["x"], py+c["y"])
    else: ax, ay = c["x"], c["y"]
    rc[cid] = (ax, ay, c["w"], c["h"]); return rc[cid]
  _ao = lambda pid: (_ar(pid)[:2] if pid in cs and pid not in ("0","1") and not cs[pid]["ie"] else (0.0,0.0))
  elbs, pids = {}, set()
  for c in ord_:
    if c["iv"] and c["p"] in cs:
      if cs[c["p"]]["ie"] and c["v"].strip(): elbs.setdefault(c["p"], []).append(c)
      elif not cs[c["p"]]["ie"] and c["p"] not in ("0","1"): pids.add(c["p"])
  vs, rts, xs, ys = [], {}, [], []
  for c in ord_:
    if not c["iv"] or (c["p"] in cs and cs[c["p"]]["ie"]): continue
    ax, ay, w, h = _ar(c["id"])
    if w <= 0 and h <= 0 and not c["v"].strip(): continue
    sl, tk, kv = c["sh"], c["tk"], c["kv"]
    kd = next((k for k in ("ellipse","rhombus","hexagon","triangle","swimlane") if k in sl or k in tk), "text" if ("text" in tk and kv.get("fillColor","none")=="none" and kv.get("strokeColor","none")=="none") else "rect")
    isc = kd == "swimlane" or kv.get("container") == "1" or "group" in tk or c["id"] in pids or (kv.get("verticalAlign") == "top" and w*h >= 25000)
    rts[c["id"]] = (ax, ay, max(1.0,w), max(1.0,h), kd); vs.append((c, ax, ay, w, h, kd, isc)); xs += [ax, ax+w]; ys += [ay, ay+h]
  for c in ord_:
    if c["ie"]:
      ox, oy = _ao(c["p"])
      for pt in ([c["sp"]] if c["sp"] else [])+([c["tp"]] if c["tp"] else [])+c["pts"]: xs.append(pt[0]+ox); ys.append(pt[1]+oy)
  pw_, ph_, pad = _df(mr.get("pageWidth")), _df(mr.get("pageHeight")), 24.0
  vx = 0.0 if (xs and pw_>0 and min(xs)>=0) else (math.floor(min(xs)-pad) if xs else 0.0)
  vy = 0.0 if (ys and ph_>0 and min(ys)>=0) else (math.floor(min(ys)-pad) if ys else 0.0)
  vw, vh = max(200.0, math.ceil(max(pw_, (max(xs)-vx+pad) if xs else (pw_ or 960.0)))), max(120.0, math.ceil(max(ph_, (max(ys)-vy+pad) if ys else (ph_ or 640.0))))
  uids, ff, _ew, q = set(), _dq(_DIO_F), (lambda t, fs: sum(fs*(1.0 if ord(ch)>0x2E7F else 0.56) for ch in t)), '"'
  def _sid(cid):
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(cid or "cell")); s = s if s and s[0].isalpha() else "c_"+s; o, n = s, 2
    while o in uids: o = f"{s}_{n}"; n += 1
    uids.add(o); return o
  def _dtxt(rl, x, y, w, h, kv, dc="#0F172A", dfs=12.0):
    if not rl: return []
    fs, fy = max(7.5, _df(kv.get("fontSize"), dfs)), int(_df(kv.get("fontStyle")))
    bw, bi, fc = bool(fy&1), bool(fy&2), _dcol(kv.get("fontColor"), dc)
    fc, al, va = _dq(dc if fc == "none" else fc), (kv.get("align") or "center").lower(), (kv.get("verticalAlign") or "middle").lower()
    sl_, sr_, st_, sb_, lh = _df(kv.get("spacingLeft"),6), _df(kv.get("spacingRight"),6), _df(kv.get("spacingTop"),5), _df(kv.get("spacingBottom"),4), fs*1.28
    if kv.get("whiteSpace") == "wrap" and w > 24 and (mn := max(1, int((h-4)/lh))) > 1:
      mw, wl = max(24.0, w-sl_-sr_), []
      for r in rl:
        pl = "".join(z[0] for z in r)
        if len(r) > 1 or _ew(pl, fs) <= mw: wl.append(r); continue
        cur, rb, ri = "", r[0][1], r[0][2]
        for tk in re.findall(r"[\u2E80-\u9FFF\uF900-\uFAFF]|\S+\s*|\s+", pl):
          if cur and _ew(cur+tk, fs) > mw and len(wl)+1 < mn: wl.append([(cur.rstrip(),rb,ri)]); cur = tk.lstrip()
          else: cur += tk
        if cur.strip(): wl.append([(cur.strip(),rb,ri)])
      rl = wl
    tx, anc = (x+sl_,"start") if al=="left" else ((x+w-sr_,"end") if al=="right" else (x+w/2,"middle"))
    n = len(rl); y0 = (y+st_+fs*.95) if va=="top" else ((y+h-sb_-(n-1)*lh-fs*.2) if va=="bottom" else (y+h/2-(n-1)*lh/2+fs*.35))
    ot = []
    for li, runs in enumerate(rl):
      yi = y0+li*lh
      if len(runs) == 1:
        t_, rb, ri = runs[0]
        ot.append(f'<text x="{tx:.1f}" y="{yi:.1f}" text-anchor="{anc}" font-family="{ff}" font-size="{fs:.1f}" fill="{fc}"{f" font-weight={q}700{q}" if (bw or rb) else ""}{f" font-style={q}italic{q}" if (bi or ri) else ""}>{html.escape(t_)}</text>')
      else:
        sp_ = "".join(f'<tspan{f" font-weight={q}700{q}" if (bw or rb) else ""}{f" font-style={q}italic{q}" if (bi or ri) else ""}>{html.escape(t_)}</tspan>' for t_, rb, ri in runs)
        ot.append(f'<text x="{tx:.1f}" y="{yi:.1f}" text-anchor="{anc}" font-family="{ff}" font-size="{fs:.1f}" fill="{fc}">{sp_}</text>')
    return ot
  conts, nodes = sorted([v for v in vs if v[6]], key=lambda v:(-(v[3]*v[4]), v[0]["i"])), [v for v in vs if not v[6]]
  defs, gc, gn, ge_ = {}, [], [], []
  for bk, tgt in ((conts, gc), (nodes, gn)):
    for c, x, y, w, h, kd, _ in bk:
      kv, tk = c["kv"], c["tk"]; ig = "group" in tk and "fillColor" not in kv and "strokeColor" not in kv
      fl, sk = ("none","none") if (ig or kd=="text") else (_dcol(kv.get("fillColor","#FFFFFF"),"#FFFFFF"), _dcol(kv.get("strokeColor","#334155"),"#334155"))
      sw, da = max(0.5,_df(kv.get("strokeWidth"),1.2)), (f' stroke-dasharray="{_dq(kv.get("dashPattern") or "6,4")}"' if kv.get("dashed")=="1" else "")
      op, fop = _df(kv.get("opacity"),100), _df(kv.get("fillOpacity"),100)
      op, fop = (op/100 if op>1 else op), (fop/100 if fop>1 else fop)
      opa, sa, els = (f' opacity="{op:.2f}"' if op<.99 else ""), f'fill="{_dq(fl)}"{f" fill-opacity={q}{fop:.2f}{q}" if fop<.99 else ""} stroke="{_dq(sk)}" stroke-width="{sw:.2f}"{da}', []
      if kd == "swimlane":
        ss, rx = max(20.0, min(h*.45, _df(kv.get("startSize"),26))), (min(6.0,h*.15) if kv.get("rounded")=="1" else 0.0)
        rxa = f' rx="{rx:.1f}" ry="{rx:.1f}"' if rx > 0 else ""
        els += [f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"{rxa} fill="#fff" stroke="{_dq(sk)}" stroke-width="{sw:.2f}"{da}/>', f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{ss:.1f}"{rxa} {sa}/>', f'<line x1="{x:.1f}" y1="{y+ss:.1f}" x2="{x+w:.1f}" y2="{y+ss:.1f}" stroke="{_dq(sk)}" stroke-width="{sw:.2f}"/>', *_dtxt(_druns(c["v"]),x,y,w,ss,{**kv,"fontStyle":kv.get("fontStyle","1")})]
      elif kd == "ellipse": els += [f'<ellipse cx="{x+w/2:.1f}" cy="{y+h/2:.1f}" rx="{w/2:.1f}" ry="{h/2:.1f}" {sa}/>', *_dtxt(_druns(c["v"]),x,y,w,h,kv)]
      elif pts := _dpoly(kd,x,y,w,h): els += [f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a,b in pts)}" {sa}/>', *_dtxt(_druns(c["v"]),x,y,w,h,kv)]
      else:
        if not ig and kd != "text":
          rx = min(8.0,h*.25,w*.25) if kv.get("rounded")=="1" else 0.0
          els.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}"{f" rx={q}{rx:.1f}{q} ry={q}{rx:.1f}{q}" if rx>0 else ""} {sa}/>')
        els += _dtxt(_druns(c["v"]),x,y,w,h,kv)
      if els: tgt.append(f'<g id="{_sid(c["id"])}"{opa}>{"".join(els)}</g>')
  ecnt = 0
  for c in ord_:
    if not c["ie"]: continue
    kv = c["kv"]; ox, oy = _ao(c["p"]); wpts = [(a+ox,b+oy) for a,b in c["pts"]]; si, ti = rts.get(c["s"]), rts.get(c["t"])
    ex_ = (_df(kv["exitX"]),_df(kv["exitY"])) if "exitX" in kv and "exitY" in kv else None
    en_ = (_df(kv["entryX"]),_df(kv["entryY"])) if "entryX" in kv and "entryY" in kv else None
    sr_ = wpts[0] if wpts else ((ti[0]+ti[2]/2,ti[1]+ti[3]/2) if ti else ((c["tp"][0]+ox,c["tp"][1]+oy) if c["tp"] else None))
    tr_ = wpts[-1] if wpts else ((si[0]+si[2]/2,si[1]+si[3]/2) if si else ((c["sp"][0]+ox,c["sp"][1]+oy) if c["sp"] else None))
    p0 = _dborder(si,sr_[0],sr_[1],ex_) if (si and sr_) else ((c["sp"][0]+ox,c["sp"][1]+oy) if c["sp"] else None)
    p1 = _dborder(ti,tr_[0],tr_[1],en_) if (ti and tr_) else ((c["tp"][0]+ox,c["tp"][1]+oy) if c["tp"] else None)
    if not (p0 and p1): continue
    pts = [p0, *wpts, p1]
    if not wpts and "orthogonal" in (kv.get("edgeStyle") or "").lower() and abs(p0[0]-p1[0])>14 and abs(p0[1]-p1[1])>14: my = (p0[1]+p1[1])/2; pts = [p0,(p0[0],my),(p1[0],my),p1]
    sc = _dcol(kv.get("strokeColor","#334155"),"#334155"); sc = "#334155" if sc=="none" else sc; sw = max(0.8,_df(kv.get("strokeWidth"),1.6))
    em, sm = _dmark(defs,kv.get("endArrow","classic"),sc,kv.get("endFill","1")!="0",False), _dmark(defs,kv.get("startArrow","none"),sc,kv.get("startFill","1")!="0",True)
    if em and (dl := math.hypot(pts[-1][0]-pts[-2][0],pts[-1][1]-pts[-2][1])) > 10: pts[-1] = (pts[-1][0]-(pts[-1][0]-pts[-2][0])/dl*2, pts[-1][1]-(pts[-1][1]-pts[-2][1])/dl*2)
    if sm and (dl := math.hypot(pts[1][0]-pts[0][0],pts[1][1]-pts[0][1])) > 10: pts[0] = (pts[0][0]+(pts[1][0]-pts[0][0])/dl*2, pts[0][1]+(pts[1][1]-pts[0][1])/dl*2)
    da, ma = (f' stroke-dasharray="{_dq(kv.get("dashPattern") or "6,4")}"' if kv.get("dashed")=="1" else ""), (f' marker-end="url(#{em})"' if em else "")+(f' marker-start="url(#{sm})"' if sm else "")
    els = [f'<path d="M {" L ".join(f"{a:.1f},{b:.1f}" for a,b in pts)}" fill="none" stroke="{_dq(sc)}" stroke-width="{sw:.2f}" stroke-linecap="round" stroke-linejoin="round"{da}{ma}/>']
    lr, lkv = _druns(c["v"]), kv
    if not lr and c["id"] in elbs: lc = elbs[c["id"]][0]; lr, lkv = _druns(lc["v"]), {**kv,**lc["kv"]}
    if lr:
      ls = [math.hypot(pts[i+1][0]-pts[i][0],pts[i+1][1]-pts[i][1]) for i in range(len(pts)-1)]
      hf, ac, mx, my = sum(ls)/2, 0.0, (pts[0][0]+pts[-1][0])/2, (pts[0][1]+pts[-1][1])/2
      for i, l in enumerate(ls):
        if ac+l >= hf and l > 1e-6: f = (hf-ac)/l; mx, my = pts[i][0]+(pts[i+1][0]-pts[i][0])*f, pts[i][1]+(pts[i+1][1]-pts[i][1])*f; break
        ac += l
      fs = max(8.5,_df(lkv.get("fontSize"),10.5)); lw, lh = max(_ew("".join(z[0] for z in ln),fs) for ln in lr)+10, len(lr)*fs*1.28+4; bx, by = mx-lw/2, my-lh/2
      els += [f'<path d="M{bx:.1f},{by:.1f}H{bx+lw:.1f}V{by+lh:.1f}H{bx:.1f}Z" fill="#fff" stroke="none"/>', *_dtxt(lr,bx,by,lw,lh,lkv,dc=sc,dfs=10.5)]
    ge_.append(f'<g id="{_sid(c["id"])}">{"".join(els)}</g>'); ecnt += 1
  ps = ['<?xml version="1.0" encoding="UTF-8"?>', f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(round(vw))}" height="{int(round(vh))}" viewBox="{vx:.0f} {vy:.0f} {vw:.0f} {vh:.0f}">', (f'<defs>{"".join(defs.values())}</defs>' if defs else ""), f'<rect id="drawio-bg" x="{vx:.0f}" y="{vy:.0f}" width="{vw:.0f}" height="{vh:.0f}" fill="#FFFFFF"/>', (f'<g id="layer-compartments">{"".join(gc)}</g>' if gc else ""), (f'<g id="layer-nodes">{"".join(gn)}</g>' if gn else ""), (f'<g id="layer-edges">{"".join(ge_)}</g>' if ge_ else ""), "</svg>"]
  out_p.write_text("\n".join(p for p in ps if p)+"\n", encoding="utf-8", newline="\n")
  return {"ok":True,"svg_path":str(out_p),"backend":"stdlib_mxgraph","width":vw,"height":vh,"nodes":len(conts)+len(nodes),"edges":ecnt}
