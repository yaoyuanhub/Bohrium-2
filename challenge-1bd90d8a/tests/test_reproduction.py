"""Local tests over independently authored synthetic charts."""
from concurrent.futures import ThreadPoolExecutor
import copy
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"examples")]
import build_example
import chart_tool as chart
import validate_artifacts


def inspect_plot(svg):
    root,ids,duplicate=chart.parse_svg(svg)
    if duplicate:
        raise AssertionError(duplicate)
    return root,ids


def heatmap_fixture(source):
    loc=[{"source_id":"matrix","locator":"matrix.csv, labeled synthetic matrix"}]
    vals=[("X1","Y1",1.5),("X2","Y1",3),("X1","Y2",6),("X2","Y2",9)]
    columns=[{"name":name,"label":name,"source_column":col,"unit":unit}
             for name,col,unit in (("column","A","unitless"),("row","B","unitless"),("value","C","nM"))]
    ids=[f"R{i}" for i in range(1,5)]
    rows=[]
    for i,record in enumerate(vals,1):
        cells={col["name"]:{"raw":str(value),"value":value,"unit":col["unit"],"status":"present"}
               for col,value in zip(columns,record)}
        rows.append({"row_id":ids[i-1],"source_row":str(i),"cells":cells})
    source.write_text("column,row,value\n"+"\n".join(",".join(map(str,row)) for row in vals)+"\n",encoding="utf-8")
    table={"table_id":"T","source_id":"matrix","locator":"matrix.csv","columns":columns,"rows":rows}
    data={"case_id":"SYNTH-MATRIX","sources":[{"source_id":"matrix","kind":"table","path":str(source),
          "sha256":chart.sha256_file(source)}],"tables":[table]}
    scales=[]
    for key,axis,kind,d,r,unit,label in (
        ("SX","x","categorical",["X1","X2"],[83,523],"unitless","Column"),
        ("SY","y","categorical",["Y1","Y2"],[321,73],"unitless","Row"),
        ("SC","color","linear",[0,10],[0,1],"nM","Intensity (nM)"),
    ):
        scale={"scale_id":key,"axis":axis,"type":kind,"domain":d,"range":r,"unit":unit,
               "label":label,"label_svg_id":"axis_"+axis,"source_locators":loc}
        if kind=="band":
            scale["tick_svg_ids"]={t:f"tick_{axis}_{t}" for t in d}
        scales.append(scale)
    style={"color":"#145374","symbol":"square","line_dash":"solid"}
    marks=[{"mark_id":"M_"+r,"svg_id":"mark-"+r,"row_id":r,"mark_type":"heatmap_cell",
            "series_id":"heat","source_locators":loc} for r in ids]
    links=[]
    for row in rows:
        rid=row["row_id"]
        for field,channel,scale in (("column","x","SX"),("row","y","SY"),("value","color","SC")):
            cell=row["cells"][field]
            links.append({"mapping_id":rid+"_"+channel,"table_id":"T","row_id":rid,"field":field,
                          "raw":cell["raw"],"value":cell["value"],"unit":cell["unit"],"series_id":"heat",
                          "mark_id":"M_"+rid,"channel":channel,"scale_id":scale,"source_locators":loc})
    mapping={**copy.deepcopy(data),"schema_version":"1.0","scales":scales,"series":[{
        "series_id":"heat","label":"Synthetic grid","table_id":"T","row_ids":ids,"x_field":"column",
        "y_field":"row","style":style,"source_locators":loc}],"marks":marks,"mappings":links,
        "legend_entries":[{"legend_id":"L","series_id":"heat","label":"Synthetic grid",
                           "svg_id":"legend-heat","style":dict(style),"source_locators":loc}],"uncertainties":[]}
    chart.regenerate_geometry(mapping)
    return data,mapping,{"width":688,"height":392,"background":"#FFFFFF"}


