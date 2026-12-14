"""Safety checks and reversible, local operations for supplied SVGs."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import math
import re
from lxml import etree as ET

URL = re.compile(r"""url\(\s*['"]?#([^\s)'"]+)['"]?\s*\)""")
NUM = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][+-]?\d+)?"


def name(el):
    return ET.QName(el).localname if isinstance(el.tag,str) else ""


def footprint(el):
    return sha256(ET.tostring(el,with_tail=False)).hexdigest()


def ids(root):
    return {n.get("id"):n for n in root.iter() if n.get("id")}


def references(node):
    for attr,v in node.items():
        if ET.QName(attr).localname=="href" and v.startswith("#"):
            yield v[1:]
        if attr in ("aria-labelledby","aria-describedby"):
            yield from v.split()
        yield from URL.findall(v)
    if name(node)=="style":
        yield from URL.findall(node.text or "")


def snapshot(root,protected):
    named=ids(root)
    counts=Counter(n.get("id") for n in root.iter() if n.get("id"))
    unresolved=Counter(ref for n in root.iter() for ref in references(n) if ref not in named)
    locked={}
    queue=list(protected)
    while queue:
        key=queue.pop()
        if key in locked:
            continue
        node=named.get(key)
        if node is None or counts[key]!=1:
            raise ValueError(f"Protected object {key!r} missing or ambiguous")
        parents=[(p.tag,sorted(p.attrib.items())) for p in node.iterancestors()]
        locked[key]=(footprint(node),parents)
        for part in node.iter():
            queue.extend(k for k in references(part) if k in named and k not in locked)
    return counts,unresolved,locked


def check(before,after):
    oc,ob,op=before
    nc,nb,np=after
    dup=[k for k,c in nc.items() if c>max(1,oc[k])]
    if dup:
        raise ValueError(f"New duplicate IDs {dup}")
    if nb-ob:
        raise ValueError(f"New dangling references {sorted(nb-ob)}")
    if op!=np:
        raise ValueError("Protected object, parent style, placement or referenced symbol changed")


def slots(node):
    if node.text is not None:
        yield node,"text"
    for child in node:
        if name(child) in {"tspan","textPath","a"}:
            yield from slots(child)
        if child.tail is not None:
            yield child,"tail"


def visible(node):
    return "".join(getattr(x,k) for x,k in slots(node))


def rewrite(node,text):
    text=str(text)
    tokens=list(slots(node))
    if not tokens:
        node.text=text
        return
    old=visible(node)
    if old==text:
        return
    if len(tokens)==1:
        obj,key=tokens[0]
        setattr(obj,key,text)
        return
    lines=text.splitlines()
    spans=[x for x in node if name(x)=="tspan"]
    if (len(spans)==1 and len(node)==1 and not len(spans[0]) and
            not (node.text or "").strip() and not (spans[0].tail or "").strip() and len(lines)<=1):
        spans[0].text=text
        return
    if len(lines)>1 and len(lines)==len(spans) and all(not len(x) for x in spans) and not (node.text or "").strip() and all(not (x.tail or "").strip() for x in spans):
        for x,s in zip(spans,lines):
            x.text=s
        return
    # One contiguous changed run, entirely inside an existing text or tail slot.
    start=0
    while start<min(len(old),len(text)) and old[start]==text[start]:
        start+=1
    stop,new=len(old),len(text)
    while stop>start and new>start and old[stop-1]==text[new-1]:
        stop-=1
        new-=1
    offset=0
    for obj,key in tokens:
        chunk=getattr(obj,key)
        end=offset+len(chunk)
        if offset<=start<=stop<=end and (start!=stop or start<end or end==len(old)):
            setattr(obj,key,chunk[:start-offset]+text[start:new]+chunk[stop-offset:])
            return
        offset=end
    raise ValueError("Change crosses styled text runs. Target one tspan ID at a time.")


def attr(el,key,value):
    # Presentation attributes lose to inline styles. Keep existing style declarations.
    style=el.get("style","")
    pattern=r"(^|;)(\s*"+re.escape(key)+r"\s*:\s*)[^;]*"
    if re.search(pattern,style):
        el.set("style",re.sub(pattern,lambda m:m[1]+m[2]+value,style))
    if key in el.attrib or not re.search(pattern,style):
        el.set(key,value)


def final_segment(path):
    tag=name(path)
    if tag=="line":
        a,b=[(float(path.get("x"+k,0)),float(path.get("y"+k,0))) for k in ("1","2")]
    elif tag=="polyline":
        values=list(map(float,re.findall(NUM,path.get("points",""))))
        if len(values)<4 or len(values)%2:
            raise ValueError("Polyline has no end segment")
        a,b=values[-4:-2],values[-2:]
    elif tag=="path":
        d=path.get("d","").strip()
        if not re.fullmatch(r"M[-0-9.+,eE\sMLQC]+",d):
            raise ValueError("Inspect custom path geometry. Supported paths use absolute M/L/Q/C.")
        values=list(map(float,re.findall(NUM,d)))
        if len(values)<4 or len(values)%2:
            raise ValueError("Missing path endpoint")
        a,b=values[-4:-2],values[-2:]
    else:
        raise ValueError("No supported shaft for polarity edit")
    dx,dy=b[0]-a[0],b[1]-a[1]
    length=math.hypot(dx,dy)
    if not length:
        raise ValueError("No terminal direction in source geometry")
    return b,(dx/length,dy/length)


def flip(editor,op,index):
    key=op.get("target_id")
    group=editor.target(key)
    rt=str(op.get("new_relation_type") or op.get("new_flow_type") or "inhibits").lower()
    negative=rt in ("inhibits","suppresses","feedback_negative")
    if not negative and rt not in ("activates","causal","leads_to","feedback_positive","stimulates"):
        raise ValueError("A polarity edit needs an activating or suppressing relation")
    color=op.get("stroke")
    shafts=[n for n in group.iter() if name(n) in ("path","line","polyline") and
            not n.get("id","").endswith("-marker-end")]
    if len(shafts)!=1:
        raise ValueError("Target a single edge or its shaft ID")
    shaft=shafts[0]
    inline=re.search(r"(?:^|;)\s*stroke\s*:\s*([^;]+)",shaft.get("style",""))
    color=color or (inline[1].strip() if inline else shaft.get("stroke")) or group.get("stroke") or "#334155"
    parent=shaft.getparent()
    if parent is None:
        raise ValueError("Orphan shaft")
    marker_id=(parent.get("id") if shaft.get("id")==str(parent.get("id"))+"-path" else key)+"-marker-end"
    old=next((n for n in parent if n.get("id")==marker_id),None)
    if old is None and marker_id in ids(editor.tree):
        raise ValueError("Cannot claim a marker owned by another group")
    end,direction=final_segment(shaft)
    prior=shaft.get("marker-end")
    before=dict(relation_type=group.get("data-relation-type"),stroke=shaft.get("stroke"),
                symbol=name(old) if old is not None else prior or shaft.get("style"))
    if old is not None:
        if name(old)=="line":
            end=tuple((float(old.get(p+"1"))+float(old.get(p+"2")))/2 for p in ("x","y"))
        elif name(old)=="polygon":
            end=tuple(map(float,re.findall(NUM,old.get("points",""))[:2]))
        else:
            raise ValueError("Unrecognised existing terminal symbol")
        position=parent.index(old)
        parent.remove(old)
    else:
        position=parent.index(shaft)+1
    group.set("data-relation-type",rt)
    if parent.get("data-relation-type") and parent is not group and marker_id==str(parent.get("id"))+"-marker-end":
        parent.set("data-relation-type",rt)
    attr(shaft,"stroke",color)
    attr(shaft,"marker-end","none")
    editor.edge_tip(parent,marker_id,end,direction,color,negative)
    tip=parent[-1]
    if old is not None:
        for k,v in old.items():
            if k.startswith("data-") or k.startswith("{"):
                tip.set(k,v)
        tip.tail=old.tail
    if shaft.get("transform"):
        tip.set("transform",shaft.get("transform"))
    parent.insert(position,tip)
    # A generated positive connector stops short of the arrow tip. Join its
    # shaft to the replacement cap without moving the recorded end position.
    if negative:
        last,_=final_segment(shaft)
        if math.dist(last,end)>1.5:
            if name(shaft)=="path":
                shaft.set("d",shaft.get("d")+f" L {end[0]:g} {end[1]:g}")
            elif name(shaft)=="line":
                shaft.set("x2",str(end[0]))
                shaft.set("y2",str(end[1]))
            else:
                shaft.set("points",shaft.get("points")+f" {end[0]:g},{end[1]:g}")
    return key,before,dict(relation_type=rt,stroke=color,symbol=name(tip),marker_id=marker_id)


def summary_delta(original,modified):
    a,b=ids(original),ids(modified)
    changed=sorted(k for k in a.keys()&b.keys() if footprint(a[k])!=footprint(b[k]))
    return dict(added_ids=sorted(b.keys()-a.keys()),removed_ids=sorted(a.keys()-b.keys()),
                changed_subtrees=changed,preserved_subtree_count=len(a.keys()&b.keys())-len(changed))


def for_preview(src):
    """Resolve static local end markers in an export-only tree for MuPDF."""
    raw=Path(src).read_bytes()
    if b"marker-end" not in raw and b"font-family" not in raw:
        return None
    from copy import deepcopy
    root=ET.parse(str(src),ET.XMLParser(resolve_entities=False,no_network=True)).getroot()
    by_id=ids(root)
    changed=False
    # MuPDF may lose family names inherited from groups. Propagate simple
    # presentation attributes on the export copy without overriding CSS.
    if not any(name(n)=="style" for n in root.iter()):
        for text in root.iter():
            if name(text)!="text" or text.get("font-family") or "font" in text.get("style",""):
                continue
            for parent in text.iterancestors():
                if "font-family" in parent.get("style",""):
                    break
                if parent.get("font-family"):
                    text.set("font-family",parent.get("font-family"))
                    changed=True
                    break
    for shaft in list(root.iter()):
        if name(shaft) not in ("line","polyline","path"):
            continue
        style=re.search(r"(?:^|;)\s*marker-end\s*:\s*([^;]+)",shaft.get("style",""))
        value=style[1].strip() if style else shaft.get("marker-end","").strip()
        ref=URL.fullmatch(value)
        if ref is None:
            continue
        marker=by_id.get(ref[1])
        if marker is None or name(marker)!="marker":
            raise ValueError(f"Unresolved marker-end {value}")
        (x,y),(dx,dy)=final_segment(shaft)
        rot=marker.get("orient","0")
        angle=math.degrees(math.atan2(dy,dx)) if rot in ("auto","auto-start-reverse") else float(rot.removesuffix('deg'))
        rx,ry=(float(marker.get(k,0)) for k in ("refX","refY"))
        scale=1.
        if marker.get("markerUnits","strokeWidth")=="strokeWidth":
            for ancestor in [shaft,*shaft.iterancestors()]:
                prop=re.search(r"(?:^|;)\s*stroke-width\s*:\s*([^;]+)",ancestor.get("style",""))
                if prop or ancestor.get("stroke-width"):
                    scale=float((prop[1] if prop else ancestor.get("stroke-width")).strip().removesuffix("px"))
                    break
        sx=sy=scale
        if marker.get("viewBox"):
            _,_,w,h=map(float,re.split(r"[,\s]+",marker.get("viewBox").strip()))
            sx*=float(marker.get("markerWidth",3))/w
            sy*=float(marker.get("markerHeight",3))/h
            aspect=marker.get("preserveAspectRatio","xMidYMid meet")
            if aspect!="none":
                sx=sy=(max if "slice" in aspect else min)(sx,sy)
        pose=shaft.get("transform","")+f" translate({x} {y}) rotate({angle}) scale({sx} {sy}) translate({-rx} {-ry})"
        group=ET.Element("{http://www.w3.org/2000/svg}g",transform=pose)
        for k in ("fill","stroke","stroke-width","opacity","style"):
            if marker.get(k) is not None:
                group.set(k,marker.get(k))
        for item in marker:
            clone=deepcopy(item)
            for n in clone.iter():
                if name(n):
                    n.attrib.pop("id",None)
                    for k in ("fill","stroke"):
                        if n.get(k)=="context-stroke":
                            n.set(k,shaft.get("stroke","#000"))
            group.append(clone)
        shaft.addnext(group)
        attr(shaft,"marker-end","none")
        changed=True
    return ET.tostring(root,encoding="utf8") if changed else None

