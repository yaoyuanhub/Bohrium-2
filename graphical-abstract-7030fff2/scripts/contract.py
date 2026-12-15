from common import *


def result(a):
    case = js(a.case_json) if P(a.case_json).is_file() else {}
    uncertain = list(a.uncertainty)

    def get(f):
        if not f:
            return {}
        if not P(f).is_file():
            uncertain.append("missing evidence: " + str(f))
            return {}
        return js(f)

    pr = get(a.provenance_json)
    ed = get(a.changelog_json)
    data = get(a.data_mapping_json)
    audit = get(a.audit_json)

    def files(seq):
        out = []
        for f in seq:
            p = P(f)
            ok = p.is_file()
            if not ok:
                uncertain.append("missing file: " + str(f))
            out.append(
                dict(
                    path=str(f),
                    filename=p.name,
                    exists=ok,
                    size_bytes=p.stat().st_size if ok else 0,
                    sha256=hashlib.sha256(p.read_bytes()).hexdigest() if ok else None,
                )
            )
        return out

    src = files(a.editable_source)
    ex = files(a.export_file)

    def choose(seq, k):
        return next(
            (v["path"] for v in seq if v["exists"] and v["filename"].lower().endswith("." + k)), None
        )

    missing = any(not v["exists"] for v in src + ex)
    state = "partial" if missing and a.status == "completed" else a.status
    d = dict(
        schema_version="1.0.0",
        case_id=a.case_id or case.get("case_id") or case.get("id") or "unknown-case",
        status=state,
        generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        summary=a.summary,
        editable_source=dict(files=src, primary_svg=choose(src, "svg")),
        exports=dict(
            files=ex,
            pdf=choose(ex, "pdf"),
            png=choose(ex, "png"),
            audit_status=audit.get("overall_status"),
            audit_path=a.audit_json,
        ),
        provenance_and_changes=dict(
            provenance_map_path=a.provenance_json,
            element_count=len(pr.get("elements", [])),
            sources=pr.get("sources", []),
            change_log_path=a.changelog_json,
            change_summary=ed.get("summary"),
            data_mapping_path=a.data_mapping_json,
            data_legend_verified=data.get("legend_bijection_verified"),
        ),
        sources=pr.get("sources") or ([data["source_data"]] if data.get("source_data") else []),
        change_log=ed.get("operations", []),
        audit_summary=dict(
            status=audit.get("overall_status"),
            issues=[k for k, v in audit.get("checks", {}).items() if v["status"] != "PASS"],
            unchecked=["scientific interpretation", "rendered appearance"],
        ),
    )
    extra = get(a.extra_fields_json)
    d.update(extra)
    d.setdefault("uncertainties", uncertain + pr.get("uncertainties", []))
    d.setdefault("uncertainty", d["uncertainties"])
    contract = case.get("output_contract") or []
    if isinstance(contract, dict):
        contract = (
            contract.get("required_fields")
            or contract.get("fields")
            or [k for k in contract if k not in ("description", "schema", "fields", "required_fields")]
        )
    keys = list(map(str, contract))
    d["output_contract_check"] = dict(expected_keys=keys, missing_keys=[k for k in keys if k not in d])
    save(a.out, d)
    print(json.dumps(d["output_contract_check"]))
    return int(missing)
