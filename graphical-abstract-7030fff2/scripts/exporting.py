from common import *


def convert(a):
    src = P(a.svg).resolve()
    dpi = a.dpi
    files = {
        k: P(getattr(a, "out_" + k, None) or src.with_suffix("." + k)).resolve()
        for k in ("pdf", "png", "tiff", "eps")
        if k in ("pdf", "png") or getattr(a, "out_" + k, None)
    }
    if len(set([src, *files.values(), P(a.out_audit).resolve()])) != len(files) + 2:
        raise ValueError("distinct output paths required")
    states = {}
    ok = {}
    for k, path in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        attempts = []
        state = dict(attempts=attempts, success=False)
        states[k] = state
        if a.skip_export and k in ("pdf", "png"):
            ok[k] = path.is_file()
            state.update(success=ok[k], backend="existing")
            continue
        backends = dict(
            pdf="rsvg-convert inkscape cairosvg browser fitz libreoffice soffice",
            png="rsvg-convert inkscape cairosvg fitz pdftoppm",
            eps="inkscape pdftops gs gswin64c",
            tiff="Pillow",
        )
        with tempfile.TemporaryDirectory(dir=path.parent) as t:
            for key in backends[k].split():
                ext = "." + k
                f = P(t).resolve() / (key + ext)
                pdf = files["pdf"]
                scale = max(1, dpi / 96)
                try:
                    if key == "rsvg-convert":
                        cmd(key, "-f", k, "-o", f, *(["-z", f"{scale:.3f}"] if k == "png" else []), src)
                    elif key == "inkscape":
                        cmd(
                            key,
                            src,
                            "--export-filename=" + str(f),
                            *(["--export-dpi=" + str(dpi)] if k == "png" else []),
                        )
                    elif key == "cairosvg":
                        import cairosvg

                        getattr(cairosvg, "svg2" + k)(
                            url=str(src), write_to=str(f), scale=scale if k == "png" else 1
                        )
                    elif key == "browser":
                        exe = next(
                            (
                                shutil.which(e)
                                for e in ("chromium", "chromium-browser", "google-chrome", "chrome")
                                if shutil.which(e)
                            ),
                            None,
                        )
                        if not exe and os.name == "nt":
                            exe = shutil.which(
                                "chrome.exe",
                                path=str(
                                    P(os.environ.get("ProgramFiles", "C:/Program Files"))
                                    / "Google/Chrome/Application"
                                ),
                            )
                        if not exe:
                            raise RuntimeError("no Chrome")
                        g = parse(src).getroot()
                        if any(
                            tag(e) in ["script", "foreignObject"]
                            or any(
                                k.startswith("on")
                                or k.endswith("href")
                                and not v.startswith(("#", "data:"))
                                for k, v in e.attrib.items()
                            )
                            for e in g.iter()
                        ):
                            raise ValueError("active or external SVG")
                        html = P(t).resolve() / "print.html"
                        save(
                            html,
                            '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\';img-src data:"><style>@page{size:'
                            + g.get("width", "800px")
                            + " "
                            + g.get("height", "600px")
                            + ";margin:0}body{margin:0}svg{display:block}body>svg{width:100%;height:100%;position:absolute;inset:0}</style>"
                            + E.tostring(g, encoding="unicode"),
                        )
                        cmd(
                            exe,
                            "--headless=new",
                            "--disable-background-networking",
                            "--disable-extensions",
                            "--disable-gpu",
                            "--no-first-run",
                            "--no-pdf-header-footer",
                            "--user-data-dir=" + str(html.parent / "profile"),
                            "--print-to-pdf=" + str(f),
                            html.as_uri(),
                            timeout=30,
                        )
                    elif key == "fitz":
                        import fitz

                        with fitz.open(str(pdf if k == "png" and ok.get("pdf") else src)) as doc:
                            if k == "pdf":
                                f.write_bytes(doc.convert_to_pdf())
                            else:
                                doc[0].get_pixmap(dpi=dpi).save(str(f))
                    elif key in ("libreoffice", "soffice"):
                        cmd(key, "--headless", "--convert-to", "pdf", "--outdir", t, src, timeout=60)
                        f = P(t) / (src.stem + ".pdf")
                    elif key == "Pillow":
                        if not ok.get("png"):
                            raise ValueError("no PNG")
                        from PIL import Image

                        Image.open(files["png"]).convert("RGB").save(
                            f, dpi=(dpi, dpi), compression="tiff_lzw"
                        )
                    elif not ok.get("pdf"):
                        raise ValueError("no PDF")
                    elif key == "pdftoppm":
                        cmd(key, "-singlefile", "-png", "-r", dpi, pdf, f.with_suffix(""))
                    elif key == "pdftops":
                        cmd(key, "-eps", pdf, f)
                    else:
                        cmd(
                            key,
                            "-dBATCH",
                            "-dNOPAUSE",
                            "-dSAFER",
                            "-sDEVICE=eps2write",
                            "-sOutputFile=" + str(f),
                            pdf,
                        )
                    if f.stat().st_size <= 200:
                        raise RuntimeError("short output")
                    if k == "png":
                        try:
                            from PIL import Image

                            with Image.open(f) as image:
                                data = image.copy()
                            data.save(f, dpi=(dpi, dpi))
                        except ImportError:
                            pass
                    os.replace(f, path)
                    state.update(success=True, backend=key)
                    attempts.append(dict(backend=key, success=True))
                    break
                except Exception as ex:
                    attempts.append(dict(backend=key, error=str(ex)[-400:]))
        ok[k] = state["success"]
    return files, states, ok


