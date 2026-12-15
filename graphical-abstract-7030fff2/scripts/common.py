import csv, sys, json, math, os, re, shutil, tempfile, subprocess, hashlib, datetime, platform, statistics, importlib
from pathlib import Path as P
from lxml import etree as E


def read(f):
    return P(f).read_text("utf-8-sig")


def js(f):
    return json.loads(read(f))


def save(f, v):
    if f:
        p = P(f)
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(
            v
            if isinstance(v, str)
            else json.dumps(v, ensure_ascii=False, indent=2, allow_nan=False, default=str),
            "utf8",
        )


def parse(f):
    return E.parse(str(f), E.XMLParser(resolve_entities=False, no_network=True))


def tag(e):
    return E.QName(e).localname if isinstance(e.tag, str) else ""


def find(g, k):
    return [e for e in g.iter() if tag(e) == k]


def first(g, *ks):
    return next((e for e in g.iter() if tag(e) in ks), None)


def full(e):
    return "".join(e.itertext())


def num(x):
    try:
        z = float(x)
        if math.isfinite(z) and not isinstance(x, bool):
            return z
    except (TypeError, ValueError):
        pass


def val(x):
    m = re.search(r"-?\d+(?:\.\d+)?", str(x))
    return float(m[0]) if m else None


def uniq(x):
    return list(dict.fromkeys(x))


