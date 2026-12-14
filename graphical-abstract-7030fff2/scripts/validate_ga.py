"""Validate the figure plan, attribution, and agreement with source tabular data."""
from __future__ import annotations
import argparse
from pathlib import Path

from ga_common import ENTITIES, RELATIONS, number, owner, parts, read_json, relation, report, rows_from, safe_id


def attributed(item):
    reference = item.get("source_ref")
    if isinstance(reference,dict):
        return any(v is not None and str(v).strip() for v in reference.values())
    return bool(reference.strip()) if isinstance(reference,str) else isinstance(reference,list) and bool(reference)


has_source_ref=attributed


def load_source_table(data_path,category_col,value_col=""):
    try:
        path=Path(data_path)
        if path.suffix.lower()==".json":
            obj=read_json(path)
            records=obj if isinstance(obj,list) else obj.get("rows",obj.get("data",[]))
            rows=[r for r in records if isinstance(r,dict)] if isinstance(records,list) else []
            columns=set().union(*(r.keys() for r in rows))
        elif path.suffix.lower() in {".csv",".tsv"}:
            columns,rows=rows_from(path)
        else:
            return None,{}
    except (OSError,ValueError,ImportError):
        return None,{}
    if category_col not in columns:
        return None,{}
    categories={}
    values={}
    for row in rows:
        name=str(row.get(category_col) or "").strip()
        if name:
            categories[name]=None
            try:
                value=float(row.get(value_col)) if value_col else None
            except (ValueError,TypeError):
                value=None
            if value is not None:
                values[name]=value
    return list(categories) or None,values


