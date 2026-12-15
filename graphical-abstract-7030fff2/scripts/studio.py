from pipeline import run
from combine import compose
from charts import chart
from editing import edit
from contract import result
from exporting import audit
from common import *
from encoding import encoding_check
import argparse
from render import draw
from validate import validate
from inspect_inputs import probe, extract


def main():
    p = argparse.ArgumentParser(description="Local graphical abstracts")
    subs = p.add_subparsers(required=True)

    def sub(name, required="", optional="", defaults=None, flags="", repeat=""):
        s = subs.add_parser(name.replace("_", "-"), aliases=[name] if "_" in name else [])
        s.set_defaults(fn=globals()[name])
        for x in uniq(
            (required + " " + optional + " " + flags + " " + repeat).split() + list(defaults or {})
        ):
            kw = {"required": x in required.split(), "default": (defaults or {}).get(x)}
            if x in flags.split():
                kw.update(action="store_true", default=False)
            if x in repeat.split():
                kw.update(action="append", default=[])
            if x in ("width-mm", "dpi", "cols"):
                kw.update(type=float if x == "width-mm" else int)
            if x == "mode":
                kw["choices"] = ["ga", "edit", "chart", "compose"]
            kw["help"] = x.replace("-", " ") + (
                " (default: %(default)s)" if kw.get("default") not in (None, False, []) else ""
            )
            s.add_argument("--" + x, **kw)

    sub(
        "probe",
        "",
        "resources-file out",
        {"input-dir": "/input", "work-dir": "/app/work", "output-dir": "/app/output"},
    )
    sub("extract", "file", "out render-pages-dir", flags="no-ocr")
    sub("validate", "spec", "out source-data category-col value-col", flags="strict")
    sub("draw", "spec out-svg", "out-provenance out-layout font-family width-mm preset")
    sub(
        "audit",
        "svg out-audit",
        "out-pdf out-png out-tiff out-eps",
        {"dpi": 300, "preset": "elsevier_ga"},
        "skip-export",
    )
    sub(
        "result",
        "",
        "case-id summary provenance-json changelog-json data-mapping-json audit-json extra-fields-json",
        {"case-json": "/input/case.json", "status": "completed", "out": "/app/output/result.json"},
        repeat="editable-source export-file uncertainty",
    )
    sub("edit", "input-svg ops out-svg out-changelog")
    sub("chart", "data chart-spec out-prefix", "out-mapping width-mm", {"dpi": 300})
    sub(
        "compose",
        "panel out-svg out-manifest",
        "width-mm title",
        {"cols": 2, "preset": "nature_double"},
        repeat="panel",
    )
    sub("encoding_check", "spec", "out")
    sub(
        "run",
        "outdir",
        "spec work-dir width-mm font-family preset out-tiff out-eps source-data category-col value-col input-svg ops data chart-spec title",
        {"mode": "ga", "name": "figure", "dpi": 300, "cols": 2},
        "strict",
        "panel",
    )
    # routes
    a = p.parse_args()
    try:
        return a.fn(a)
    except Exception as e:
        print(type(e).__name__ + ": " + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
