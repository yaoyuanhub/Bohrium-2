"""Build native frozen charts from a long table. Recheck group membership against source cells."""
import argparse
import json
import math
from pathlib import Path
from collections import defaultdict

import chart_tool as c
from chart_tool import require
from validate_artifacts import check_report


def letter(n):
    return (letter((n-1)//26) if n > 26 else "") + chr(65+(n-1)%26)


def records(spec):
    allowed = {"case_id","source","sheet","kind","x","y","group","unit","x_unit","where",
               "error","width","height","title","x_label","y_label","font_family","font_size"}
    require(not set(spec)-allowed, f"unknown fields: {sorted(set(spec)-allowed)}")
    require(spec["kind"] in ("bar","point","line"), "use bar, point or line")
    require(all(c.is_text(spec[k]) for k in ("case_id","x","y","group","unit")), "missing field or unit")
    path = Path(spec["source"])
    require(path.is_absolute(), "source must be absolute")
    data = c.read_source_table(path,spec)
    if not data.get("xlsx_sparse"):
        require("sheet" not in spec, "sheet applies only to XLSX")
    header = data["header"]
    require(len(header)==len(set(header)) and all(x.strip() for x in header), "blank/duplicate header")
    fields = {k:spec[k] for k in ("x","y","group")}
    err = spec.get("error")
    if "error" in spec:
        require(isinstance(err,dict) and c.is_text(err.get("kind")) and
                err["kind"].lower() not in ("unknown","?","na"), "specify sourced interval meaning")
        if set(err)=={"kind","field"}:
            fields["error"] = err["field"]
        else:
            require(set(err)=={"kind","low","high"}, "use field or low/high endpoints")
            fields.update(error_low=err["low"],error_high=err["high"])
    where = spec.get("where",{})
    require(isinstance(where,dict) and all(isinstance(v,str) for v in where.values()), "where uses literal strings")
    require(len(set(fields.values()))==len(fields),"duplicate channel columns")
    for k in [*fields.values(),*where]:
        require(k in header, f"missing column {k!r}")
    columns = {k:letter(header.index(name)+1) for k,name in fields.items()}
    rows = data["rows"]
    numbers = sorted(i for i in rows if i>1) if data.get("xlsx_sparse") else range(1,len(rows)+1)
    kept, excluded, seen = [], [], set()
    for i in numbers:
        if data.get("xlsx_sparse"):
            raw = [rows[i].get(j,"") for j in range(1,len(header)+1)]
        else:
            raw = rows[i-1]
        if not any(raw):
            continue
        require(len(raw)==len(header), f"ragged row {i}")
        record = dict(zip(header,raw))
        if any(record[key]!=v for key,v in where.items()):
            excluded.append(i)
            continue
        cells = {}
        for k,name in fields.items():
            s = record[name]
            require(s.strip() and s==s.strip(),f"missing or padded value: {name}, row {i}")
            if k=="group" or (k=="x" and spec["kind"]=="bar"):
                v = s
            else:
                v = float(s)
                require(math.isfinite(v) and c.raw_matches(s,v),f"invalid number at {name}, row {i}")
            unit = "unitless" if k=="group" else spec.get("x_unit","unitless") if k=="x" else spec["unit"]
            cells[k] = dict(raw=s,value=v,status="present",unit=unit)
        key = cells["group"]["raw"], cells["x"]["value"]
        require(key not in seen or spec["kind"]=="point",f"repeated group/x at row {i}; resolve replicates first")
        seen.add(key)
        if "error" in fields:
            require(cells["error"]["value"]>=0,f"negative error at row {i}")
        if "error_low" in fields:
            require(cells["error_low"]["value"]<=cells["y"]["value"]<=cells["error_high"]["value"],
                    f"check interval endpoints at row {i}")
        kept.append(dict(row_id=f"R{i}",source_row=str(i),cells=cells))
    require(kept,"no selected rows")
    return kept, fields, columns, excluded, data["row_convention"]


def domain(values, bar=False):
    lo,hi = min(values),max(values)
    if bar:
        lo,hi = min(lo,0),max(hi,0)
    span = hi-lo or abs(hi) or 1
    if bar and lo==hi==0:
        return [0,1]
    step = 10**(math.floor(math.log10(span))-1)
    return [0 if bar and lo==0 else math.floor((lo-.06*span)/step)*step,
            0 if bar and hi==0 else math.ceil((hi+.06*span)/step)*step]


def make(s):
    rows, fields, cols, excluded, convention = records(s)
    src = dict(source_id="src",path=s["source"],kind="table",sha256=c.sha256_file(Path(s["source"])))
    def loc(where):
        return [dict(source_id="src", locator=where)]
    tab = dict(table_id="T",source_id="src",locator=convention,rows=rows,
               columns=[dict(name=k,source_column=cols[k],label=v,unit=rows[0]["cells"][k]["unit"])
                        for k,v in fields.items()])
    if "sheet" in s:
        tab["sheet"] = s["sheet"]
    data = dict(case_id=s["case_id"],tables=[tab],sources=[src])
    m = dict(data,schema_version="1.0",series=[],scales=[],marks=[],legend_entries=[],mappings=[],uncertainties=[])
    grouped = defaultdict(list)
    xs, ys, links = [], [], []
    for row in rows:
        v = {k:cell["value"] for k,cell in row["cells"].items()}
        grouped[v["group"]].append(row)
        xs.append(v["x"])
        ys.extend((v.get("error_low",v["y"]-v.get("error",0)),v.get("error_high",v["y"]+v.get("error",0))))
    require(len(grouped)<=4,"more than four groups: choose a reviewed palette/layout via native mapping")
    style = {"background":"#FFFFFF","width":760,"height":445,"font_size":13}
    style.update({k:s[k] for k in ("title","width","height","font_family","font_size") if k in s})
    require(style["width"]>=360 and style["height"]>=260,"use a larger canvas or a custom layout")
    bar = s["kind"]=="bar"
    for axis,limits,pixels in (("x",list(dict.fromkeys(xs)) if bar else domain(xs),[100,style["width"]-38]),
                               ("y",domain(ys,bar),[style["height"]-72,90])):
        unit = rows[0]["cells"][axis]["unit"]
        label = s.get(axis+"_label",s[axis])
        if unit!="unitless" and not label.endswith(("("+unit+")","["+unit+"]","_"+unit)):
            label += f" ({unit})"
        if axis=="y" and "error" in s and "y_label" not in s:
            label += "  (" + ("± " if "error" in fields else "") + s["error"]["kind"] + ")"
        m["scales"].append(dict(scale_id=axis,axis=axis,type="band" if bar and axis=="x" else "linear",
                               range=pixels,domain=limits,label=label,label_svg_id="axis-"+axis,unit=unit,
                               source_locators=loc(f"{s[axis]} column {cols[axis]}")))
    if bar:
        m["scales"][0]["tick_svg_ids"] = {v:f"category-{i}" for i,v in enumerate(m["scales"][0]["domain"])}
    for j,(label,group) in enumerate(grouped.items()):
        sid = f"S{j}"
        ink = dict(color=("#2166AC","#A73A19","#006D55","#73468D")[j],
                   symbol=("circle","square","triangle","diamond")[j],line_dash="solid")
        origin = loc(f"{s['group']} column {cols['group']}: {label}")
        series = dict(series_id=sid,label=label,style=ink,source_locators=origin,table_id="T",
                      row_ids=[r["row_id"] for r in group],x_field="x",y_field="y")
        if "error" in fields:
            series["error"] = dict(kind=s["error"]["kind"],representation="symmetric",field="error")
        elif "error_low" in fields:
            series["error"] = dict(kind=s["error"]["kind"],representation="bounds",low_field="error_low",high_field="error_high")
        m["series"].append(series)
        m["legend_entries"].append(dict(series_id=sid,legend_id=f"L{j}",svg_id=f"legend-{sid}",label=label,
                                        style=ink,source_locators=origin))
        for row in group:
            rid = row["row_id"]
            i = int(row["source_row"])
            addr = {k:f"{col}{i if 'sheet' in s or s['source'].lower().endswith('.xlsx') else i+1}" for k,col in cols.items()}
            mid = "M"+rid
            svg = "mark-"+mid
            links.append(dict(svg_id=svg,series=sid,group=label,row_id=rid,source_row=i,cells=addr,
                              error_kind=s.get("error",{}).get("kind")))
            m["marks"].append(dict(mark_id=mid,row_id=rid,series_id=sid,mark_type=s["kind"],svg_id=svg,
                                   source_locators=loc(f"row {i}, group {addr['group']}")))
            for k,cell in row["cells"].items():
                if k=="group":
                    continue
                m["mappings"].append(dict(mapping_id=mid+"_"+k,mark_id=mid,table_id="T",row_id=rid,series_id=sid,
                     field=k,channel=k,scale_id="x" if k=="x" else "y",raw=cell["raw"],value=cell["value"],
                     unit=cell["unit"],source_locators=loc(f"{fields[k]} {addr[k]}, group {addr['group']}")))
    c.regenerate_geometry(m)
    return dict(chart_data=data,mapping=m,style=style,source_map=dict(marks=links,fields=fields,
                source=src,sheet=s.get("sheet"),row_convention=convention,where=s.get("where",{}),excluded_rows=excluded))


def check(s,out):
    docs = make(s)
    data,m,style = (c.load_json(out/(k+".json")) for k in ("chart_data","mapping","style"))
    require(c.load_json(out/"spec.json")==s,"archived spec differs from request")
    for k,val in docs.items():
        require(c.load_json(out/(k+".json"))==val, f"{k}: original row, group, legend or specification mismatch")
    svg = out/"figure.svg"
    buf = svg.read_bytes()
    root,ids,_ = c.parse_svg(buf)
    source = c.read_source_table(Path(s["source"]),s)
    group_column = source["header"].index(s["group"])+1
    for scale in m["scales"]:
        if scale["type"]=="linear":
            labels = [c.exact_text(ids[f"tick-{scale['axis']}-{i}"]) for i in range(c.resolved_style(style)["tick_count"])]
            require(len(labels)==len(set(labels)), "indistinguishable numeric ticks; choose an explicitly rescaled axis")
    for row in docs["source_map"]["marks"]:
        group = c.actual_cell(source,row,{"source_column":letter(group_column)})
        require(row["group"]==group,"group differs from original cell")
        sid = ids[row["svg_id"]].get("data-series-id")
        require(sid==row["series"] and "".join(ids["legend-"+sid].itertext()).strip()==row["group"],
                f"group mismatch for {row['svg_id']}")
    require(buf==c.render_svg(data,m,style),"unexpected SVG differences")
    require(c.recover_svg(data,m,style,buf)["status"]=="pass","mark recovery failed")
    require(c.sha256_file(out/"plot_chart.py")==c.sha256_file(Path(c.__file__)),"different plotting script")
    paths = {k:out/("figure."+k) for k in ("png","pdf")}
    errors = check_report(out/"export_checks.json",svg,root,paths,
                          dict(png=c.png_audit(paths["png"]),pdf=c.pdf_audit(paths["pdf"])))
    require(not errors,str(errors))
    return len(m["marks"])


def run(spec,out,verify=False,renderer="auto"):
    s = c.load_json(spec)
    s["source"] = str((spec.parent/s["source"]).resolve())
    if not verify:
        require(not out.exists() or not any(out.iterdir()),"use a fresh directory")
        docs = make(s)
        m = docs["mapping"]
        errors,warnings = c.validate_mapping(m,True)
        require(not (errors or warnings),str(errors+warnings))
        audit = c.audit_source_mapping(m)
        require(audit["status"]=="pass",str(audit["issues"]))
        out.mkdir(parents=True,exist_ok=True)
        for k,v in dict(docs,spec=s,source_audit=audit).items():
            c.atomic_json(out/(k+".json"),v)
        paths = [out/(k+".json") for k in ("chart_data","mapping","style")]
        c.build(*paths,out,strict=True)
        svg = out/"figure.svg"
        recovery = c.recover_svg(docs["chart_data"],m,docs["style"],svg.read_bytes())
        c.atomic_json(out/"mark_recovery.json",recovery)
        require(recovery["status"]=="pass","bad geometry")
        require(c.verify_rerender(*paths,svg,out/"rerender_check.json")["status"]=="pass","rerender mismatch")
        c.export_svg(svg,"png,pdf",renderer,out,out/"export_checks.json")
    return check(s,out)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--renderer",default="auto",choices=("auto",*c.RENDERERS))
    a = p.parse_args()
    try:
        print(json.dumps({"marks_checked":run(a.spec,a.out,a.check,a.renderer),"review":"visual and scientific review required"}))
    except (ValueError,KeyError,OSError,TypeError,OverflowError,IndexError,AttributeError) as error:
        p.exit(2,f"partial: {error}\n")
