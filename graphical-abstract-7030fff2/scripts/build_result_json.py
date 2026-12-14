"""Assemble the case result and independently hash referenced files."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from ga_common import VERSION, report


def artifact(path):
    p=Path(path)
    if not p.is_file():
        return dict(path=str(p),exists=False,size_bytes=0,sha256=None)
    return dict(path=str(p),filename=p.name,exists=True,size_bytes=p.stat().st_size,sha256=sha256_file(p))


def sha256_file(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact(path_str):
    return artifact(path_str)


def load_json_if_exists(path_str):
    if path_str and Path(path_str).is_file():
        return json.loads(Path(path_str).read_text(encoding="utf-8"))
    return None


def required_keys(case,verify=False):
    contract=case.get("output_contract")
    if isinstance(contract, list):
        return list(map(str,contract))
    if not isinstance(contract,dict):
        return []
    declared=contract.get("required_fields") or contract.get("fields")
    if declared:
        return list(declared)
    if not verify:
        return [k for k in contract if k not in {"required_fields","fields","description","schema"}]
    if contract.get("required"):
        return list(contract["required"])
    properties=contract.get("properties")
    if isinstance(properties,dict):
        return list(properties)
    return [key for key in contract if key not in {"description","schema","type","$schema"}]


def main():
    p=argparse.ArgumentParser(description="Assemble contract-compliant /app/output/result.json.")
    p.add_argument("--case-json",default="/input/case.json",help="Path to /input/case.json")
    p.add_argument("--case-id",default="",help="Override case_id if case.json is absent")
    p.add_argument("--status",choices=("completed","partial","failed"),default="completed")
    p.add_argument("--summary",default="",help="Concise factual summary of deliverables")
    for option,description in (
        ("editable-source","Editable SVG/spec path (repeatable)"),("export-file","Exported PDF/PNG/TIFF path (repeatable)")
    ):
        p.add_argument("--"+option,action="append",default=[],help=description)
    for field,description in (
        ("provenance-json","Path to provenance_map.json"),("changelog-json","Path to change_log.json"),
        ("audit-json","Path to export_audit.json"),("data-mapping-json","Path to data_mapping.json"),
        ("extra-fields-json","Optional JSON file with extra contract fields")
    ):
        p.add_argument("--"+field,default="",help=description)
    p.add_argument("--uncertainty",action="append",default=[],help="Explicit uncertainty note (repeatable)")
    p.add_argument("--out",default="/app/output/result.json",help="Output result.json path")
    a=p.parse_args()
    uncertainty=list(a.uncertainty)
    def optional(path):
        value=load_json_if_exists(path)
        return value if isinstance(value,dict) else {}
    case=optional(a.case_json)
    prov,change,audit,mapping,extra=[optional(arg) for arg in (
        a.provenance_json,a.changelog_json,a.audit_json,a.data_mapping_json,a.extra_fields_json)]
    editable=[artifact(f) for f in a.editable_source]
    exports=[artifact(f) for f in a.export_file]

    def select(rows,extension):
        return next((row["path"] for row in rows if row["exists"] and row["path"].lower().endswith(extension)),None)

    selected=select(editable,".svg")
    missing=[f["path"] for f in editable+exports if not f["exists"]]
    if missing:
        uncertainty.append(f"Declared artifact file(s) missing on disk at packaging time: {missing}")
    uncertainty += prov.get("uncertainties") or []
    editable_block=dict(files=editable,primary_svg=selected)
    export_block=dict(files=exports,pdf=select(exports,".pdf"),png=select(exports,".png"),
                      audit_status=audit.get("overall_status"),audit_path=a.audit_json or None)
    provenance_block=dict(provenance_map_path=a.provenance_json or None,element_count=len(prov.get("elements",[])),
                          sources=prov.get("sources",[]),change_log_path=a.changelog_json or None,
                          change_summary=change.get("summary"),data_mapping_path=a.data_mapping_json or None,
                          data_legend_verified=mapping.get("legend_bijection_verified"))
    case_id=a.case_id or case.get("case_id") or case.get("id") or "unknown-case"
    effective_status="partial" if missing and a.status=="completed" else a.status
    result=dict(schema_version=VERSION,case_id=case_id,status=effective_status,
                generated_at_utc=datetime.now(timezone.utc).isoformat(),summary=a.summary,
                editable_source=editable_block,exports=export_block,provenance_and_changes=provenance_block,
                uncertainties=uncertainty)
    result.update(extra)
    keys=required_keys(case)
    absent=[key for key in keys if key not in result]
    if keys:
        result["output_contract_check"]=dict(expected_keys=keys,missing_keys=absent)
    report(result,a.out)
    print(report(dict(written=str(Path(a.out)),case_id=case_id,status=effective_status,
                      verified_editable=sum(r["exists"] for r in editable),verified_exports=sum(r["exists"] for r in exports),
                      missing_files=missing,missing_contract_keys=absent)))
    return int(bool(missing))


if __name__=="__main__":
    raise SystemExit(main())