def cmd(*args, timeout=60):
    p = subprocess.run(list(map(str, args)), capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf8", "replace")[-600:] or p.returncode)
    return p.stdout.decode("utf8", "replace")


def table(f, sheet=None, wrapped=False):
    ext = P(f).suffix.lower()
    sheets = []
    if ext == ".json":
        rows = js(f)
        if wrapped and isinstance(rows, dict):
            rows = rows.get("rows") or rows.get("data")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("Expected row array")
        cols = uniq(k for r in rows for k in r.keys())
    elif ext in (".xlsx", ".xlsm", ".xls"):
        if ext == ".xls":
            import xlrd

            b = xlrd.open_workbook(str(f))
            sheets = b.sheet_names()
            w = b.sheet_by_name(sheet) if isinstance(sheet, str) else b.sheet_by_index(sheet or 0)
            data = [w.row_values(i) for i in range(w.nrows)]
        else:
            import openpyxl

            b = openpyxl.load_workbook(f, data_only=True, read_only=True)
            sheets = b.sheetnames
            data = list(b[sheet if isinstance(sheet, str) else sheets[sheet or 0]].values)
            b.close()
        cols = list(map(str, data[0]))
        rows = [dict(zip(cols, r)) for r in data[1:]]
    elif ext in (".csv", ".tsv"):
        with open(f, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="\t" if ext == ".tsv" else ",")
            cols = reader.fieldnames
            rows = list(reader)
    else:
        raise ValueError("Unsupported table " + ext)
    return cols, rows, sheets


def fonts():
    try:
        return sorted(
            set(a.strip() for a in re.split("[,\n]", cmd("fc-list", ":", "family")) if a.strip())
        )
    except Exception:
        return [p.stem for p in P("C:/Windows/Fonts").glob("*")] + (
            ["Microsoft YaHei", "Arial"] if P("C:/Windows/Fonts/msyh.ttc").exists() else []
        )


latin = "Arial, Helvetica, Liberation Sans, DejaVu Sans"
cjk = [
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "WenQuanYi Micro Hei",
    "Source Han Sans SC",
    "Droid Sans Fallback",
    "Microsoft YaHei",
    "SimHei",
]


def family(d, override=None):
    f = d.get("font_family") or latin + ", sans-serif"
    if not override and re.search("[一-鿿、。；，：]", str(d)):
        fs = fonts()
        a = next((x for x in cjk if x in fs), None)
        if not a:
            try:
                a = cmd("fc-list", ":lang=zh", "family").splitlines()[0].split(",")[0]
            except Exception:
                pass
        if a:
            f = a + ", " + f
    return override or f


presets = js(P(__file__).resolve().parents[1] / "guide/presets.json")


def config(k):
    return presets.get(k, presets["elsevier_ga"])


def lists(d):
    p = d.get("panels") or d.get("stages") or d.get("compartments") or []
    n = d.get("nodes") if "nodes" in d else d.get("entities", [])
    e = d.get("edges") or d.get("relations") or []
    for i, x in enumerate(e, 1):
        x.setdefault("id", "e" + str(i))
    return p, n, e, d.get("embedded_bars", [])


def owner(x):
    return x.get("panel") or x.get("stage") or x.get("compartment")


def rel(x):
    return x.get("relation_type") or x.get("flow_type") or "causal"


relations = {}
for names, c, w, dash, m in [
    ("causal activates", "0072B2", 2, "", "arrow"),
    ("leads_to", "009E73", 2, "", "arrow"),
    ("transforms converts", "0284C7", 2, "", "arrow"),
    ("phosphorylates", "6D28D9", 2, "", "arrow"),
    ("transcribes", "7C3AED", 2, "", "arrow"),
    ("translocates", "009E73", 1.9, "7,3", "arrow"),
    ("binds", "334155", 1.9, "", "dot"),
    ("inhibits suppresses", "D55E00", 2.2, "", "T"),
    ("feedback_positive", "009E73", 1.8, "6,3", "arrow"),
    ("feedback_negative", "D55E00", 2, "6,3", "T"),
    ("energy", "E69F00", 2.1, "", "arrow"),
    ("signal", "6D28D9", 1.8, "5,3", "open"),
    ("indirect", "475569", 1.7, "5,4", "open"),
    ("compares", "475569", 1.6, "3,3", "none"),
    ("unconfirmed", "64748B", 1.6, "3,3", "open"),
]:
    for key in names.split():
        relations[key] = ("#" + c, w, dash, m)


def put(g, k, **attrs):
    e = E.SubElement(g, "{http://www.w3.org/2000/svg}" + k)
    for a, v in attrs.items():
        if v is not None:
            e.set(a.replace("_", "-"), fmt(v))
    return e


def fmt(v):
    return str(round(v, 4)) if isinstance(v, float) else str(v)


def svg(W, H, mm, hh):
    return E.Element(
        "{http://www.w3.org/2000/svg}svg",
        nsmap={None: "http://www.w3.org/2000/svg"},
        version="1.1",
        width=fmt(mm) + "mm",
        height=fmt(hh) + "mm",
        viewBox=f"0 0 {W} {H}",
    )


def dump(f, g):
    P(f).parent.mkdir(parents=True, exist_ok=True)
    P(f).write_bytes(E.tostring(g, encoding="UTF-8", xml_declaration=True))


def box(g, x, y, w, h, fill, stroke=None, sw=None, r=0, **a):
    return put(
        g, "rect", x=x, y=y, width=w, height=h, rx=r, fill=fill, stroke=stroke, stroke_width=sw, **a
    )


def line(g, x, y, u, v, c="#475569", w=1, **a):
    return put(g, "line", x1=x, y1=y, x2=u, y2=v, stroke=c, stroke_width=w, **a)


def txt(g, x, y, s, z=11, c="#172B42", bold=False, anchor="middle", **a):
    e = put(
        g,
        "text",
        x=x,
        y=y,
        font_size=z,
        fill=c,
        font_weight="bold" if bold else None,
        text_anchor=anchor,
        **a,
    )
    put(e, "tspan", x=x, dy=0).text = str(s)
    return e


def overlap(a, b, p=0):
    x, y, w, h = a
    u, v, m, n = b
    return min(x + w, u + m) - max(x, u) > -p and min(y + h, v + n) - max(y, v) > -p


def ref(x):
    return json.dumps(x.get("source_ref"), ensure_ascii=False) if x.get("source_ref") else None


def report(a, d, code=0):
    save(a.out, d)
    print(
        json.dumps(d, ensure_ascii=False, default=str)[:500]
        if not a.out
        else json.dumps({"report": str(a.out), "status": d.get("status", "written")})
    )
    return code
