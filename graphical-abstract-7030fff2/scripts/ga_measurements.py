"""Bind small summary charts to original records and compute their physical geometry."""
from copy import deepcopy
import hashlib
import math
from pathlib import Path
from ga_common import rows_from, safe_id, parts, source_attrs
from ga_layout import text_width, wrap


def numeric(value, what):
    try:
        x = float(value)
    except (ValueError,TypeError):
        raise ValueError(f"{what}: missing or non-numeric measurement {value!r}") from None
    if not math.isfinite(x) or isinstance(value,bool):
        raise ValueError(f"{what}: expected a finite measurement")
    return x


def read_binding(group, directory):
    tab = group["table"]
    if not isinstance(tab,dict):
        raise ValueError("table needs file, label and value column names")
    path = Path(tab["file"])
    if not path.is_absolute():
        path = directory / path
    raw_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    columns, rows = rows_from(path,tab.get("sheet"))
    where = tab.get("where") or {}
    fields = [tab["label"],tab["value"]]+([tab["error"]] if tab.get("error") else [])
    if len(set(fields))!=len(fields) or len(columns)!=len(set(columns)):
        raise ValueError("Use distinct measurement columns and unambiguous headers")
    for key in [*fields,*where]:
        if key not in columns:
            raise ValueError(f"Table {path.name} lacks column {key!r}")
    if hashlib.sha256(path.read_bytes()).hexdigest()!=raw_hash:
        raise ValueError(f"Source changed while reading {path.name}")
    original = group.get("items") or []
    items, excluded = [], []
    for i,row in enumerate(rows,1):
        if any(str(row.get(k)).strip()!=str(v).strip() for k,v in where.items()):
            excluded.append(i)
            continue
        label = str(row[fields[0]]).strip() if row.get(fields[0]) is not None else ""
        item = dict(label=label,value=numeric(row.get(fields[1]),f"{label} record {i}"))
        if len(fields)==3:
            item["error"] = numeric(row.get(fields[2]),f"{label} uncertainty at record {i}")
        if original:
            old = original[len(items)] if len(items)<len(original) else {}
            for key in ("label","value","error"):
                if item.get(key)!=old.get(key):
                    raise ValueError(f"Copied {key} differs at {label}, record {i}. Remove copied items or reconcile.")
            if "color" in old:
                item["color"]=old["color"]
        item["source_ref"] = dict(file=tab["file"],sha256=raw_hash,sheet=tab.get("sheet"),
                                  record=i,columns=fields,cells={k:str(row.get(k)) for k in [*where,*fields]})
        items.append(item)
    if not items or (original and len(items)!=len(original)):
        raise ValueError(f"{path.name}: no matching data or copied row count mismatch")
    group["items"] = items
    group["source_ref"] = dict(file=tab["file"],sha256=raw_hash,location=dict(
        sheet=tab.get("sheet"),records=[a["source_ref"]["record"] for a in items],
        excluded_records=excluded,where=where),evidence=fields)
    if tab.get("error") and not group.get("error_definition"):
        group["error_definition"]=str(tab["error"])


def _read_bars(spec, spec_path):
    if not spec.get("embedded_bars"):
        return spec
    result = deepcopy(spec)
    panels,_,_ = parts(result)
    mode = (result.get("layout") or {}).get("mode","four_stage")
    seen = set()
    palette = {str(x.get("data_category") or x.get("label")):x.get("color") or x.get("fill")
               for x in result.get("legend",[]) if x.get("kind") in ("series","category","bar")}
    for i,g in enumerate(result["embedded_bars"],1):
        key = g.get("id") or f"bars_{i}"
        if safe_id(key) in seen:
            raise ValueError(f"Duplicate bar group {key!r}")
        seen.add(safe_id(key))
        if "table" in g:
            read_binding(g,Path(spec_path).resolve().parent)
        if mode not in ("grid","free") and g.get("panel") not in {p["id"] for p in panels}:
            raise ValueError(f"Assign {key} to an existing stage or compartment panel.")
        labels = set()
        for j,item in enumerate(g.get("items") or [],1):
            name = str(item.get("label") or "").strip()
            value = numeric(item.get("value"),f"{key} {name}")
            error = numeric(item.get("error") if item.get("error") is not None else 0,f"{key} {name} uncertainty")
            if error<0:
                raise ValueError(f"Negative uncertainty in {key} {name}")
            if "table" in g and (not name or name in labels):
                raise ValueError(f"Empty or repeated category {name!r}. Select an explicit condition or provide supported summary statistics.")
            labels.add(name)
            if palette.get(name):
                if item.get("color") and item["color"].lower()!=palette[name].lower():
                    raise ValueError(f"{key} {name}: legend and mark disagree on color")
                item["color"]=palette[name]
            if g.get("max_value") is not None and abs(value)+error>numeric(g["max_value"],key)+1e-10:
                raise ValueError(f"{key} {name}: scale clips the observation or its uncertainty")
        if not g.get("items") or (g.get("max_value") is not None and float(g["max_value"])<=0):
            raise ValueError(f"{key}: require observations and a positive scale")
    return result


