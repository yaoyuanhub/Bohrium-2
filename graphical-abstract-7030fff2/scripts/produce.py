"""One or several independently recoverable figures, using the editable tools."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import subprocess
import sys
import os

from ga_common import read_json, report, save
from build_result_json import required_keys

HERE=Path(__file__).resolve().parent


def execute(script,*args,allowed=(0,)):
    cmd=[sys.executable,"-B",str(HERE/(script+".py")),*map(str,args)]
    cp=subprocess.run(cmd,capture_output=True,encoding="utf-8",errors="replace",
                      env=dict(os.environ,PYTHONUTF8="1"),timeout=170)
    if cp.returncode not in allowed:
        raise ValueError(script+" "+(cp.stderr or cp.stdout or "failed").strip()[-750:])
    return cp.returncode


def required(case):
    contract=case.get("output_contract") or {}
    if isinstance(contract,dict) and "required" in contract:
        return set(contract["required"])
    fields=contract if isinstance(contract,list) else required_keys(case)
    return {x.get("name") or x.get("field") or x.get("key") if isinstance(x,dict) else x for x in fields}


def process(job,base,work,dpi,case_id):
    name=job["name"]
    target=lambda suffix:work/(name+suffix)
    source=lambda field:(base/job[field]).resolve()
    issues=[]
    warnings=[]
    args=[]
    if sum(k in job for k in ("spec","data","input_svg"))!=1:
        raise ValueError("Supply one spec, data + chart or input_svg + ops")
    if "spec" in job:
        path=source("spec")
        spec=read_json(path)
        if spec.get("case_id") and spec["case_id"]!=case_id:
            raise ValueError("Spec and case ID disagree")
        execute("validate_ga","--spec",path,"--out",target("-validation.json"))
        warnings.extend(read_json(target("-validation.json")).get("warnings",[]))
        execute("render_ga","--spec",path,"--out-svg",target(".svg"),
                "--out-provenance",target("-sources.json"),"--out-layout",target("-layout.json"))
        layout=read_json(target("-layout.json"))
        if not layout["overlap_free"]:
            issues.append("Inspect and resolve reported overlaps or routing issues")
        preset=spec.get("journal_preset","elsevier_ga")
        if spec.get("encodings"):
            execute("validate_ga","--spec",path,"--check-svg",target(".svg"))
    elif "data" in job:
        execute("render_data_chart","--data",source("data"),"--chart-spec",source("chart"),
                "--out-prefix",target(""),"--out-mapping",target("-mapping.json"),"--dpi",dpi)
        args.append("--skip-export")
        selection=read_json(target("-mapping.json")).get("record_selection",{})
        if selection.get("incomplete"):
            warnings.append("Inspect incomplete records: "+str(selection["incomplete"]))
        preset="elsevier_ga"
    else:
        rc=execute("edit_ga_svg","--input-svg",source("input_svg"),"--ops",source("ops"),
                   "--out-svg",target(".svg"),"--out-changelog",target("-changes.json"),allowed=(0,1))
        if rc:
            issues.append("Unresolved SVG edits. Inspect the change record")
        preset="elsevier_ga"
    rc=execute("export_and_audit","--svg",target(".svg"),"--out-pdf",target(".pdf"),
               "--out-png",target(".png"),"--out-audit",target("-audit.json"),
               "--dpi",dpi,"--preset",job.get("preset",preset),*args,allowed=(0,1))
    audit=read_json(target("-audit.json"))
    if rc or audit.get("overall_status")=="FAIL":
        issues.append("Export checks failed")
    elif audit["overall_status"]!="PASS":
        warnings.append("Inspect warnings in "+target("-audit.json").name)
    return issues,warnings


def main():
    p=argparse.ArgumentParser(description=__doc__)
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--spec",type=Path)
    source.add_argument("--jobs",type=Path,help="JSON with figures list and optional fields")
    p.add_argument("--name",default="figure")
    p.add_argument("--case",type=Path,default=Path("/input/case.json"))
    p.add_argument("--outdir",type=Path,default=Path("/app/output"))
    p.add_argument("--fields",type=Path,help="Top-level case-specific scientific fields")
    p.add_argument("--dpi",type=int,default=300)
    a=p.parse_args()
    case=read_json(a.case)
    case_id=case.get("case_id") or case.get("id")
    if not case_id or a.dpi<1:
        p.error("Need case_id and positive DPI")
    if a.jobs:
        base=a.jobs.resolve().parent
        plan=read_json(a.jobs)
    else:
        base=a.spec.resolve().parent
        plan={"figures":[dict(spec=a.spec.name,name=a.name)]}
    jobs=plan["figures"]
    names=[j["name"] for j in jobs]
    if not names or any(not re.fullmatch(r"[\w-]+",n) for n in names) or len(set(n.casefold() for n in names))!=len(names):
        p.error("Use distinct figure stems with letters, digits, _ or -")
    fields={**plan.get("fields",{}),**(read_json(a.fields) if a.fields else {})}
    protected={"status","case_id","editable_source","exports","output_contract_check","figures","provenance_and_changes"}
    if fields.keys() & protected:
        p.error("Generated fields are reserved: "+str(sorted(fields.keys() & protected)))
    out=a.outdir.resolve()
    out.mkdir(parents=True,exist_ok=True)
    if any((base/j["input_svg"]).resolve()==out/(n+".svg") for j in jobs if "input_svg" in j for n in names):
        p.error("Keep original SVG separate from outputs")
    details={}
    audits={}
    issues=[]
    flags=[]
    made=set()
    for j in jobs:
        n=j["name"]
        row=details[n]={"files":[]}
        with TemporaryDirectory(prefix="ga-run-") as tmp:
            work=Path(tmp)
            try:
                errors,row["warnings"]=process(j,base,work,a.dpi,case_id)
            except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as exc:
                errors=[str(exc)]
            for f in sorted(work.iterdir()):
                if not f.is_file() or not f.stat().st_size:
                    continue
                target=out/f.name
                if f.suffix==".json":
                    data=read_json(f)
                    def move_paths(x):
                        if isinstance(x,list):
                            return [move_paths(y) for y in x]
                        if isinstance(x,dict):
                            return {k:move_paths(v) for k,v in x.items()}
                        if isinstance(x,str):
                            return x.replace(str(work)+os.sep,str(out)+os.sep)
                        return x
                    report(move_paths(data),target)
                    if f.name==n+"-audit.json":
                        audits[n]=data.get("overall_status","UNKNOWN")
                else:
                    save(target,f.read_bytes())
                made.add(f.name)
                row["files"].append(f.name)
            absent=[n+"."+ext for ext in ("svg","pdf","png") if n+"."+ext not in made]
            if absent:
                errors.append("Missing "+", ".join(absent))
            row["issues"]=errors
            issues.extend(n+": "+e for e in errors)
            for ext,flag in [("svg","--editable-source"),("pdf","--export-file"),("png","--export-file")]:
                if n+"."+ext in made:
                    flags.extend([flag,out/(n+"."+ext)])
    def first(suffix):
        return next((n+suffix for n in names if n+suffix in made),None)
    for suffix,flag in [("-sources.json","--provenance-json"),("-changes.json","--changelog-json"),
                        ("-mapping.json","--data-mapping-json"),("-audit.json","--audit-json")]:
        if first(suffix):
            flags.extend([flag,out/first(suffix)])
    missing=[str(f) for f in case.get("required_files",[]) if Path(f).name not in made and Path(f).name!="result.json"]
    if missing:
        issues.append("Missing required files: "+", ".join(missing))
    target=out/"result.json"
    summary=fields.pop("summary",plan.get("summary") or "Requested figures: "+", ".join(names))
    with TemporaryDirectory() as tmp:
        temp=Path(tmp)/"assembled.json"
        execute("build_result_json","--case-json",a.case,"--summary",summary,"--out",temp,*flags)
        result=read_json(temp)
    supplied=fields.pop("uncertainties",[])
    result["uncertainties"].extend(supplied if isinstance(supplied,list) else [supplied])
    result.update(fields,figures=details)
    result["exports"]["audits"]=audits
    if len(jobs)>1:
        result["exports"]["audit_status"]=("FAIL" if "FAIL" in audits.values() else
            "INCOMPLETE" if len(audits)!=len(jobs) else
            "PASS" if set(audits.values())=={"PASS"} else "PASS_WITH_WARNINGS")
    sources=[]
    changes=[]
    for name in names:
        for suffix in ("-sources.json","-changes.json","-mapping.json"):
            item=name+suffix
            if item not in made:
                continue
            data=read_json(out/item)
            if suffix=="-sources.json":
                sources.extend(data.get("sources") or [item])
                if data.get("caption") and not result.get("caption"):
                    result["caption"]=data["caption"]
            elif suffix=="-changes.json":
                changes.append(item)
            else:
                sources.append(item)
    result.setdefault("sources",sources)
    result.setdefault("change_log",changes)
    need=required(case)
    absent=sorted(str(k) for k in need if k not in result or result[k] is None or
                  (isinstance(result[k],str) and not result[k].strip()))
    if absent:
        issues.append("Supply original fields: "+", ".join(absent))
    result["uncertainties"].extend(issues)
    result["output_contract_check"]=dict(expected_keys=sorted(map(str,need)),missing_keys=absent)
    result["status"]=("partial" if any(n+".svg" in made for n in names) else "failed") if issues else "completed"
    report(result,target)
    print(report(dict(status=result["status"],result=str(target),figures=details,issues=issues)))
    return int(bool(issues))


if __name__=="__main__":
    raise SystemExit(main())
