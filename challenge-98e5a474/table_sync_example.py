"""Offline synthetic example: a pump reading crosses a declared threshold."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from _common import elements_by_id, parse_svg, read_json, run_script, write_json

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="440" height="172" viewBox="0 0 440 172">
<g id="pump-a"><rect id="a-fill" x="25" y="24" width="148" height="40" fill="#9ecae1"/>
<text x="28" y="18">Pump A</text><text id="a-label" x="31" y="49">6 mL/min [LOW]</text></g>
<g id="pump-b"><rect id="b-fill" x="267" y="24" width="148" height="40" fill="#9ecae1"/>
<text x="270" y="18">Pump B</text><text id="b-label" x="273" y="49">8 mL/min [LOW]</text></g>
<g id="keep"><path d="M177 44 H260" stroke="#333" fill="none"/><text x="182" y="72" font-size="10">Sample link</text></g>
<rect id="low-fill" x="25" y="95" width="14" height="14" fill="#9ecae1"/>
<text id="low-label" x="46" y="107">[LOW] x &lt; 10 mL/min (n=2)</text>
<rect id="high-fill" x="25" y="123" width="14" height="14" fill="#fdbb84"/>
<text id="high-label" x="46" y="135">[HIGH] x ≥ 10 mL/min (n=0)</text></svg>"""

SPEC = {
    "columns": ["pump", "flow", "unit"], "where": {"condition": "trial"}, "unit": "mL/min",
    "basis": "Synthetic demonstration: the authorized boundary is 10 mL/min",
    "targets": {"A": [["a-fill", "a-label"]], "B": [["b-fill", "b-label"]]},
    "bands": [
        {"below": 10, "code": "LOW", "color": "#9ecae1", "legend": ["low-fill", "low-label"]},
        {"code": "HIGH", "color": "#fdbb84", "legend": ["high-fill", "high-label"]},
    ],
    "protected": ["keep"],
}


def example(root):
    source, table, spec = root / "original.svg", root / "rates.csv", root / "mapping.json"
    source.write_text(SVG, encoding="utf-8")
    write_json(spec, SPEC)
    helper = Path(__file__).with_name("table_sync_plan.py")
    for flow, code in ((6, "LOW"), (11, "HIGH")):
        workspace = root / str(flow)
        workspace.mkdir()
        table.write_text(f"pump,flow,unit,condition\nA,{flow},mL/min,trial\nB,8,mL/min,trial\n", encoding="utf-8")
        plan = workspace / "edits.json"
        with plan.open("wb") as stream:
            subprocess.run([sys.executable, "-B", str(helper), str(source), str(table), str(spec)],
                           stdout=stream, check=True)
        revised = workspace / "figure.svg"
        run_script("source_edit.py", source, plan, revised)
        claims = workspace / "claims.json"
        write_json(claims, [{"id": "flow-a", "source": {"file": "rates.csv", "record": 1, "column": "flow",
                                                       "quote": str(flow)},
                             "target": {"id": "a-label", "text": f"{flow} mL/min [{code}]"}}])
        run_script("evidence.py", root, claims, revised, workspace / "evidence-check.json")
        run_script("svg_proof.py", revised, workspace, "--before", source, "--protect", "keep")
        nodes = elements_by_id(parse_svg(revised).getroot())
        counts = read_json(plan)["counts_by_entity"]
        assert nodes["a-label"].text == f"{flow} mL/min [{code}]"
        assert nodes["a-fill"].get("fill") == ("#9ecae1" if flow == 6 else "#fdbb84")
        assert counts == ({"LOW": 2, "HIGH": 0} if flow == 6 else {"LOW": 1, "HIGH": 1})
        assert nodes["high-label"].text.endswith(f"(n={counts['HIGH']})")
        assert read_json(workspace / "export-check.json")["protected_changes"] == []
    print(json.dumps({"example": "synthetic", "pump_a": "6 -> 11 mL/min", "legend_high_count": "0 -> 1"}))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="scientific-table-demo-") as folder:
        example(Path(folder))
