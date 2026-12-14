"""Exercise the public command with a generated template, an empty directory and damaged input."""
import json
import subprocess
import sys
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path

sys.dont_write_bytecode = True
H = Path(__file__).resolve().parent
HERE = H.parent
PAPER = """# Self-check paper

## Abstract

In this synthetic study, 24 surfaces were observed for 24 months. The sample yielded 380 observations and a temperature difference of 6.8 C.

## Methods

Calibrated sensors sampled 12 treated surfaces and 12 control surfaces at 60 s intervals. Figure 1 shows both groups with uncertainty of plus or minus 8 units.

## Results

Cooling reduced surface temperature by 6.8 C relative to controls. At an ambient temperature of 34 C, peak power was 92 W/m2.

## Limitations

All observations came from a single climate zone. Transfer to a different region requires independent validation.
"""
FILES = ["presentation.pptx", "result.json", "template_spec.json", "format_compliance.json",
         "page_diff.md", "version_history.md", "run.log", "export_check.json"]
CONTRACT = "case_id status editable_source export_artifact content_map compliance_checks template_spec format_compliance page_diff version_history run_log export_check rollback".split()


def call(args):
    return subprocess.run([sys.executable, "-B", str(H / "main.py"), *map(str,args)],
                          capture_output=True, encoding="utf-8", errors="replace")


def build_case(root):
    import importlib.util
    module = importlib.util.spec_from_file_location("local_template", H / "spec.py")
    builder = importlib.util.module_from_spec(module)
    module.loader.exec_module(builder)
    root.mkdir(parents=True, exist_ok=True)
    builder.write_parts(builder.synthetic_parts(), root / "template.pptx")
    (root / "case.json").write_text(json.dumps(dict(case_id="selfcheck-000", organizer_workorder=dict(
        total_slide_count=8, footer_text="Self-check", page_number_required=True, min_font_pt=12),
        output_contract=dict.fromkeys(CONTRACT))), encoding="utf-8")
    (root / "paper.md").write_text(PAPER, encoding="utf-8")


def main():
    failed = []
    def test(label, value, detail=""):
        if not value:
            failed.append(label)
        print(("PASS  " if value else "FAIL  ") + label + ("  "+str(detail)[:160] if detail else ""))
    usage = call(["--help"])
    test("--help exit 0", usage.returncode == 0, f"rc={usage.returncode}")
    test("--help mentions original options", all(k in usage.stdout for k in ["--input","--output","--template","--slides"]))
    with ExitStack() as opened, tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        inp, out = tmp/"input", tmp/"output"
        build_case(inp)
        def run(label, folder, dest, *options):
            result = call(["--input", folder, "--output", dest, *options])
            test(label+" exit 0", result.returncode == 0, result.stderr[-160:])
        def read(name):
            return json.loads((out/name).read_text(encoding="utf-8"))
        run("run", inp, out, "--template", inp/"template.pptx", "--slides", "8")
        for name in FILES:
            test("artifact "+name, (out/name).is_file(), (out/name).stat().st_size if (out/name).is_file() else "missing")
        result = read("result.json")
        test("result.json parses", isinstance(result, dict))
        test("contract fields echoed", set(CONTRACT) <= result.keys())
        test("status ok", result.get("status") == "ok", result.get("status"))
        archive = opened.enter_context(zipfile.ZipFile(out/"presentation.pptx"))
        parts = archive.namelist()
        test("pptx is a valid zip", archive.testzip() is None, f"{len(parts)} parts")
        test("theme part kept", "ppt/theme/theme1.xml" in parts)
        test("master part kept", any(p.startswith("ppt/slideMasters/") for p in parts))
        test("slides present", sum(p.startswith("ppt/slides/slide") for p in parts) >= 8)
        spec = read("template_spec.json")
        test("template_spec has layout_map", len(spec.get("layout_map", [])) >= 8)
        test("template_spec protected_parts", len(spec.get("protected_parts", {})) >= 3)
        fmt = read("format_compliance.json")
        items = fmt["items"]
        test("format_compliance items 16", fmt["total"] == len(items) == 16)
        test("every item carries evidence", all(i["evidence"] and i["actual"] for i in items))
        test("evidence snippets verified", all(e.get("verified_in_part") is not False for i in items for e in i["evidence"]))
        diff = (out/"page_diff.md").read_text(encoding="utf-8")
        test("page_diff has per-page rows", "| 1 |" in diff and "未解决偏差" in diff)
        test("version_history has rollback", "回退路径" in (out/"version_history.md").read_text(encoding="utf-8"))
        test("run.log has stage lines", (out/"run.log").read_text(encoding="utf-8").count("INFO") >= 5)
        pdf = out/"presentation.pdf"
        test("pdf header %PDF-", pdf.exists() and pdf.read_bytes().startswith(b"%PDF-"))
        if pdf.exists():
            exported = read("export_check.json")
            test("export_check pages match", exported["rules"]["pdf_pages_eq_slides"], exported["consistency"])
        for damaged in [False, True]:
            case = tmp/("broken" if damaged else "empty")
            dest = tmp/(case.name+"_output")
            case.mkdir()
            if damaged:
                (case/"case.json").write_text("{", encoding="utf-8")
                (case/"template.pptx").write_bytes(b"invalid package")
                (case/"paper.md").write_text(PAPER, encoding="utf-8")
            label = case.name+" input"
            run(label, case, dest)
            test(label+" writes result.json", (dest/"result.json").is_file())
            test(label+" still emits a minimal pptx", (dest/"presentation.pptx").is_file())
            if (dest/"result.json").exists():
                record = json.loads((dest/"result.json").read_text(encoding="utf-8"))
                if damaged:
                    test("broken input status partial", record.get("status") in {"partial","input_error"}, record.get("status"))
                else:
                    test(label+" result parses", isinstance(record,dict))
    print("\nSELF-CHECK " + ("FAILED" if failed else "PASSED"))
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
