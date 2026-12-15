from common import *


def run(a):
    out = P(a.outdir)
    work = P(a.work_dir or "/app/work")
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    if P(a.name).name != a.name or a.name in (".", "..", ""):
        raise ValueError("use a file stem")
    before = {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
    stem = out / a.name
    svgfile = out / (a.name + ".svg")
    steps = {}
    result = dict(
        mode=a.mode, spec=a.spec, inputs=vars(a).copy(), steps=steps, outdir=str(out), validate_ok=None
    )
    result["inputs"].pop("fn", None)

    def record(code):
        result["generated_files"] = sorted(
            p.relative_to(out).as_posix()
            for p in out.rglob("*")
            if p.is_file() and before.get(p) != p.stat().st_mtime_ns
        )
        result["returncode"] = code
        save(work / "pipeline_report.json", result)
        print(
            json.dumps(
                dict(
                    report=str(work / "pipeline_report.json"),
                    code=code,
                    files=result["generated_files"],
                )
            )
        )
        return code

    def step(name, command, **opts):
        args = [sys.executable, "-B", str(P(__file__).with_name("studio.py")), command]
        for k, v in opts.items():
            for value in v if isinstance(v, list) else [v]:
                if value is None or value is False:
                    continue
                args.append("--" + k.replace("_", "-"))
                if value is not True:
                    args.append(str(value))
        p = subprocess.run(args, capture_output=True, env={**os.environ, "PYTHONUTF8": "1"})

        def decoded(b):
            return b.decode("utf-8", "replace").strip()

        t = decoded(p.stdout)
        try:
            t = json.loads(t)
        except Exception:
            pass
        steps[name] = dict(
            command=args, stdout=t, stderr=decoded(p.stderr)[-1500:], returncode=p.returncode
        )
        return p.returncode

    mode = a.mode
    preset = a.preset or ("nature_double" if mode == "compose" else "elsevier_ga")
    if mode == "ga":
        v = step(
            "validate",
            "validate",
            spec=a.spec,
            out=work / "validation.json",
            source_data=a.source_data,
            category_col=a.category_col,
            value_col=a.value_col,
            strict=a.strict,
        )
        result["validate_ok"] = v == 0
        if (
            v
            and isinstance(steps["validate"]["stdout"], dict)
            and steps["validate"]["stdout"].get("status") in ["FAIL", "PASS_WITH_WARNINGS"]
        ):
            result["stop"] = "strict warning" if v == 2 else "invalid spec"
            return record(2)
        try:
            needs_encoding = bool(js(a.spec).get("data_encoding"))
        except Exception:
            needs_encoding = False
        if needs_encoding:
            status = step("encoding", "encoding-check", spec=a.spec, out=work / "encoding.json")
            if status:
                result["validate_ok"] = False
                if (
                    status == 2
                    and isinstance(steps["encoding"]["stdout"], dict)
                    and steps["encoding"]["stdout"].get("status") == "FAIL"
                ):
                    result["stop"] = "invalid encoding"
                    return record(2)
        code = step(
            "render",
            "draw",
            spec=a.spec,
            out_svg=svgfile,
            out_layout=work / "layout_report.json",
            out_provenance=out / "provenance_map.json",
            font_family=a.font_family,
            preset=a.preset,
            width_mm=a.width_mm,
        )
        if not code:
            preset = js(work / "layout_report.json")["preset"]
    elif mode == "edit":
        code = step(
            "edit",
            "edit",
            input_svg=a.input_svg,
            ops=a.ops,
            out_svg=svgfile,
            out_changelog=out / "change_log.json",
        )
    elif mode == "chart":
        code = step(
            "chart",
            "chart",
            data=a.data,
            chart_spec=a.chart_spec,
            out_prefix=stem,
            out_mapping=out / "data_mapping.json",
            dpi=a.dpi,
            width_mm=a.width_mm,
        )
    elif mode == "compose":
        code = step(
            "compose",
            "compose",
            panel=a.panel,
            cols=a.cols,
            preset=preset,
            width_mm=a.width_mm,
            title=a.title,
            out_svg=svgfile,
            out_manifest=out / "multipanel_manifest.json",
        )
    else:
        raise ValueError("mode must be ga/edit/chart/compose")
    if (
        (code and mode != "edit")
        or not svgfile.is_file()
        or before.get(svgfile) == svgfile.stat().st_mtime_ns
    ):
        return record(1)
    status = step(
        "export",
        "audit",
        svg=svgfile,
        out_audit=out / "export_audit.json",
        out_tiff=a.out_tiff,
        out_eps=a.out_eps,
        dpi=a.dpi,
        preset=preset,
        skip_export=mode == "chart",
    )
    result["export_ok"] = status == 0
    return record(1 if code else 0)