def validate(spec, source_data="", category_col="", value_col="", extended=False):
    errors, warnings = [], []
    panels, nodes, edges = parts(spec)
    bars = spec.get("embedded_bars") or []
    modes = {"four_stage","three_stage","compartment","grid","free"}
    mode = str((spec.get("layout") or {}).get("mode") or "four_stage").strip().lower()
    if extended and mode not in modes:
        errors.append(f"Unsupported layout mode: {mode}")
    if not str(spec.get("title") or "").strip():
        warnings.append("Missing top-level 'title'; add a concise headline for the Graphical Abstract.")
    if not isinstance(nodes,list) or (not nodes and not bars):
        errors.append("Spec must define at least one node in 'nodes' (or data items in 'embedded_bars').")
    uncertain = {str(item.get("element_id")) for item in spec.get("uncertainties", []) if isinstance(item, dict)}

    known={kind:set() for kind in ("panel","node","edge")}
    def register(item,kind,default=""):
        key=str(item.get("id") or default)
        if kind!="edge":
            key=key.strip()
        if not key:
            who="Panel/stage" if kind=="panel" else "Node"
            errors.append(f"{who} missing required 'id'.")
            return ""
        seen=known[kind]
        identity=safe_id(key) if extended else key
        if identity in seen:
            errors.append(f"Duplicate {kind} id: '{identity}'.")
        seen.add(identity)
        return key

    panel_ids=set()
    for panel in panels:
        key=register(panel,"panel")
        if key:
            panel_ids.add(key)
            if extended and not attributed(panel) and key not in uncertain:
                warnings.append(f"panel '{key}' has no source_ref or matching uncertainty")
    node_ids=set()
    roles = {str(p.get("role") or "default").strip().lower() for p in panels if str(p.get("id") or "").strip()}
    if mode == "four_stage":
        normalized = roles | ({"method"} if "mechanism" in roles else set())
        absent = sorted({"problem","method","results","conclusion"}-normalized)
        if absent:
            warnings.append(f"four_stage layout is missing narrative roles {absent}; ensure Problem->Method->Results->Conclusion coverage or switch layout.mode.")
    if extended and mode == "three_stage" and len(panels) != 3:
        warnings.append("Three-stage layout expects three panels")
    if extended and mode == "compartment" and not panels:
        warnings.append("No spatial compartments were declared")
    verbose=[]
    for n in nodes:
        key, name = register(n,"node"), str(n.get("label") or "").strip()
        if not key:
            continue
        node_ids.add(key)
        if not name:
            errors.append(f"Node '{key}' missing non-empty 'label'.")
        if len(name) > 48:
            verbose.append(key)
        if owner(n) and (panel_ids or extended) and owner(n) not in panel_ids:
            errors.append(f"Node '{key}' references unknown panel '{owner(n)}'.")
        if not attributed(n) and key not in uncertain:
            warnings.append(f"Node '{key}' ('{name}') lacks source_ref and is not logged in uncertainties.")
        kind = str(n.get("entity_type") or n.get("role") or "default").lower()
        if extended and kind not in ENTITIES and not n.get("shape"):
            warnings.append(f"Node '{key}' uses an unrecognized entity type '{kind}'")
    if verbose:
        warnings.append(f"Verbose on-figure labels (>48 chars) on nodes {verbose}; move explanatory prose to 'annotations' (caption-only).")
    if extended and panel_ids & node_ids:
        errors.append(f"Panel and node IDs overlap: {sorted(panel_ids & node_ids)}")
    for i,e in enumerate(edges,1):
        key=register(e,"edge",f"e{i}")
        for endpoint in ("source","target"):
            if e.get(endpoint) not in node_ids | panel_ids:
                errors.append(f"Dangling edge '{key}': unknown {endpoint} '{e.get(endpoint)}'.")
        if relation(e) not in RELATIONS:
            warnings.append(f"Edge '{key}' uses non-standard relation_type '{relation(e)}'. Standard: {sorted(RELATIONS)}.")
        if relation(e) == "unconfirmed" and str(e.get("id") or f"e{i}") not in uncertain:
            warnings.append(f"Unconfirmed edge '{key}' should be documented in 'uncertainties'.")
        if not attributed(e) and key not in uncertain:
            warnings.append(f"Edge '{key}' ({e.get('source')}->{e.get('target')}) lacks source_ref and is not logged in uncertainties.")
    labels = []
    for i, bar in enumerate(bars,1):
        key = bar.get("id") or f"bar_group_{i}"
        if bar.get("panel") and (panel_ids or extended) and bar.get("panel") not in panel_ids:
            errors.append(f"Embedded bar group '{key}' references unknown panel '{bar.get('panel')}'.")
        if not attributed(bar) and key not in uncertain:
            warnings.append(f"Embedded bar group '{key}' lacks source_ref.")
        if not bar.get("items"):
            errors.append(f"Embedded bar group '{key}' has empty 'items'.")
        for item in bar.get("items") or []:
            name = str(item.get("label") or "").strip()
            value = item.get("value")
            if not isinstance(value,(int,float)):
                errors.append(f"Embedded bar '{name}' in '{key}' has non-numeric value={value!r}.")
            elif extended and (not name or number(value) is None):
                errors.append(f"Bar group '{key}' needs a category and a finite numeric value")
            if extended and item.get("error") is not None and (number(item["error"]) is None or number(item["error"]) < 0):
                errors.append(f"Bar group '{key}' has an invalid error magnitude")
            if name:
                labels.append(name)
    for section in (("scale_bar","insets","annotations") if extended else ()):
        entries = spec.get(section)
        if isinstance(entries, dict):
            entries = [entries]
        for i,item in enumerate(entries or [],1):
            key = item.get("id") or (section if section=="scale_bar" else f"{section}_{i}")
            if not attributed(item) and key not in uncertain:
                warnings.append(f"{key}: source attribution is missing")
    density = round(len(edges)/max(1,len(nodes)),2)
    if not spec.get("legend") and (edges or bars or extended):
        warnings.append("No legend entries defined; include a legend explaining arrows, colors, or series.")
    crowding = len(nodes)>22 or density>2.2
    if crowding:
        warnings.append(f"Overcrowding risk: {len(nodes)} nodes and {len(edges)} edges (density={density}). Trim secondary details into caption annotations.")
    sync = None
    if source_data and category_col:
        try:
            if extended:
                columns, rows = rows_from(source_data)
                if category_col not in columns or extended and value_col and value_col not in columns:
                    raise ValueError(f"Missing requested column {category_col!r} or {value_col!r}")
                source = {}
                for row in rows:
                    category = str(row.get(category_col) or "").strip()
                    if not category:
                        continue
                    try:
                        value = float(row.get(value_col)) if value_col else None
                    except (ValueError,TypeError):
                        value = None
                    if extended and value_col and value is None:
                        errors.append(f"Missing numeric source value for '{category}'")
                    if extended and category in source and value_col and source[category] != value:
                        errors.append(f"Source category '{category}' has multiple numeric values")
                    if value is not None or category not in source:
                        source[category] = value
            else:
                categories,values=load_source_table(source_data,category_col,value_col)
                source={category:values.get(category) for category in categories or []}
            if not source:
                raise ValueError(f"No values for category column '{category_col}'")
            observed = [str(i.get("data_category") or i.get("label") or "").strip() for i in spec.get("legend", [])
                        if isinstance(i,dict) and str(i.get("kind","")).lower() in {"node","series","category","bar"}] or labels
            missing, extra = [s for s in source if s not in observed], [s for s in observed if s not in source]
            if extended and len(observed)!=len(set(observed)):
                errors.append("Figure categories are not one-to-one")
            mismatch = []
            for bar in bars:
                for item in bar.get("items") or []:
                    category = str(item.get("label") or "").strip()
                    expected=source.get(category)
                    raw=item.get("value")
                    actual=float(raw) if isinstance(raw,(int,float)) else None
                    if extended and value_col and category not in source:
                        errors.append(f"Embedded bar category '{category}' is absent from the source table")
                    if actual is not None and expected is not None and abs(actual-expected)>max(.001,.01*abs(expected)):
                        mismatch.append(dict(category=category,figure_value=actual,source_value=expected))
                        errors.append(f"Numeric value mismatch for '{category}': embedded bar has {actual}, source data '{value_col}' has {expected}.")
            if missing:
                errors.append(f"Source data categories missing from Graphical Abstract legend/bars: {missing}")
            if extra:
                errors.append(f"Graphical Abstract legend/bars contain categories absent from source data: {extra}")
            sync = dict(source_categories=list(source),figure_categories=observed,missing_in_figure=missing,
                        extra_in_figure=extra,value_col_checked=value_col or None,value_mismatches=mismatch)
        except (OSError, ValueError, ImportError) as exc:
            errors.append(f"Could not read category column '{category_col}' from '{source_data}'.")
    def coverage(records,need_id=False):
        count=sum(attributed(r) and (not need_id or bool(str(r.get("id") or "").strip())) for r in records)
        return round(count/len(records),4) if records else 1.0
    return {"status":"FAIL" if errors else "PASS_WITH_WARNINGS" if warnings else "PASS",
            "errors":errors,"warnings":warnings,
            "metrics":{"layout_mode":mode,"panel_count":len(panels),"panel_roles":sorted(roles),"node_count":len(nodes),
                       "edge_count":len(edges),"embedded_bar_groups":len(bars),"edge_density":density,"overcrowded":crowding,
                       "node_source_coverage":coverage(nodes,True),"edge_source_coverage":coverage(edges),
                       "has_scale_bar":bool(spec.get("scale_bar"))},"data_legend_sync":sync}


