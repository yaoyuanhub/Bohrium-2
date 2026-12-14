"""Draw quantitative keys on named entities without changing their categorical shape."""
import math
from pathlib import Path
from copy import deepcopy

from ga_common import SVG, parts, safe_id, svg, source_attrs
from ga_layout import text_width
from ga_measurements import numeric, read_binding


def readout(value,unit):
    return format(value,".12g")+("" if unit=="%" else " ")+unit


def bind(spec,path):
    groups = spec.get("encodings",[])
    if not groups:
        return
    nodes = parts(spec)[1]
    by_id = {n["id"]:n for n in nodes}
    if len(nodes)!=len({safe_id(n["id"]) for n in nodes}):
        raise ValueError("Encoded nodes require unique editable IDs")
    bars = {g["id"]:g for g in spec.get("embedded_bars",[]) if "id" in g}
    ids = {safe_id(k) for k in bars}
    tables = spec["_encoding_tables"] = {}
    for group in groups:
        key = group["id"]
        channel = group["channel"]
        unit = str(group.get("unit") or "").strip()
        if not key or safe_id(key) in ids or not unit or not group.get("title"):
            raise ValueError("Each encoding needs a distinct id, title and unit")
        ids.add(safe_id(key))
        if channel not in ("length","area","color","brightness"):
            raise ValueError(f"{key}: choose length, area, color or brightness")
        if ("table" in group) == ("from_bars" in group):
            raise ValueError(f"{key}: use one table or from_bars binding")
        if "from_bars" in group:
            data = bars.get(group["from_bars"])
            if not data or not data.get("table") or data.get("unit")!=unit:
                raise ValueError(f"{key}: reference an existing table-backed group with matching units")
        else:
            data = dict(unit=unit,table=deepcopy(group["table"]))
            read_binding(data,Path(path).resolve().parent)
        tables[key]=data
        items = {item["label"]:item for item in data["items"]}
        if len(items)!=len(data["items"]) or "" in items:
            raise ValueError(f"{key}: condition is ambiguous, filter rows before encoding")
        targets = group["targets"]
        if not isinstance(targets,dict) or not targets:
            raise ValueError(f"{key}: map node IDs to row labels")
        if any(n not in by_id or row not in items for n,row in targets.items()):
            raise ValueError(f"{key}: check every node ID and original label")
        column = group.get("unit_column")
        if column:
            from ga_common import rows_from
            import hashlib
            tab = data["table"]
            src = Path(path).resolve().parent/Path(tab["file"])
            headers,rows=rows_from(src,tab.get("sheet"))
            if hashlib.sha256(src.read_bytes()).hexdigest()!=data["source_ref"]["sha256"]:
                raise ValueError(f"{key}: source changed during unit check")
            if column not in headers or any(str(rows[items[row]["source_ref"]["record"]-1][column]).strip()!=unit for row in targets.values()):
                raise ValueError(f"{key}: column units do not match {unit}")
        values = [items[label]["value"] for label in targets.values()]
        lo,hi = min(values),max(values)
        if "domain" in group:
            lo,hi = [numeric(v,key) for v in group["domain"]]
        elif channel=="length":
            lim = max(abs(lo),abs(hi))
            lo,hi = (-lim if lo < 0 else 0),lim
        elif channel=="area":
            lo = 0
        if hi<=lo or not math.isfinite(hi-lo) or min(values)<lo or max(values)>hi:
            raise ValueError(f"{key}: supply a nonempty finite domain covering the data")
        if (channel=="area" and lo!=0) or (channel=="length" and not lo<=0<=hi):
            raise ValueError(f"{key}: length must include zero and area must start at zero")
        group.update(unit=unit,domain=[lo,hi],source_ref=data["source_ref"])
        for node,label in targets.items():
            obj = by_id[node]
            if "_gauge" in obj:
                raise ValueError(f"{node}: use one quantitative key per entity")
            item = items[label]
            value = item["value"]
            title = readout(value,unit)
            if item.get("error") is not None:
                if item["error"]<0:
                    raise ValueError(f"{key}: invalid uncertainty")
                title = format(value,".12g")+"±"+readout(item["error"],unit)
            obj["_gauge"] = dict(group=group,item=item,text=title)


def measure(node,width,needed):
    gauge=node.get("_gauge")
    if not gauge:
        return 0
    require = 88 + text_width(gauge["text"],10)
    if width < require:
        raise ValueError(f"{node['id']}: increase node width to {math.ceil(require)} for the physical value")
    if node.get("height") and float(node["height"])<needed+32:
        raise ValueError(f"{node['id']}: allow automatic height or reserve another 32 units")
    return 32


def pigment(channel,t):
    # Equal-luminance categorical fills would hide a measurement. Use an ordered ramp.
    start,end = ((237,237,237),(25,25,25)) if channel=="brightness" else ((220,244,248),(5,61,123))
    return "#"+"".join(f"{round(a+t*(b-a)):02x}" for a,b in zip(start,end))


