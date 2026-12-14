#!/usr/bin/env python3
"""Generate frozen inputs and reviewable outputs from the small invented CSV."""
import argparse
import copy
import csv
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import chart_tool as chart


def stable_label(value):
    return re.sub(r"[^A-Za-z0-9]+","_",value).strip("_")


def example_inputs(source):
    """Defining the figure is an explicit scientific-workflow step."""
    source=Path(source).resolve()
    source_id="S_DEMO"
    case_id="SYNTH-RESPONSE-SERIES"
    evidence={"source_id":source_id,"locator":"Invented example CSV with synthetic response and SEM"}
    sources=[{"source_id":source_id,"path":str(source),"kind":"table","sha256":chart.sha256_file(source)}]
    fields=("condition","group","response_nm","sem_nm")
    units=("unitless","unitless","nM","nM")
    columns=[{"name":field,"label":label,"unit":unit,"source_column":letter}
             for field,label,unit,letter in zip(fields,("Stage","Group","Signal","SEM"),units,"ABCD")]
    with source.open(encoding="utf-8-sig",newline="") as handle:
        reader=csv.DictReader(handle)
        if tuple(reader.fieldnames or [])!=fields:
            raise ValueError("Example CSV must have the documented columns")
        records=list(reader)
    rows=[]
    for seq,raw in enumerate(records,1):
        cells={}
        for column in columns:
            field=column["name"]
            literal=raw[field]
            typed=float(literal) if column["unit"]=="nM" and literal else literal
            cells[field]={"raw":literal,"value":typed if literal else None,"unit":column["unit"],
                          "status":"present" if literal else "missing"}
        rows.append({"row_id":f"R{seq}","source_row":str(seq),"cells":cells})
    table={"table_id":"T_EXAMPLE","source_id":source_id,"locator":"conditions.csv data records","columns":columns,"rows":rows}
    data={"case_id":case_id,"sources":sources,"tables":[table]}
    mapping={"schema_version":"1.0",**copy.deepcopy(data),"scales":[],"series":[],"marks":[],
             "mappings":[],"legend_entries":[],"uncertainties":[],"cell_to_marks":{},"mark_to_cells":{}}
    labels=["Early","Middle","Late"]
    mapping["scales"]=[
        {"scale_id":"stage","axis":"x","type":"band","domain":labels,"range":[94,681],
         "unit":"unitless","label":"Observation stage","label_svg_id":"axis-x",
         "tick_svg_ids":{label:"stage-"+stable_label(label) for label in labels},"source_locators":[evidence]},
        {"scale_id":"signal","axis":"y","type":"linear","domain":[0,14],"range":[370,84],
         "unit":"nM","label":"Signal (nM)","label_svg_id":"axis-y","source_locators":[evidence]},
    ]
    for group,color,symbol in (("Control","#2166AC","circle"),("Treatment","#A73A19","square")):
        rm=[row for row in rows if row["cells"]["group"]["value"]==group]
        series_id="SER_"+group
        series_style={"color":color,"symbol":symbol,"line_dash":"solid"}
        mapping["series"].append({"series_id":series_id,"label":group,"table_id":table["table_id"],
                                  "row_ids":[r["row_id"] for r in rm],"x_field":"condition","y_field":"response_nm",
                                  "error":{"kind":"SEM","field":"sem_nm","representation":"symmetric"},
                                  "style":series_style,"source_locators":[{**evidence,"locator":f"Column B, {group} rows"}]})
        mapping["legend_entries"].append({"legend_id":"L_"+group,"series_id":series_id,"label":group,
                                           "style":dict(series_style),"svg_id":"legend-"+group,
                                           "source_locators":[evidence]})
        for row in rm:
            rid=row["row_id"]
            mid="M_"+rid
            row_loc={**evidence,"locator":f"Data record {row['source_row']}"}
            mapping["marks"].append({"mark_id":mid,"svg_id":"mark-"+mid,"mark_type":"bar",
                                     "series_id":series_id,"row_id":rid,"source_locators":[row_loc]})
            for field,channel,scale,letter in (("condition","x","stage","A"),("response_nm","y","signal","C"),
                                                ("sem_nm","error","signal","D")):
                cell=row["cells"][field]
                mapping["mappings"].append({"mapping_id":f"MAP_{rid}_{channel}","table_id":table["table_id"],
                                            "row_id":rid,"field":field,**{key:cell[key] for key in ("raw","value","unit")},
                                            "series_id":series_id,"mark_id":mid,"channel":channel,"scale_id":scale,
                                            "source_locators":[{**row_loc,"locator":f"{row_loc['locator']}, column {letter}"}]})
    chart.regenerate_geometry(mapping)
    style={"width":760,"height":445,"background":"#FFFFFF","title":"Synthetic response by observation stage",
           "font_size":13,"tick_count":5,"font_family":"Arial, Helvetica, DejaVu Sans, sans-serif"}
    return data,mapping,style


