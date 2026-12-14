"""Apply audited edits to the existing SVG XML tree."""
from __future__ import annotations
import argparse
from copy import deepcopy
import math
import os
import re

from xml.etree import ElementTree as StdXML
from lxml import etree as ET
from ga_common import FONT, VERSION, fmt, local, read_json, report, save, source_attrs

NUMBERS=re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

for prefix, uri in (
    ("inkscape","http://www.inkscape.org/namespaces/inkscape"),
    ("sodipodi","http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"),
    ("cc","http://creativecommons.org/ns#"),
    ("dc","http://purl.org/dc/elements/1.1/"),
    ("rdf","http://www.w3.org/1999/02/22-rdf-syntax-ns#"),
    ("xlink","http://www.w3.org/1999/xlink"),
):
    StdXML.register_namespace(prefix,uri)


def parse_svg(path):
    doc=ET.parse(str(path),ET.XMLParser(resolve_entities=False,no_network=True,strip_cdata=False,remove_blank_text=False))
    if name(doc.getroot())!="svg":
        raise ValueError("Input XML root is not SVG")
    return doc


def name(node):
    return local(node.tag) if isinstance(node.tag,str) else ""


def element(parent, tag, **attrs):
    namespace=ET.QName(parent).namespace
    key=f"{{{namespace}}}{tag}" if namespace else tag
    return ET.SubElement(parent,key,{k.replace("_","-"):str(v) for k,v in attrs.items() if v is not None})


def find(scope, key):
    return next((x for x in scope.iter() if key and x.get("id")==key),None)


def descendant(scope, *tags):
    return next((node for node in scope.iter() if name(node) in tags),None)


from svg_integrity import (visible as read_text, rewrite as rewrite_text, flip,
                           snapshot, check, summary_delta, sha256, Path)