def number(x):
    return format(x,".12g")


def geometry(g,value,x,y):
    kind = g["channel"]
    lo,hi = g["domain"]
    t = (value-lo)/(hi-lo)
    if kind=="area":
        return "circle",dict(cx=number(x+23),cy=number(y),r=number(9*math.sqrt(t)),fill="#006697")
    if kind=="length":
        zero = x + 46*(-lo/(hi-lo))
        end = x + 46*t
        return "rect",dict(x=number(min(zero,end)),y=number(y-4),width=number(46*(abs(value)/(hi-lo))),
                           height="8",fill="#a63e12" if value<0 else "#24394f")
    return "rect",dict(x=number(x+5),y=number(y-6),width="36",height="12",fill=pigment(kind,t))


def glyph(parent,g,value,x,y,sid):
    kind=g["channel"]
    if kind=="length":
        svg(parent,"rect",x=x,y=y-4,width=46,height=8,fill="#dce4e9")
        lo,hi=g["domain"]
        z=x+46*(-lo/(hi-lo))
        svg(parent,"line",x1=z,x2=z,y1=y-6,y2=y+6,stroke="#344050",stroke_width=.85)
    tag,attrs = geometry(g,value,x,y)
    svg(parent,tag,id=sid,**attrs)


def mark(page,node,b,parent):
    gauge=node.get("_gauge")
    if not gauge:
        return
    g,it = gauge["group"],gauge["item"]
    sid="value-"+safe_id(node["id"])
    w=54+text_width(gauge["text"],10)
    x=round(b.center[0]-w/2,2)
    y=round(b.center[1]+(b.h-32)/2-1,2)
    obj=svg(parent,"g",id=sid,data_field=g["id"],data_source_ref=source_attrs(it))
    svg(obj,"rect",x=x-4,y=y-10,width=w+8,height=20,rx=4,fill="#ffffff")
    glyph(obj,g,it["value"],x,y,sid+"-mark")
    svg(obj,"text",gauge["text"],id=sid+"-label",x=x+50,y=y+3.2,font_size=9.5,font_weight=600,fill="#142f41")
    page.record("measurement",node["id"],sid,it,field=g["id"],value=it["value"],unit=g["unit"],
                category=it["label"],error=it.get("error"),channel=g["channel"],domain=g["domain"])


def draw_keys(page):
    groups=page.spec.get("encodings",[])
    for i,g in enumerate(groups):
        sid="key-"+safe_id(g["id"])
        title=f"{g['title']} ({g['unit']})"
        total=page.width
        w=(total*.62)/3
        if text_width(title,11)>total*.38-55:
            raise ValueError(f"{g['id']}: shorten the measurement name")
        y=page.height-34-36*(len(groups)-i-1)
        parent=svg(page.layer["legend"],"g",id=sid,data_channel=g["channel"])
        svg(parent,"rect",x=26,y=y-16,width=total-52,height=32,rx=5,fill="#f1f5f9")
        svg(parent,"text",title,id=sid+"-title",x=39,y=y+3,font_size=10.5,font_weight=700,fill="#142f41")
        lo,hi=g["domain"]
        middle=0 if lo<0<hi and g["channel"]=="length" else lo+(hi-lo)/2
        for j,val in enumerate([lo,middle,hi]):
            x=round(total*.38+w*j,2)
            glyph(parent,g,val,x,y,sid+"-"+str(j))
            if text_width(number(val),10)>w-85:
                raise ValueError(f"{g['id']}: convert units to fit the legend")
            svg(parent,"text",number(val),id=sid+"-tick"+str(j),x=x+52,y=y+3,font_size=10,fill="#142f41")
        page.record("quantitative_key",g["id"],sid,g,domain=g["domain"],unit=g["unit"],
                    channel=g["channel"],targets=g["targets"])


def verify(page,actual):
    """Rebuild the expected marks from the source and check the editable representation."""
    if not page.spec.get("encodings"):
        return
    def index(root):
        result={}
        for obj in root.iter():
            name=obj.get("id","")
            if name.startswith(("value-","key-")):
                if name in result:
                    raise ValueError(f"Duplicate quantitative ID {name}")
                result[name]=obj
        return result
    expected=index(page.root)
    found=index(actual)
    if not expected or expected.keys()!=found.keys():
        raise ValueError("Missing or extra measured objects")
    for name,ref in expected.items():
        node=found[name]
        if ref.tag!=node.tag or (ref.text or "").strip()!=(node.text or "").strip():
            raise ValueError(f"{name}: measurement text or mark changed")
        for key in ("x","y","height","width","cx","cy","r","fill","data-field","transform","visibility","display","opacity"):
            if ref.get(key)!=node.get(key):
                raise ValueError(f"{name}: {key} differs from source-bound rendering")
