from common import *


def probe(a):
    root = P(a.input_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(root)
    for path in [a.work_dir, a.output_dir]:
        P(path).mkdir(parents=True, exist_ok=True)
    fs = fonts()
    tools = {
        x: shutil.which(x)
        for x in "pdftotext pdfimages pdftoppm pdfinfo pdffonts pdftops tesseract rsvg-convert inkscape cairosvg chromium chromium-browser google-chrome playwright libreoffice soffice latex xelatex pdflatex gs gswin64c fc-list mutool magick convert".split()
    }
    if P("C:/Program Files/Google/Chrome/Application/chrome.exe").exists():
        tools["chrome"] = "C:/Program Files/Google/Chrome/Application/chrome.exe"
    modules = {}
    for (
        x
    ) in "fitz pdfplumber pypdf matplotlib numpy pandas scipy PIL lxml cairosvg svgwrite reportlab openpyxl yaml weasyprint playwright pytesseract xlrd".split():
        try:
            modules[x] = dict(
                available=True, version=getattr(importlib.import_module(x), "__version__", "unknown")
            )
        except Exception as e:
            modules[x] = dict(available=False, error=str(e))
    files = [
        dict(relative=str(f.relative_to(root)), path=str(f), extension=f.suffix, bytes=f.stat().st_size)
        for f in sorted(root.rglob("*"))
        if f.is_file()
    ]
    case = js(root / "case.json") if (root / "case.json").exists() else {}
    task = read(root / "task.md") if (root / "task.md").exists() else ""
    res = next(
        (
            P(p)
            for p in [
                a.resources_file,
                "environment/resources.yaml",
                "/app/environment/resources.yaml",
                "/input/resources.yaml",
            ]
            if p and P(p).is_file()
        ),
        None,
    )
    pref = (
        [x for x in latin.split(", ") if x in fs][:3] + [x for x in cjk if x in fs][:2] + ["sans-serif"]
    )
    return report(
        a,
        dict(
            system=platform.platform(),
            python=sys.version,
            executable=sys.executable,
            cwd=str(P.cwd()),
            files=files,
            case=case,
            case_id=case.get("case_id") or case.get("id"),
            task_preview=task[:12000],
            task_length=len(task),
            resources_file=str(res) if res else None,
            resources=read(res)[:4000] if res else None,
            commands=tools,
            missing=[k for k, v in tools.items() if not v],
            modules=modules,
            fonts=fs,
            font_stack=pref,
            suggested=[
                k
                for k in [
                    "rsvg-convert",
                    "inkscape",
                    "cairosvg",
                    "chromium",
                    "chrome",
                    "fitz",
                    "libreoffice",
                ]
                if tools.get(k) or modules.get(k, {}).get("available")
            ],
        ),
    )


def pdf(f, a):
    pages = []
    tables = []
    errors = []
    imgs = {}
    doc = None

    def record(t, b):
        pages.append(
            dict(page=len(pages) + 1, text=t, char_count=len(t.strip()), ocr_used=False, backend=b)
        )

    try:
        import fitz

        doc = fitz.open(f)
        for page in doc:
            record(page.get_text(), "fitz")
    except Exception as e:
        errors.append("fitz " + str(e))
    try:
        import pdfplumber

        with pdfplumber.open(f) as book:
            for n, p in enumerate(book.pages, 1):
                if n > len(pages):
                    record(p.extract_text() or "", "pdfplumber")
                try:
                    for j, t in enumerate(p.extract_tables(), 1):
                        rows = [r for r in t if any(str(v or "").strip() for v in r)]
                        tables.append(dict(page=n, index=j, rows=rows[:50], total=len(rows)))
                except Exception as e:
                    errors.append([n, str(e)])
    except Exception as e:
        errors.append("pdfplumber " + str(e))
    if not pages:
        try:
            for t in cmd("pdftotext", "-layout", f, "-").rstrip("\f").split("\f"):
                record(t, "pdftotext")
        except Exception as e:
            errors.append(str(e))

    def render(folder, n, dpi):
        folder.mkdir(parents=True, exist_ok=True)
        base = folder / f"page-{n}"
        path = base.with_suffix(".png")
        try:
            if doc is None:
                raise RuntimeError("fitz unavailable")
            doc[n - 1].get_pixmap(dpi=dpi).save(str(path))
        except Exception as e:
            errors.append([n, str(e)])
            try:
                cmd("pdftoppm", "-png", "-f", n, "-l", n, "-singlefile", "-r", dpi, f, base)
            except Exception as err:
                errors.append([n, str(err)])
                return
        imgs[n] = str(path)

    if a.render_pages_dir:
        for n in range(1, min(12, len(pages)) + 1):
            render(P(a.render_pages_dir), n, 150)
    regular = imgs.copy()
    parent = P(a.out).parent if a.out else P.cwd()
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        for row in pages:
            n = row["page"]
            if len(row["text"].strip()) >= 20:
                continue
            if a.no_ocr:
                row["ocr_status"] = "disabled"
                continue
            if not shutil.which("tesseract"):
                row["ocr_status"] = "unavailable"
                continue
            if not regular:
                render(P(temp), n, 200)
            if n not in imgs:
                row["ocr_status"] = "missing page image"
                continue
            try:
                t = cmd("tesseract", imgs[n], "stdout").strip()
                row["ocr_status"] = "recognized" if t else "empty"
                if t:
                    row.update(original_text=row["text"], text=t, ocr_used=True, char_count=len(t))
            except Exception as e:
                row["ocr_status"] = str(e)
    return dict(
        pages=pages,
        tables=tables,
        errors=errors,
        page_images=regular,
        status="PASS" if pages else "FAIL",
    )


def extract(a):
    f = P(a.file)
    ext = f.suffix.lower()
    d = dict(file=str(f))
    if ext == ".pdf":
        d.update(pdf(f, a))
    elif ext == ".json" and isinstance(js(f), dict):
        d.update(keys=list(js(f)), content=js(f))
    elif ext in (".json", ".csv", ".tsv", ".xls", ".xlsx", ".xlsm"):
        cols, rows, sheets = table(f)
        profile = {}
        for c in cols:
            v = [r[c] for r in rows if r.get(c) != None and str(r[c]).strip()]
            z = [num(x) for x in v]
            m = dict(nonempty=len(z), missing=len(rows) - len(z))
            if z and None not in z:
                m.update(min=round(min(z), 6), max=round(max(z), 6), mean=round(statistics.mean(z), 6))
            else:
                u = uniq(map(str, v))
                m.update(unique=len(u), categories=u[:30])
            profile[c] = m
        d.update(columns=cols, row_count=len(rows), sample=rows[:15], profile=profile, sheets=sheets)
    elif ext == ".svg":
        g = parse(f).getroot()
        labels = []
        families = set()
        for x in g.iter():
            style = {
                k.strip(): v.strip()
                for k, v in [s.split(":", 1) for s in x.get("style", "").split(";") if ":" in s]
            }
            for value in [x.get("font-family"), style.get("font-family")]:
                if value:
                    families.add(value)
            if tag(x) == "text":
                labels.append(
                    dict(
                        id=x.get("id"),
                        entity_id=next(
                            (p.get("data-id") or p.get("id") for p in x.iterancestors() if p.get("id")),
                            None,
                        ),
                        text=full(x),
                        x=x.get("x"),
                        y=x.get("y"),
                        font_size=x.get("font-size", style.get("font-size")),
                        attrs=dict(x.attrib),
                    )
                )
        d.update(
            viewBox=g.get("viewBox"),
            width=g.get("width"),
            height=g.get("height"),
            root=dict(g.attrib),
            groups=[
                dict(
                    id=x.get("id"),
                    label=x.get("{http://www.inkscape.org/namespaces/inkscape}label"),
                    children=len(x),
                )
                for x in g
                if tag(x) == "g"
            ],
            elements=sum(1 for x in g.iter()),
            markers=[dict(m.attrib) for m in find(g, "marker")],
            images=len(find(g, "image")),
            texts=labels,
            fonts=sorted(families),
        )
    else:
        text = read(f)
        lines = text.splitlines()
        heads = []
        clues = []
        for n, t in enumerate(lines, 1):
            if t.startswith("#"):
                heads.append([n, t])
            for m in re.finditer(
                r"\d+(?:\.\d+)?\s*(?:[umµμnkMG]?(?:mol|Pa|Hz|g|m|V|A|W|M|L|s)|dB|°C|h|min|倍|×|%)", t
            ):
                i = max(0, m.start() - 60)
                clues.append([n, m.group(), t[i : i + 160]])
        d.update(
            text=text,
            lines=len(lines),
            characters=len(text),
            headings=heads[:50],
            quantities=clues[:100],
        )
    return report(a, d, int(d.get("status") == "FAIL"))