class Editor:
    def __init__(self,root,extended=False):
        self.tree=root
        self.modified=set()
        self.extended=extended

    def target(self,key,scope=None):
        node=find(self.tree if scope is None else scope,key)
        if node is None:
            raise ValueError(f"Element '{key}' not found.")
        return node

    def layer(self,key):
        parent=find(self.tree,key)
        return parent if parent is not None else element(self.tree,"g",id=key,data_layer=key.replace("layer-",""))

    def unique(self,*ids):
        if self.extended and any(find(self.tree,x) is not None for x in ids):
            raise ValueError(f"ID already exists: {ids[0]}")

    def update_text(self,op,index):
        key=str(op.get("target_id") or "")
        target=find(self.tree,key)
        leaf=target if target is not None and name(target)=="tspan" else descendant(target,"text") if target is not None else None
        if leaf is None and key:
            leaf=find(self.tree,f"{key}-label")
        if leaf is None or name(leaf) not in ("text","tspan"):
            raise ValueError(f"Text target '{key}' not found.")
        before=read_text(leaf)
        rewrite_text(leaf,op["new_text"])
        return leaf.get("id") or key,before,read_text(leaf)

    def replace_text(self,op,index):
        term=str(op.get("find",""))
        replace=str(op.get("replace",""))
        regex=re.compile(term) if op.get("regex") else None
        changes=[]
        if not term:
            raise ValueError("Empty text search")
        scope=self.target(op["target_id"]) if op.get("target_id") else self.tree
        for node in scope.iter():
            if name(node)!="text" and not (node is scope and name(node)=="tspan"):
                continue
            current=read_text(node)
            updated=regex.sub(replace,current) if regex else current.replace(term,replace)
            if current!=updated:
                rewrite_text(node,updated)
                changes.append(dict(id=node.get("id"),before=current,after=updated))
        if not changes:
            raise ValueError(f"No <text> matched find={term!r}.")
        self.modified.update(x["id"] for x in changes if x["id"])
        return None,[x["before"] for x in changes],[x["after"] for x in changes]

    def update_style(self,op,index):
        node=self.target(op.get("target_id"))
        data=op.get("style") or {}
        if "style" in node.attrib:
            styles={}
            for part in node.get("style").split(";"):
                if ":" in part:
                    key, value=part.split(":",1)
                    styles[key.strip()]=value.strip()
            before={k:styles.get(k) for k in data}
            styles.update({key:str(value) for key,value in data.items()})
            node.set("style","; ".join(f"{k}: {v}" for k,v in styles.items()))
            return node.get("id"),before,data
        before={key:node.get(key) for key in data}
        for key,value in data.items():
            node.set(key,str(value))
        return node.get("id"),before,data

    def update_attr(self,op,index):
        node=self.target(op.get("target_id"))
        def qualified(key):
            if ":" in key and not key.startswith("{"):
                prefix, attr=key.split(":",1)
                if prefix=="xml":
                    return "{http://www.w3.org/XML/1998/namespace}"+attr
                if prefix not in node.nsmap:
                    raise ValueError(f"Unbound namespace prefix {prefix!r}")
                return "{"+node.nsmap[prefix]+"}"+attr
            return key
        data={key:(qualified(key),value) for key,value in (op.get("attrs") or {}).items()}
        original_id=node.get("id")
        if "id" in data and data["id"][1] and data["id"][1]!=original_id:
            self.unique(str(data["id"][1]))
        before={key:node.get(qualified_key) for key,(qualified_key,_) in data.items()}
        for k,v in data.values():
            if v is None:
                node.attrib.pop(k,None)
            else:
                node.set(k,str(v))
        return original_id,before,{key:node.get(k) for key,(k,_) in data.items()}

    def add_node(self,op,i):
        key=op.get("id") or f"node-added-{i+1}"
        self.unique(key,key+"-label")
        x,y,w,h=[float(op.get(field,default)) for field,default in (("x",60),("y",60),("width",148),("height",48))]
        if self.extended and min(w,h)<=0:
            raise ValueError("Node dimensions must be positive")
        g=element(self.layer(op.get("layer_id","layer-nodes")),"g",id=key,data_entity_id=key,
                  data_entity_type=op.get("entity_type") if self.extended else None,data_source_ref=source_attrs(op))
        element(g,"rect",x=x,y=y,width=w,height=h,rx=8,ry=8,fill=op.get("fill","#E0F2FE"),
                stroke=op.get("stroke","#0072B2"),stroke_width=1.6)
        element(g,"text",id=key+"-label",x=round(x+w/2,1),y=round(y+h/2+4,1),text_anchor="middle",font_family=FONT,
                font_size=op.get("font_size",11.4),font_weight=700,fill="#0F172A").text=str(op.get("label",key))
        return key,None,dict(id=key,label=str(op.get("label",key)),x=x,y=y)

    def add_edge(self,op,i):
        key=op.get("id") or f"edge-added-{i+1}"
        self.unique(key,key+"-path",key+"-marker-end")
        x1,y1,x2,y2=[float(op.get(k,v)) for k,v in (("x1",50),("y1",50),("x2",180),("y2",50))]
        rt=str(op.get("relation_type") or op.get("flow_type") or "causal").lower()
        is_negative=rt in {"inhibits","suppresses","feedback_negative"}
        color=op.get("stroke") or ("#D55E00" if is_negative else "#0072B2")
        group=element(self.layer(op.get("layer_id","layer-edges")),"g",id=key,data_relation_type=rt,
                      data_source_ref=source_attrs(op))
        if self.extended:
            for field in ("source","target"):
                if op.get(field) is not None:
                    group.set("data-"+field,str(op[field]))
        length=math.hypot(x2-x1,y2-y1) or 1
        dx,dy=(x2-x1)/length,(y2-y1)/length
        gap=2.5 if is_negative else 8
        d=f"M {x1} {y1} L {round(x2-dx*gap,1)} {round(y2-dy*gap,1)}"
        element(group,"path",id=key+"-path",d=d,fill="none",stroke=color,stroke_width=op.get("stroke_width",2.0))
        self.edge_tip(group,key+"-marker-end",(x2,y2),(dx,dy),color,is_negative)
        if self.extended and op.get("label"):
            element(group,"text",id=key+"-label",x=(x1+x2)/2,y=(y1+y2)/2-5,font_size=9,
                    fill="#1E293B",text_anchor="middle").text=str(op["label"])
        return key,None,dict(id=key,relation_type=rt)

    @staticmethod
    def edge_tip(group,marker_id,tip,direction,color,negative):
        x,y=tip
        dx,dy=direction
        if negative:
            element(group,"line",id=marker_id,x1=round(x-dy*7.2,1),y1=round(y+dx*7.2,1),
                    x2=round(x+dy*7.2,1),y2=round(y-dx*7.2,1),stroke=color,stroke_width=2.6,
                    stroke_linecap="round")
            return
        corners=[(x,y),(x-10*dx-4.4*dy,y-10*dy+4.4*dx),(x-10*dx+4.4*dy,y-10*dy-4.4*dx)]
        points=f"{x},{y} "+" ".join(f"{round(a,1)},{round(b,1)}" for a,b in corners[1:])
        element(group,"polygon",id=marker_id,points=points,fill=color)

    def flip_edge_polarity(self,op,index):
        return flip(self,op,index)

    def add_annotation(self,op,i):
        key=op.get("id") or f"ann-added-{i+1}"
        self.unique(key)
        g=self.layer(op.get("layer_id","layer-annotations"))
        element(g,"text",id=key,x=op.get("x",34),y=op.get("y",24),font_family=FONT,
                font_size=op.get("font_size",9.5),fill=op.get("fill","#334155"),
                data_source_ref=source_attrs(op)).text=str(op.get("text",""))
        return key,None,dict(id=key,text=str(op.get("text","")))

    def update_scale_bar(self,op,index):
        if find(self.tree,"scale-bar-label") is None:
            raise ValueError("scale-bar-label not found.")
        term=self.update_text(dict(target_id="scale-bar-label",new_text=op["new_label"]),index)
        if self.extended and "width_px" in op:
            horizontal=self.target("scale-bar-line")
            old=float(horizontal.get("x2"))
            new=float(horizontal.get("x1"))+float(op["width_px"])
            for member in horizontal.getparent():
                if member is not horizontal and name(member)=="line" and float(member.get("x1"))==old:
                    member.set("x1",fmt(new))
                    member.set("x2",fmt(new))
            horizontal.set("x2",fmt(new))
            self.target("scale-bar-label").set("x",fmt((new+float(horizontal.get("x1")))/2))
        return term

    def sync_legend(self,op,index):
        layer=find(self.tree,op.get("layer_id","layer-legend"))
        if layer is None:
            raise ValueError("layer-legend not found.")
        before,after=[],[]
        for update in op.get("items") or []:
            group=find(layer,update.get("target_id"))
            if group is None:
                for member in layer:
                    item=descendant(member,"text")
                    if item is not None and read_text(item)==update.get("match_label"):
                        group=member
                        break
            if group is None:
                raise ValueError("Legend item not found")
            text=descendant(group,"text")
            if text is None and "new_label" in update:
                raise ValueError("Legend entry has no text element")
            swatch=descendant(group,"rect","line","circle")
            def record():
                return dict(id=group.get("id"),label=read_text(text) if text is not None else None)
            before.append(record())
            if text is not None and "new_label" in update:
                rewrite_text(text,update["new_label"])
            if swatch is not None:
                for key in ("fill","stroke"):
                    if key in update:
                        swatch.set(key,str(update[key]))
            after.append(record())
            if group.get("id"):
                self.modified.add(group.get("id"))
        return None,before,after

    def translate_element(self,op,index):
        node=self.target(op.get("target_id"))
        previous=node.get("transform","")
        dx,dy=float(op.get("dx",0)),float(op.get("dy",0))
        current=(previous+f" translate({dx},{dy})").strip()
        node.set("transform",current)
        return node.get("id"),previous,current

    def remove_element(self,op,index):
        key=op.get("target_id")
        node=find(self.tree,key)
        if node is None or node.getparent() is None:
            raise ValueError(f"Cannot remove '{key}'.")
        xml=StdXML.fromstring(ET.tostring(node,with_tail=False))
        xml.tail=node.tail
        before=StdXML.tostring(xml,encoding="unicode")[:400]
        node.getparent().remove(node)
        return key,before,None

    def update_viewbox(self,op,index):
        keys=("viewBox","width","height")
        before={k:self.tree.get(k) for k in keys}
        updates={k:op[k] for k in keys if op.get(k)}
        if self.extended and "viewBox" in updates:
            values=NUMBERS.findall(str(updates["viewBox"]))
            if len(values)!=4 or min(map(float,values[2:]))<=0:
                raise ValueError("viewBox needs four coordinates and positive dimensions")
        for k,v in updates.items():
            self.tree.set(k," ".join(map(str,v)) if isinstance(v,list) else str(v))
        return "svg-root",before,{k:self.tree.get(k) for k in keys}


