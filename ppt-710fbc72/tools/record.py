"""Agent-operated checkpoint writer. No content creation or automatic workflow."""
import argparse
import time
import json
from pathlib import Path
from support import read, write, say, evidence

def contract_keys(case):
    c=case.get("output_contract")
    if isinstance(c,dict):
        return list(c)
    if isinstance(c,list) and all(isinstance(k,str) for k in c) and len(c)==len(set(c)):
        return c
    raise ValueError("missing or unsupported output_contract")

def embed(report,rows):
    out={}
    if report:
        for src,target in (("format_fit","format_fit_table"),("inheritance","inheritance_chain"),
                           ("diff","slide_diff"),("checks","checks")):
            out[target]=report.get(src)
        summary=report.get("summary",{})
        fit=report.get("format_fit")
        out["gain"]=dict(fit_match_rate=summary.get("fit_match_rate"),
                         diff_changed_pages=summary.get("diff_changed_pages"),
                         manual_fix_pages=sum(not p["match_all"] for p in fit) if fit is not None else None)
        if fit is not None:
            mapping={}
            for dest,dim in [("fonts","font"),("colors","color"),("layout","layout")]:
                mapping[dest]=[dict(no=p["no"],**{k:p["dimensions"][dim][k] for k in ("template_value","applied","match")}) for p in fit]
            out["font_color_layout_mapping"]=mapping
    if rows is not None:
        out["evidence_map"]=rows
    return out

def persist(path,ledger,old,data,required,stage):
    if not set(required).issubset(data) or (old is not None and not set(old).issubset(data)):
        raise ValueError("contract key loss")
    write(path,data)
    disk=read(path)
    if disk!=data or sorted(disk)!=sorted(data):
        raise ValueError("round-trip mismatch")
    log=dict(time=time.time(),stage=stage,before=len(old) if old is not None else "无文件",
             before_keys=sorted(old) if old is not None else [],after=len(disk),after_keys=sorted(disk),
             required=list(required),status=disk["status"])
    with ledger.open("a",encoding="utf8") as f:
        f.write(json.dumps(log,ensure_ascii=False)+"\n")
    say(**log)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",help="begin, or an Agent-chosen checkpoint name")
    p.add_argument("--input",type=Path,default=Path("/input"))
    p.add_argument("--work",type=Path,default=Path("/app/work"))
    p.add_argument("--output",type=Path,default=Path("/app/output"))
    p.add_argument("--requests",type=int)
    p.add_argument("--seconds",type=float,help="Actual elapsed time when separately metered")
    p.add_argument("--patch",type=Path,help="Agent-provided top-level assignments")
    p.add_argument("--audit",type=Path)
    p.add_argument("--evidence",type=Path)
    p.add_argument("--strict",action="store_true",help="Disallow additional top-level keys")
    opt=p.parse_args()
    now=time.time()
    begin=opt.stage=="begin"
    if begin:
        say(directory=sorted(f.name for f in opt.input.iterdir()))
    case=read(opt.input/"case.json")
    if not isinstance(case,dict):
        raise ValueError("case.json must contain an object")
    opt.work.mkdir(parents=True,exist_ok=True)
    opt.output.mkdir(parents=True,exist_ok=True)
    ledger=opt.work/"writes.jsonl"
    clock=opt.work/"started.json"
    stopped=opt.work/"stopped.json"
    path=opt.output/"result.json"
    old=read(path) if path.exists() else None
    if old is not None and (not isinstance(old,dict) or old.get("case_id")!=case.get("case_id")):
        raise ValueError("different case, use a fresh directory")
    problems=[]
    try:
        keys=contract_keys(case)
    except ValueError as exc:
        keys=[]
        problems.append(str(exc))
    if "case_id" not in case:
        problems.append("missing case_id")
    if begin:
        if old is not None:
            raise ValueError("result exists. Resume in place or use fresh directories")
        data=dict.fromkeys(keys)
        if "case_id" in case:
            data["case_id"]=case["case_id"]
        data["status"]="in_progress"
        write(clock,dict(start=now))
    else:
        if old is None or not clock.exists():
            raise ValueError("begin first")
        data=old.copy()
    if problems:
        say(problems=problems)
        write(opt.work/"contract_problem.json",problems)
        data["status"]="blocked"
        persist(path,ledger,old,data,keys,opt.stage)
        return 2
    elapsed=opt.seconds if opt.seconds is not None else time.time()-read(clock)["start"]
    hit=(opt.requests is not None and opt.requests>=48) or elapsed>=700 or stopped.exists()
    if hit:
        if not stopped.exists():
            write(stopped,dict(stage=opt.stage,elapsed=elapsed,requests=opt.requests))
        data["status"]="partial"
        if not opt.strict or "uncertainty" in data:
            items=data.get("uncertainty")
            if items is None or isinstance(items,list):
                data["uncertainty"]=(items or [])+["Budget stop at "+read(stopped)["stage"]]
    if not begin:
        if opt.patch:
            values=read(opt.patch)
            if not isinstance(values,dict):
                raise ValueError("patch must be an object")
            data.update(values)
        if not hit:
            fields=embed(read(opt.audit) if opt.audit else None,evidence(opt.evidence) if opt.evidence else None)
            data.update({k:v for k,v in fields.items() if not opt.strict or k in keys})
    if hit:
        data["status"]="partial"
    if opt.strict and set(data)-set(keys)-{"case_id","status"}:
        raise ValueError("unknown keys. Map to the case contract explicitly")
    if data.get("case_id")!=case["case_id"] or type(data["case_id"]) is not type(case["case_id"]):
        raise ValueError("case_id changed")
    if data.get("status") not in ("in_progress","complete","partial","failed","blocked"):
        raise ValueError("unknown status")
    persist(path,ledger,old,data,keys,opt.stage)
    if hit:
        say(stop=True,reason=read(stopped))
        return 3
    return 0

if __name__=="__main__":
    raise SystemExit(main())