def audit(a):
    files, backends, ok = convert(a)
    c = {}
    m = {}
    preset = config(a.preset)

    def test(k, good=False, fail=False, **v):
        c[k] = dict(status="FAIL" if fail else "PASS" if good else "WARN", **v)

    try:
        g = parse(a.svg).getroot()
        vb = []
        try:
            vb = list(map(float, re.split(r"[\s,]+", g.get("viewBox", "").strip())))
        except Exception as ex:
            m["viewBox_error"] = str(ex)
        valid = len(vb) == 4 and min(vb[2:]) > 0 and all(math.isfinite(v) for v in vb)
        if not valid and any(not math.isfinite(v) for v in vb):
            vb = []
        test("svg_xml_valid", valid)
        ts = [x for x in find(g, "text") if full(x).strip()]
        groups = [x for x in g if tag(x) == "g" and x.get("id")]
        m.update(viewBox=vb, texts=len(ts), groups=len(groups), images=len(find(g, "image")))
        test("editable_text_present", bool(ts), not ts)
        test("semantic_layers_present", len(groups) >= 2)
        test("no_raster_fake", not m["images"])
        test(
            "provenance_traceability",
            bool(find(g, "metadata")) or any(x.get("data-source-ref") for x in g.iter()),
        )

        def dims(r):
            return tuple(num(r.get(k)) for k in ("x", "y", "width", "height"))

        bad = []
        pairs = []
        boxes = []
        for r in find(g, "rect"):
            if r.get("id") == "canvas-bg" or any(
                t.get("transform") or (tag(t) == "svg" and t != g) for t in [r, *r.iterancestors()]
            ):
                continue
            x, y, w, h = dims(r)
            if (
                valid
                and None not in (x, y, w, h)
                and max(vb[0] - x, vb[1] - y, x + w - vb[0] - vb[2], y + h - vb[1] - vb[3]) > 3
            ):
                bad.append([r.get("id"), x, y, w, h])
        for z in groups:
            if z.get("id") == "layer-nodes":
                for u in z:
                    r = next((e for e in u if tag(e) == "rect"), None)
                    if r is None or None in dims(r):
                        continue
                    pairs.extend([[k, u.get("id")] for k, b in boxes if overlap(b, dims(r), -1)])
                    boxes.append((u.get("id"), dims(r)))
        test("bbox_within_viewbox", not bad, bool(bad), outside=bad)
        test("node_overlap_check", not pairs, bool(pairs), pairs=pairs)
        for k, key, lim, arr in [
            ("font_compliance", "font-size", "font", find(g, "text")),
            ("stroke_width_compliance", "stroke-width", "stroke", list(g.iter())),
        ]:
            vs = [val(e.get(key)) for e in arr]
            mn = min((v for v in vs if v != None and (v > 0 or lim == "font")), default=None)
            test(k, mn == None or mn >= preset[lim], minimum=mn, limit=preset[lim])
        test("legend_presence", any("legend" in e.get("id", "").lower() for e in g.iter()))
    except Exception as ex:
        test("svg_xml_valid", fail=True, error=str(ex))
    if not ok["png"]:
        test("png_visual_sanity", fail=True)
        test("grayscale_contrast_sanity")
    else:
        try:
            from PIL import Image
            import numpy as np

            im = Image.open(files["png"])
            w, h = im.size
            rgb = np.asarray(im.convert("RGB"))
            a1 = rgb.min(axis=2)
            ink = float((a1 < 248).mean())
            edge = sum(int((s < 220).sum()) for s in [a1[:2], a1[-2:], a1[:, :2], a1[:, -2:]])
            test(
                "png_visual_sanity",
                w >= 300 and h >= 150 and edge <= max(20, int(0.01 * (w + h))),
                ink < 0.002,
                width=w,
                height=h,
                dpi=im.info.get("dpi"),
                mode=im.mode,
                bytes=files["png"].stat().st_size,
                edge=edge,
                ink=ink,
            )
            y = rgb @ np.array([0.299, 0.587, 0.114])
            fg = y[y < 245]
            pct = np.percentile(fg, [5, 50, 95]).tolist() if len(fg) else [0] * 3
            span = round(pct[2] - pct[0], 1)
            dark = float((fg < 115).mean()) if len(fg) else 0
            test(
                "grayscale_contrast_sanity",
                len(fg) >= 100 and span >= 75 and dark >= 0.01,
                span=span,
                dark=dark,
                percentiles=pct,
                count=len(fg),
            )
        except Exception as ex:
            if "png_visual_sanity" not in c:
                test("png_visual_sanity", error=str(ex))
            test("grayscale_contrast_sanity", error=str(ex))
    k = "pdf_vector_sanity"
    if not ok["pdf"] or files["pdf"].stat().st_size == 0:
        test(k, fail=True)
    else:
        try:
            import fitz

            with fitz.open(str(files["pdf"])) as doc:
                if not len(doc):
                    test(k, fail=True)
                else:
                    p = doc[0]
                    n = len(p.get_text().strip())
                    w, h = [round(v * 25.4 / 72, 1) for v in [p.rect.width, p.rect.height]]
                    test(
                        k,
                        n > 0 and w <= preset["width"] + 8 and h <= preset["max_height"] + 8,
                        pages=len(doc),
                        characters=n,
                        width_mm=w,
                        height_mm=h,
                    )
        except Exception as ex:
            try:
                n = len(cmd("pdftotext", files["pdf"], "-").strip())
            except Exception:
                n = None
            test(k, error=str(ex), fallback_chars=n)
    status = [v["status"] for v in c.values()]
    overall = "FAIL" if "FAIL" in status else "PASS_WITH_WARNINGS" if "WARN" in status else "PASS"
    save(
        a.out_audit,
        dict(
            schema_version="1.0.0",
            overall_status=overall,
            journal_preset=a.preset,
            files=dict(svg=a.svg, **files),
            export_backends=backends,
            svg_metrics=m,
            checks=c,
        ),
    )
    print(json.dumps(dict(status=overall, backends={k: v.get("backend") for k, v in backends.items()})))
    return int(overall == "FAIL")