ACTIONS={name for name in ("update_text","replace_text","update_style","update_attr","add_node","add_edge",
                          "flip_edge_polarity","add_annotation","update_scale_bar","sync_legend",
                          "translate_element","remove_element","update_viewbox")}


def identifiers(root):
    return {n.get("id") for n in root.iter() if n.get("id")}


def main():
    p=argparse.ArgumentParser(description="Apply source-preserving edits to a Graphical Abstract SVG.")
    for arg in ("input-svg","ops","out-svg","out-changelog"):
        p.add_argument("--"+arg,required=True)
    a=p.parse_args()
    if len({Path(x).resolve() for x in (a.input_svg,a.out_svg,a.out_changelog,a.ops)})!=4:
        raise ValueError("Use different input, operations, SVG output and log files")
    document=parse_svg(a.input_svg)
    source_hash=sha256(Path(a.input_svg).read_bytes()).hexdigest()
    baseline=document.getroot()
    data=read_json(a.ops)
    ops=data if isinstance(data,list) else data.get("operations",[])
    if not isinstance(ops,list):
        raise ValueError("Operations must be an array")
    protected=data.get("protected_ids",[]) if isinstance(data,dict) else []
    if not isinstance(protected,list):
        raise ValueError("protected_ids must be an array")
    original=identifiers(document.getroot())
    modified,added,removed=set(),set(),set()
    records=[]
    for i, op in enumerate(ops):
        action=str(op.get("op") or op.get("action") or "").strip().lower()
        record=dict(index=i,op=action,status="applied",reason=op.get("reason",""))
        try:
            if action not in ACTIONS:
                raise ValueError(f"Unsupported op '{action}'.")
            # Stage an individual edit so an invalid operation leaves its input intact.
            old=snapshot(document.getroot(),protected)
            if op.get("target_id") and old[0][op["target_id"]]>1:
                raise ValueError("Ambiguous duplicate target ID")
            candidate=deepcopy(document)
            new_editor=Editor(candidate.getroot())
            values=getattr(new_editor,action)(op,i)
            check(old,snapshot(candidate.getroot(),protected))
            record["changes"]=summary_delta(document.getroot(),candidate.getroot())
            document=candidate
            key,before,after=values
            if action=="update_style":
                record["before"]=before
            modified.update(new_editor.modified)
            if key is not None:
                record["target_id"]=key
                if action.startswith("add_"):
                    added.add(key)
                elif action=="remove_element":
                    removed.add(key)
                elif action!="update_viewbox":
                    modified.add(key)
            record.update(before=before,after=after)
            if action=="replace_text":
                record["matched_count"]=len(after)
        except (ValueError,TypeError,KeyError,re.error) as exc:
            record.update(status="failed",error=str(exc))
        records.append(record)
    preserved=(original & identifiers(document.getroot())) - modified
    modified,added,removed=sorted(modified),sorted(added),sorted(removed)
    count=sum(r["status"]=="applied" for r in records)
    summary=dict(total_operations=len(ops),applied=count,failed=len(ops)-count,preserved_id_count=len(preserved),
                 modified_id_count=len(modified),added_id_count=len(added),removed_id_count=len(removed))
    rendered=ET.tostring(document,encoding="utf-8",xml_declaration=True)
    if sha256(Path(a.input_svg).read_bytes()).hexdigest()!=source_hash:
        raise ValueError("Original SVG changed during edit")
    save(a.out_svg,rendered)
    final=summary_delta(baseline,document.getroot())
    summary.update(preserved_id_count=final["preserved_subtree_count"],added_id_count=len(final["added_ids"]),
                   removed_id_count=len(final["removed_ids"]),modified_id_count=len(final["changed_subtrees"]))
    report(dict(schema_version=VERSION,source_preserving=True,status="partial" if summary["failed"] else "completed",
                summary=summary,modified_ids=final["changed_subtrees"],operations=records,**final,
                input_svg=a.input_svg,output_svg=a.out_svg,protected_ids=protected,
                source_sha256=source_hash,output_sha256=sha256(rendered).hexdigest()),a.out_changelog)
    print(report(summary))
    return int(summary["failed"] > 0)


if __name__=="__main__":
    raise SystemExit(main())