class Reproduction(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix="independent-source-chart-")
        self.addCleanup(folder.cleanup)
        self.tmp=Path(folder.name)
        self.source=self.tmp/"conditions.csv"
        self.source.write_bytes((ROOT/"examples"/"conditions.csv").read_bytes())
        self.data,self.mapping,self.style=build_example.example_inputs(self.source)
        self.inputs=self.frozen("first",self.data,self.mapping,self.style)

    def frozen(self, name, data, mapping, style):
        paths=tuple(self.tmp/name/(label+".json") for label in ("data","mapping","style"))
        for p,v in zip(paths,(data,mapping,style)):
            chart.atomic_json(p,v)
        return paths

    def output(self):
        target=self.tmp/"build"
        chart.build(*self.inputs,target,strict=True)
        return target

    def run_python(self,*args):
        command=[sys.executable,"-B",*map(str,args)]
        launched=subprocess.run(command,capture_output=True,text=True,check=False)
        self.assertEqual(launched.returncode,0,launched.stdout+launched.stderr)
        return launched

    def test_grouped_bars_hatch_alignment_and_reproduction(self):
        # The start of every case writes the typed contract before any renderer starts.
        target=build_example.create_example(self.tmp/"demo",self.source)
        report=chart.load_json(target/"mark_recovery.json")
        self.assertEqual(report["expected_numeric_values"],12)
        self.assertEqual(report["recovered_numeric_values"],12)
        self.assertEqual(chart.load_json(target/"source_audit.json")["tables"][0]["counts"]["cells"],24)
        _,ids=inspect_plot((target/"figure.svg").read_bytes())
        treatment=ids["mark-M_R4-bar"]
        self.assertEqual("url(#hatch-SER_Treatment)",treatment.get("fill"))
        self.assertEqual(treatment.get("fill"),ids["legend-Treatment-bar"].get("fill"))
        x,w=chart.attribute_numbers(treatment,"x","width")
        stem=ids["mark-M_R4-error"][0]
        self.assertAlmostEqual(x+w/2,float(stem.get("x1")),places=8)
        # Copy only the emitted program to prove the rerunner needs no package.
        single=self.tmp/"uninstalled.py"
        single.write_bytes((target/"plot_chart.py").read_bytes())
        rerender=self.tmp/"rerender.svg"
        self.run_python(single,"--data",target/"chart_data.json","--mapping",target/"mapping.json",
                        "--style",target/"style.json","--output",rerender)
        self.assertEqual(chart.sha256_file(rerender),chart.sha256_file(target/"figure.svg"))
        self.assertEqual(chart.reverse_lookup(self.mapping,"cell","T_EXAMPLE|R1|response_nm")
                         ["reverse_links"][0]["source_column"],"C")

    def test_heatmap_recovers_values_and_flags_an_undelivered_scale_label(self):
        data,mapping,style=heatmap_fixture(self.tmp/"matrix.csv")
        svg=chart.render_svg(data,mapping,style)
        root,ids=inspect_plot(svg)
        self.assertNotIn("axis_color", ids)
        audit=chart.design_audit(data,mapping,style,svg,strict=True)
        self.assertIn("axis_label", {issue["code"] for issue in audit["issues"]})
        result=chart.recover_svg(data,mapping,style,svg)
        self.assertEqual(4,result["recovered_numeric_values"])
        ids["mark-R1-cell"].set("fill",ids["mark-R4-cell"].get("fill"))
        damaged=chart.recover_svg(data,mapping,style,ET.tostring(root))
        self.assertEqual(damaged["status"],"fail")

    def test_all_remaining_point_path_and_text_encodings(self):
        for kind in ("point","line","area","errorbar","text"):
            with self.subTest(kind=kind):
                mapping=copy.deepcopy(self.mapping)
                for mark in mapping["marks"]:
                    mark["mark_type"]=kind
                svg=chart.render_svg(self.data,mapping,self.style)
                _,ids=inspect_plot(svg)
                self.assertIn("mark-M_R1-"+("text" if kind=="text" else "symbol"),ids)
                if kind in ("line","area"):
                    self.assertIn("mark-M_R1-segment",ids)
                if kind=="area":
                    self.assertIn("mark-M_R1-area",ids)
                self.assertEqual(chart.recover_svg(self.data,mapping,self.style,svg)["status"],"pass")

    def test_positive_and_negative_bars_share_the_declared_zero(self):
        data,mapping=copy.deepcopy(self.data),copy.deepcopy(self.mapping)
        for item in (data,mapping):
            item["tables"][0]["rows"][0]["cells"]["response_nm"].update(raw="-2.75",value=-2.75)
        mapping["scales"][1]["domain"]=[-5,14]
        next(m for m in mapping["mappings"] if m["mapping_id"]=="MAP_R1_y").update(raw="-2.75",value=-2.75)
        chart.regenerate_geometry(mapping)
        svg=chart.render_svg(data,mapping,self.style)
        _,ids=inspect_plot(svg)
        scale=mapping["scales"][1]
        zero=chart.geometry(scale,0)
        negative=ids["mark-M_R1-bar"]
        positive=ids["mark-M_R2-bar"]
        self.assertAlmostEqual(float(negative.get("y")),zero,places=8)
        self.assertAlmostEqual(float(positive.get("y"))+float(positive.get("height")),zero,places=8)
        self.assertEqual(chart.recover_svg(data,mapping,self.style,svg)["status"],"pass")

    def test_logarithmic_asymmetric_errors_use_individual_magnitudes(self):
        data=copy.deepcopy(self.data)
        table=data["tables"][0]
        table["columns"].append({"name":"above_nm","label":"Upper SEM", "unit":"nM","source_column":"E"})
        for row in table["rows"]:
            row["cells"]["above_nm"]={"raw":"0.58","value":0.58,"unit":"nM","status":"present"}
        mapping=copy.deepcopy(self.mapping)
        mapping["tables"]=copy.deepcopy(data["tables"])
        mapping["scales"][1].update(type="log",domain=[2,16])
        for m in mapping["marks"]:
            m["mark_type"]="point"
        for series in mapping["series"]:
            series["error"]={"kind":"reported uncertainty","representation":"magnitudes",
                             "low_field":"sem_nm","high_field":"above_nm"}
        for old in list(mapping["mappings"]):
            if old["channel"]=="error":
                old["channel"]="error_low"
                mapping["mappings"].append({**old,"mapping_id":old["mapping_id"]+"_upper","channel":"error_high",
                                            "field":"above_nm","raw":"0.58","value":.58})
        chart.regenerate_geometry(mapping)
        svg=chart.render_svg(data,mapping,self.style)
        report=chart.recover_svg(data,mapping,self.style,svg)
        self.assertEqual(report["status"],"pass",report["issues"])
        values={row["mapping_id"]:row for row in report["values"]}
        self.assertAlmostEqual(values["MAP_R1_error_upper"]["recovered_value"],.58)
        self.assertAlmostEqual(values["MAP_R1_error"]["recovered_value"],.32)

    def test_approved_change_and_tampered_unrelated_mark(self):
        before=(self.output()/"figure.svg").read_bytes()
        self.source.write_text(self.source.read_text().replace("4.10","4.38"),encoding="utf-8")
        d,m=(self.tmp/"next-data.json",self.tmp/"next-map.json")
        record=chart.update_cell(*self.inputs[:2],"T_EXAMPLE","R1","response_nm","4.38",4.38,"nM",
                                 self.source,chart.sha256_file(self.source),d,m)
        self.assertEqual(record["affected_mapping_ids"],["MAP_R1_y"])
        updated=chart.load_json(m)
        self.assertEqual(chart.audit_source_mapping(updated)["status"],"pass")
        svg=chart.render_svg(chart.load_json(d),updated,self.style)
        allowed=["T_EXAMPLE|R1|response_nm"]
        report=chart.check_revision(self.mapping,updated,before,svg,allowed)
        self.assertEqual(report["status"],"pass",report["issues"])
        self.assertEqual(report["unchanged_numeric_marks_checked"],5)
        root,ids=inspect_plot(svg)
        ids["mark-M_R2-bar"].set("height","123")
        damaged=chart.check_revision(self.mapping,updated,before,ET.tostring(root),allowed,["mark-M_R2-bar"])
        self.assertTrue(any("geometry" in issue and "M_R2" in issue for issue in damaged["issues"]))

    def test_artifact_svg_edit_log_and_unapproved_canvas_change(self):
        svg=self.output()/"figure.svg"
        before,after=self.tmp/"before.svg",self.tmp/"after.svg"
        before.write_bytes(svg.read_bytes())
        root,ids=inspect_plot(before.read_bytes())
        ids["chart-title"].set("font-weight","normal")
        after.write_bytes(ET.tostring(root))
        report={"source_sha256":chart.sha256_file(before),"output_sha256":chart.sha256_file(after),
                "canvas_changed":False,"changes":[{"element_id":element_id,"operation":"update",
                "before":{"font-weight":"bold"},"after":{"font-weight":"normal"},
                "source_locators":[{"source_id":"S_DEMO","locator":"synthetic style edit instruction"}],
                "confirmation":"not_required"} for element_id in ("chart-title","layer-labels")]}
        log=self.tmp/"changes.json"
        chart.atomic_json(log,report)
        self.run_python(ROOT/"scripts"/"validate_artifacts.py",after,"--mapping",self.inputs[1],
                        "--original-svg",before,"--change-log",log)
        root.set("width","800")
        after.write_bytes(ET.tostring(root))
        report["output_sha256"]=chart.sha256_file(after)
        chart.atomic_json(log,report)
        errors=validate_artifacts.review_edit(before,log,after,root,ids)
        self.assertTrue(any("canvas width" in issue for issue in errors))

    def test_real_png_pdf_and_hatches_after_capture(self):
        renderer=chart.discover_renderer()
        if not renderer.get("name"):
            self.skipTest("No SVG renderer is installed")
        folder=build_example.create_example(self.tmp/"real",self.source,renderer["name"])
        report=chart.load_json(folder/"export_checks.json")
        self.assertEqual(set(report["artifacts"]),{"png","pdf"})
        self.assertIn(chart.png_audit(folder/"figure.png",760,445)["color_type"],("RGB","RGBA"))
        self.assertIsNotNone(chart.pdf_audit(folder/"figure.pdf")["media_box"])
        self.run_python(ROOT/"scripts"/"validate_artifacts.py",folder/"figure.svg","--mapping",folder/"mapping.json",
                        "--png",folder/"figure.png","--pdf",folder/"figure.pdf","--export-checks",folder/"export_checks.json")
        if importlib.util.find_spec("PIL"):
            from PIL import Image
            image=Image.open(folder/"figure.png").convert("RGB")
            pixels=set(image.crop((228,285,270,355)).getdata())
            self.assertIn((167,58,25),pixels)
            self.assertTrue(any(45<red<167 and 35<=green<=58 and 18<=blue<=57
                                for red,green,blue in pixels),"expected dark diagonal hatch pixels")

    def test_failed_renderer_keeps_complete_prior_outputs(self):
        initial=self.output()
        watched={p.name:chart.sha256_file(p) for p in initial.iterdir()}
        backend={"name":"synthetic-failure","version":"test fault"}
        with patch.object(chart,"discover_renderer",return_value=backend), \
                patch.object(chart,"run_renderer",side_effect=chart.ToolError("injected encoder failure")):
            with self.assertRaises(chart.ToolError):
                chart.build(*self.inputs,initial,export_formats="png,pdf")
        self.assertEqual({name:chart.sha256_file(initial/name) for name in watched},watched)
        self.assertEqual(chart.load_json(initial/"export_failure.json")["status"],"failed")

    def test_two_build_writers_keep_report_bound_to_final_svg(self):
        folder=self.tmp/"same-destination"
        alternate=self.frozen("second",self.data,self.mapping,{**self.style,"title":"Second synthetic chart"})
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks=[pool.submit(chart.build,*paths,folder,strict=True) for paths in (self.inputs,alternate)]
            for pending in tasks:
                self.assertEqual(pending.result()["design_status"],"pass")
        recorded=chart.load_json(folder/"build_audit.json")
        digest=chart.sha256_file(folder/"figure.svg")
        self.assertEqual(recorded["outputs"]["svg"]["sha256"],digest)
        self.assertEqual(chart.load_json(folder/"design_audit.json")["svg_sha256"],digest)
        self.assertEqual(chart.load_json(folder/"export_checks.json")["svg_sha256"],digest)

    def test_duplicate_json_and_geometry_tampering_fail(self):
        for raw in ('{"x":1,"x":0}','{"x":1e999}', '{"x":NaN}'):
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                chart.decode_json(raw)
        corrupted=copy.deepcopy(self.mapping)
        corrupted["mappings"][1]["expected_coordinate"]+=5
        with self.assertRaises(chart.ToolError):
            chart.render_svg(self.data,corrupted,self.style)

    def test_optional_xlsx_literal_and_uncached_formula(self):
        path=self.tmp/"references.xlsx"
        content={
            "xl/workbook.xml":'<workbook xmlns:r="urn:rels"><sheets><sheet name="Signal" r:id="R1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels":'<Relationships><Relationship Id="R1" Target="worksheets/table.xml"/></Relationships>',
            "xl/worksheets/table.xml":'<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="inlineStr"><is><t>formula</t></is></c></row><row r="2"><c r="A2"><v>4.3800</v></c><c r="B2"><f>A2+A2</f></c></row></sheetData></worksheet>',
            "xl/sharedStrings.xml":'<sst><si><r><t>Sig</t></r><r><t>nal</t></r></si></sst>',
        }
        with zipfile.ZipFile(path,"w") as dest:
            for name,data in content.items():
                dest.writestr(name,data)
        result=chart.read_source_table(path,{"sheet":"Signal"})
        self.assertEqual(result["header"],["Signal","formula"])
        self.assertEqual(chart.actual_cell(result,{"source_row":2},{"source_column":"A"}),"4.3800")
        self.assertEqual("", chart.actual_cell(result,{"source_row":2},{"source_column":"B"}))
        self.assertEqual("", chart.actual_cell(result,{"source_row":3},{"source_column":"A"}))
        with self.assertRaisesRegex(chart.ToolError, "header_row"):
            chart.read_source_table(path,{"sheet":"Signal","header_row":"1"})


if __name__=="__main__":
    unittest.main()