def create_example(out,source=None,renderer=None):
    out=Path(out).resolve()
    source=Path(source) if source is not None else ROOT/"examples"/"conditions.csv"
    data,mapping,style=example_inputs(source)
    paths=[out/name for name in ("chart_data.json","mapping.json","style.json")]
    case_path=out/"example.case.json"
    contract={"type":"object","properties":{
        "case_id":{"type":"string"},"status":{"type":"string"},"editable_source":{"type":"string"},
        "rendered_previews":{"type":"object","properties":{"png":{"type":"string"},"pdf":{"type":"string"}}},
        "scope":{"type":"string"},"deliverables":{"type":"array"},"source_evidence":{"type":"array"},
        "remaining_review":{"type":"array"},
    }}
    chart.atomic_json(case_path,{"case_id":data["case_id"],"output_contract":contract,
                                 "notice":"Invented local fixture for interface demonstration"})
    result=chart.init_result(case_path,out/"result.json",out/"contract.snapshot.json")
    for path,doc in zip(paths,(data,mapping,style)):
        chart.atomic_json(path,doc)
    errors,warnings=chart.validate_mapping(mapping,verify_source_hashes=True)
    chart.require(not (errors or warnings),"; ".join(errors+warnings))
    record=chart.audit_source_mapping(mapping)
    chart.atomic_json(out/"source_audit.json",record)
    chart.require(record["status"]=="pass","example source cells did not match")
    summary=chart.build(*paths,out,export_formats="png,pdf" if renderer else None,
                        renderer=renderer or "auto",strict=True)
    svg=out/"figure.svg"
    recovery=chart.recover_svg(data,mapping,style,svg.read_bytes())
    chart.atomic_json(out/"mark_recovery.json",recovery)
    reverse=chart.reverse_lookup(mapping,"row","T_EXAMPLE|R1")
    chart.atomic_json(out/"reverse_lookup.json",reverse)
    source_map=[{"mark_id":m["mark_id"],"svg_id":m["svg_id"],
                 "mapping_ids":mapping["mark_to_cells"][m["mark_id"]]} for m in mapping["marks"]]
    chart.atomic_json(out/"source_map.json",{"marks":source_map,"note":"Full physical locators are stored in mapping.json."})
    render_check=chart.verify_rerender(*paths,svg,out/"rerender_check.json")
    chart.require(render_check["status"]=="pass","rerender differed")
    chart.atomic_json(out/"change_log.json",{"operation":"create","created_from_sha256":data["sources"][0]["sha256"],
                                            "output_sha256":chart.sha256_file(svg),"changes":[]})
    result.update(status="partial",scope="synthetic example",
                  editable_source=svg.name,rendered_previews={f:(out/f"figure.{f}").name
                  if (out/f"figure.{f}").is_file() else "" for f in ("png","pdf")},
                  uncertainties=[],remaining_review=["Review exact final text and figures visually."],
                  source_evidence=data["sources"])
    if not renderer:
        result["uncertainties"].append({"issue":"Real preview export was not requested"})
    known={"example.case.json","contract.snapshot.json","chart_data.json","mapping.json","style.json",
           "source_audit.json","figure.svg","plot_chart.py","build_audit.json","design_audit.json",
           "export_checks.json","mark_recovery.json","reverse_lookup.json","source_map.json",
           "rerender_check.json","change_log.json"}
    if renderer:
        known.update(("figure.png","figure.pdf"))
    hashes={name:chart.sha256_file(out/name) for name in sorted(known) if (out/name).is_file()}
    result["deliverables"]=sorted(hashes.keys()|{"versions.json","result.json"})
    chart.atomic_json(out/"versions.json",{"tool_version":chart.TOOL_VERSION,"source_sha256":data["sources"][0]["sha256"],
                                          "output_sha256":hashes,"export_status":summary["export_status"],
                                          "rerun_command":"python plot_chart.py --data chart_data.json --mapping mapping.json --style style.json --output rerun.svg"})
    chart.atomic_json(out/"result.json",result)
    return out


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir",type=Path)
    parser.add_argument("--source",type=Path,help="Use the same example CSV schema with reviewed changed values")
    parser.add_argument("--renderer",choices=("auto",*chart.RENDERERS),help="request real PNG and PDF")
    args=parser.parse_args(argv)
    print(create_example(args.out_dir,args.source,args.renderer))


if __name__=="__main__":
    main()