def measure(group,width):
    # Keep all numbers live. Place long values on their own line instead of shrinking them.
    labels, reads = [], []
    unit = str(group.get("unit") or "")
    suffix = (" " if unit and not unit.startswith("%") else "")+unit
    for i,item in enumerate(group["items"],1):
        value = format(float(item["value"]),".12g")
        if item.get("error") is not None:
            value += "±"+format(float(item["error"]),".12g")
        reads.append(value+suffix)
        labels.append(wrap(str(item.get("label") or f"S{i}"),width-19,9.4))
    number_width = max(text_width(s,9.3) for s in reads)+5
    stacked = width-number_width<84
    track = width-20 if stacked else width-number_width-24
    if track<32 or number_width>width-14:
        raise ValueError("Widen the embedded bar panel to accommodate its numbers and units")
    heading = str(group.get("title") or "")
    if group.get("error_definition"):
        heading += (" · " if heading else "")+str(group["error_definition"])
    title = wrap(heading,width-20,10.2)
    rows = []
    y = 9+len(title)*13
    for label,read in zip(labels,reads):
        rows.append((label,read,y))
        y += 12*len(label)+17+(12 if stacked else 0)
    return dict(title=title,rows=rows,height=y+4,track=track,stacked=stacked)


def draw(page,helpers):
    svg,rect,line,label,colors,dark = helpers
    for key,box in page.bars.items():
        g=box.spec
        plan=measure(g,box.w)
        items=g["items"]
        sid="data-"+safe_id(key)
        root=svg(page.layer["data-visuals"],"g",id=sid,data_bar_group=key,data_source_ref=source_attrs(g))
        rect(root,box.x,box.y,box.w,box.h,"#FFFFFF","#CBD5E1",7,stroke_width=1.1)
        x=round(box.x+10,2)
        if plan["title"]:
            label(root,plan["title"],x,box.y+18,9.5,weight=700,leading=13,id=sid+"-title")
        pairs=[(float(i["value"]),float(i.get("error") or 0)) for i in items]
        signed=any(v-e<0 for v,e in pairs)
        maximum=float(g.get("max_value") or max(abs(v)+e for v,e in pairs) or 1)
        zero=x+plan["track"]/2 if signed else x
        factor=plan["track"]/maximum/(2 if signed else 1)
        marks=[]
        # Use decimal coordinates explicitly so small and zero values retain their true length.
        def coord(u):
            return format(u,".12g")
        for i,((name,read,offset),(value,error),record) in enumerate(zip(plan["rows"],pairs,items),1):
            base=box.y+offset
            middle=base+12*len(name)+5
            signed_color="#D55E00" if value<0 else "#0072B2" if value>0 else "#64748B"
            color=record.get("color") or (signed_color if signed else colors[(i-1)%len(colors)])
            mark=f"{sid}-bar-{i}"
            label(root,name,x,base+8,9.1,"#334155",600,leading=12,id=mark+"-category")
            rect(root,x,middle-4,plan["track"],8,"#F1F5F9",radius=2)
            end=zero+value*factor
            width=abs(value)*factor
            rect(root,coord(min(end,zero)),middle-4,coord(width),8,color,
                 id=mark,data_value=record["value"],data_source_ref=source_attrs(record) or source_attrs(g))
            if signed or value==0:
                line(root,(coord(zero),middle-6),(coord(zero),middle+6),"#64748B",.9,id=mark+"-zero")
            interval=None
            if error:
                lo,hi=end-error*factor,end+error*factor
                interval=[lo,hi]
                line(root,(coord(lo),middle),(coord(hi),middle),dark,1.1,id=mark+"-interval")
                for side,pos in (("lo",lo),("hi",hi)):
                    line(root,(coord(pos),middle-3),(coord(pos),middle+3),dark,1.1,id=mark+"-"+side)
            label(root,read,box.x+box.w-8,middle+(17 if plan["stacked"] else 3),9.1,
                  weight=700,anchor="end",id=mark+"-value")
            marks.append(dict(svg_id=mark,value=record["value"],error=record.get("error"),label=record.get("label"),
                              color=color,zero_x=zero,end_x=end,interval_x=interval,source_ref=record.get("source_ref") or g.get("source_ref")))
        page.record("embedded_bars",key,sid,g,title=g.get("title"),items=items,unit=g.get("unit",""),
                    error_definition=g.get("error_definition"),marks=marks,units_per_svg_unit=1/factor)


def prepare(spec, spec_path):
    result = deepcopy(_read_bars(spec,spec_path))
    for key in ("_encoding_tables","_story"):
        result.pop(key,None)
    for obj in parts(result)[1]:
        obj.pop("_gauge",None)
    import ga_encoding
    ga_encoding.bind(result,spec_path)
    return result
