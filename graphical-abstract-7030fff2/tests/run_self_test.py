"""Verify that the bundled example runs as a standalone workflow."""
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import hashlib
import json
import subprocess
import sys
import fitz

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/"examples"/"minimal_ga_example"
SCRIPTS=ROOT/"scripts"


def invoke(filename,*args,expect=0):
    proc=subprocess.run([sys.executable,"-X","utf8","-B",str(SCRIPTS/filename),*map(str,args)],capture_output=True,
                        text=True,encoding="utf-8",timeout=100)
    assert proc.returncode==expect, (filename,proc.returncode,proc.stdout,proc.stderr)
    return json.loads(proc.stdout)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_package():
    files=[p for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    sizes=[len(p.read_bytes()) for p in files]
    assert len(files)<=50 and max(sizes)<500*1024 and sum(sizes)<2*1024*1024
    assert not any(p.is_symlink() for p in ROOT.rglob("*"))
    for p in files:
        p.read_text(encoding="utf-8")


def main():
    test_package()
    with TemporaryDirectory(prefix="ga-example-") as temp:
        out=Path(temp)
        original=out/"ga.svg"
        chart=out/"chart"
        edited=out/"ga_edited.svg"
        combined=out/"combined.svg"
        validation=["--source-data",DEMO/"sample_results_data.csv","--category-col","configuration","--value-col","loss_w"]
        invoke("env_and_input_probe.py","--input-dir",DEMO,"--out",out/"probe.json")
        assert read(out/"probe.json")["input"]["case_id"]=="DEMO-THERMAL-01"
        invoke("source_extractor.py","--file",DEMO/"sample_paper_summary.md","--out",out/"source.json")
        assert read(out/"source.json")["quantitative_mentions"]
        valid=invoke("validate_ga.py","--spec",DEMO/"sample_ga_spec.json",*validation)
        assert valid["status"]=="PASS"
        invoke("render_ga.py","--spec",DEMO/"sample_ga_spec.json","--out-svg",original,
               "--out-layout",out/"layout.json","--out-provenance",out/"provenance_map.json")
        layout=read(out/"layout.json")
        assert layout["panel_count"]==4 and layout["node_count"]==4 and layout["overlap_free"]
        generated=invoke("export_and_audit.py","--svg",original,"--out-audit",out/"export_audit.json",
                         "--out-tiff",out/"ga.tiff")
        assert len(generated["checks"])==13 and generated["checks"]["grayscale_contrast_sanity"]["status"]=="PASS"
        assert (out/"ga.tiff").read_bytes()[:2] in (b"II",b"MM")
        action=invoke("edit_ga_svg.py","--input-svg",original,"--ops",DEMO/"sample_edit_ops.json",
                      "--out-svg",edited,"--out-changelog",out/"change_log.json")
        assert action["applied"]==3 and "Measured heat loss" in edited.read_text(encoding="utf-8")
        mapped=invoke("render_data_chart.py","--data",DEMO/"sample_results_data.csv","--chart-spec",
                      DEMO/"sample_chart_spec.json","--out-prefix",chart,"--out-mapping",out/"data_mapping.json")
        assert mapped["series"][0]["y_means"]==[48,35,24]
        assert mapped["series"][0]["y_errors"]==[3,2,2]
        invoke("compose_multipanel.py","--panel",f"a:{edited}","--panel",f"b:{chart.with_suffix('.svg')}",
               "--out-svg",combined,"--out-manifest",out/"multipanel_manifest.json")
        ids=[n.get("id") for n in ET.parse(combined).getroot().iter() if n.get("id")]
        assert len(ids)==len(set(ids)) and "p1_node-layered" in ids
        audited=invoke("export_and_audit.py","--svg",combined,"--preset","nature_double","--out-audit",out/"audit.json")
        assert audited["checks"]["pdf_vector_sanity"]["selectable_text_chars"]>0
        with fitz.open(combined.with_suffix(".pdf")) as doc:
            page=doc[0]
            middle=page.rect.width/2
            title_right=page.search_for("Bench heat loss")
            node_left=page.search_for("Bare enclosure")
            assert any(rect.x0>middle for rect in title_right),title_right
            assert any(rect.x1<middle for rect in node_left),node_left
        invoke("build_result_json.py","--case-json",DEMO/"case.json","--editable-source",combined,
               "--export-file",combined.with_suffix(".pdf"),"--export-file",combined.with_suffix(".png"),
               "--provenance-json",out/"provenance_map.json","--audit-json",out/"audit.json",
               "--data-mapping-json",out/"data_mapping.json","--changelog-json",out/"change_log.json",
               "--out",out/"result.json")
        result=read(out/"result.json")
        assert result["status"]=="completed" and not result["output_contract_check"]["missing_keys"]
        assert result["editable_source"]["files"][0]["sha256"]==hashlib.sha256(combined.read_bytes()).hexdigest()
        invalid=read(DEMO/"sample_ga_spec.json")
        invalid["embedded_bars"][0]["items"][0]["value"]=128
        invalid["edges"][0]["target"]="missing"
        bad=out/"bad.json"
        bad.write_text(json.dumps(invalid),encoding="utf-8")
        failure=invoke("validate_ga.py","--spec",bad,*validation,expect=1)
        assert any("Dangling edge" in s for s in failure["errors"])
        assert any("Numeric value mismatch" in s for s in failure["errors"])
    print("PASS: standalone fixture, nine command entries, final deliverables and invalid-input branches")


if __name__=="__main__":
    main()