def validate_ga(spec,source_data_path=None,category_col="",value_col=""):
    return validate(spec,source_data_path,category_col,value_col)


def main():
    parser=argparse.ArgumentParser(description="Validate a Graphical Abstract ga_spec.json.")
    parser.add_argument("--spec",required=True,type=Path,help="Path to ga_spec.json")
    for field,description in (
        ("source-data","Optional CSV/TSV/JSON source data for category/value verification"),
        ("category-col","Category column name in --source-data"),
        ("value-col","Optional numeric column in --source-data to verify embedded_bars values"),
        ("out","Optional validation JSON output path"),
    ):
        parser.add_argument("--"+field,default="",help=description)
    parser.add_argument("--check-svg",help="Compare emitted evidence with the current spec and table")
    parser.add_argument("--strict",action="store_true",help="Exit non-zero on warnings too")
    a=parser.parse_args()
    from ga_measurements import prepare
    try:
        spec=prepare(read_json(a.spec),a.spec)
        result=validate(spec,a.source_data,a.category_col,a.value_col)
        if a.check_svg and not result["errors"]:
            import xml.etree.ElementTree as ET
            try:
                root=ET.parse(a.check_svg).getroot()
            except ET.ParseError as e:
                raise ValueError(str(e)) from e
            if spec.get("encodings"):
                from render_ga import Drawing,select_font
                import ga_encoding
                page=Drawing(spec,select_font(spec,""))
                page.compile()
                ga_encoding.verify(page,root)
    except (TypeError,ValueError,KeyError,ImportError,OSError,AttributeError) as exc:
        # Report independent structural errors even when the source binding fails.
        try:
            result=validate(read_json(a.spec),a.source_data,a.category_col,a.value_col)
        except (TypeError,ValueError,KeyError,ImportError,OSError,AttributeError):
            result={"errors":[],"warnings":[]}
        result["status"]="FAIL"
        result["errors"].append(str(exc))
    print(report(result,a.out))
    return 1 if result["errors"] else 2 if a.strict and result["warnings"] else 0


if __name__=="__main__":
    raise SystemExit(main())
