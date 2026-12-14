"""Inventory and replay narrowly scoped UTF-8 SVG edits without serializing the source tree."""
import argparse
import json
from pathlib import Path
import re
from xml.parsers import expat
from xml.sax.saxutils import escape

import chart_tool as c
from chart_tool import require
from validate_artifacts import check_report

SVG = "http://www.w3.org/2000/svg"
ATTR = re.compile(rb"""([^\s=<>/]+)\s*=\s*(["'])(.*?)\2""",re.S)
INK = re.compile(r"#[0-9a-fA-F]{6}\Z")


def index(raw):
    raw.decode("utf-8-sig")
    require(not re.search(rb"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|\x00",raw,re.I), "unsupported XML directives")
    require(not re.search(rb"@import|url\s*\(\s*(?!#)",raw,re.I),"review external or complex CSS resources")
    parser = expat.ParserCreate(namespace_separator="|")
    nodes, stack, ids = {}, [], set()

    def declaration(version,encoding,standalone):
        require(not encoding or encoding.lower() in ("utf-8","utf8"),"require UTF-8")

    def start(name,attrs):
        ns,_,tag = name.rpartition("|")
        require(ns in ("",SVG) or any(p["tag"]=="metadata" for p in stack),"foreign namespace")
        require(tag not in ("script","foreignObject","animate","animateMotion","animateTransform","set","discard"),
                f"unsupported active content: {tag}")
        for key,value in attrs.items():
            key = key.split("|")[-1].lower()
            require(not key.startswith("on") and key!="base","active or base URI attribute")
            if key in ("href","src"):
                require(value.startswith("#") or re.fullmatch(r"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=\s]+",value),
                        "external reference")
        if stack:
            parent = stack[-1]
            parent["children"] += 1
            path = parent["path"]+"/"+str(parent["children"])
        else:
            require(tag=="svg","not SVG")
            path = "1"
        uid = attrs.get("id")
        if uid is not None:
            require(uid and uid not in ids,"blank or duplicate id")
            ids.add(uid)
        offset = parser.CurrentByteIndex
        opener = re.compile(rb"""(?:[^>"']|"[^"]*"|'[^']*')*>""").match(raw,offset)
        require(opener is not None,"unreadable opening tag")
        item = dict(tag=tag,path=path,id=uid,attrs=attrs,children=0,start=offset,
                    body=opener.end(),text="",protected=any(x["tag"] in
                    {"defs","symbol","mask","pattern","clipPath","marker","metadata"} for x in stack))
        stack.append(item)
        nodes[path] = item

    def end(name):
        stack.pop()["stop"] = parser.CurrentByteIndex

    def text(value):
        if stack and stack[-1]["tag"] in ("text","tspan","style"):
            stack[-1]["text"] += value

    parser.XmlDeclHandler = declaration
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    parser.Parse(raw,True)
    for item in nodes.values():
        for value in [item["text"],*item["attrs"].values()]:
            require(not re.search(r"@import|url\s*\(\s*(?!#)",value,re.I),"review CSS reference")
    return nodes


def inventory(raw):
    nodes = index(raw)
    def describe(n):
        return dict(path=n["path"],id=n["id"],tag=n["tag"],text=n["text"][:160],
                    attrs={k:v for k,v in n["attrs"].items() if k in
                           ("x","y","fill","stroke","font-size","class","transform","style")})
    return dict(source_sha256=c.sha256_bytes(raw),canvas={k:nodes["1"]["attrs"].get(k) for k in
                ("width","height","viewBox")},objects=[describe(n) for n in nodes.values() if n["tag"] in
                ("text","tspan","g","rect","line","path","circle","ellipse","polygon","polyline","use","image")])


def patch(raw,request):
    nodes = index(raw)
    ids = {n["id"]:n for n in nodes.values() if n["id"]}
    require(set(request)=={"source_sha256","edits"} and request["source_sha256"]==c.sha256_bytes(raw),
            "source version mismatch or invalid request")
    edits = request["edits"]
    require(isinstance(edits,list) and edits,"provide a nonempty edits array")
    referenced = {v[1:] for n in nodes.values() for k,v in n["attrs"].items()
                  if k.split("|")[-1]=="href" and v.startswith("#")}
    spans, changes = [], []
    for e in edits:
        selector = "id" if "id" in e else "path"
        require(set(e)=={selector,"field","before","after","reason","source"} and
                all(c.is_text(v) for v in e.values()), "each edit needs one locator, field, before, after, reason and source")
        obj = (ids if selector=="id" else nodes).get(e[selector])
        require(obj and not obj["protected"],"target missing or a shared definition")
        path = obj["path"]
        while path:
            require(nodes[path]["id"] not in referenced,"target or ancestor referenced elsewhere; review all instances")
            path = path.rpartition("/")[0]
        tag,field = obj["tag"],e["field"]
        before,after = e["before"],e["after"]
        require(before!=after and not re.search(r"[\x00-\x1f]",after),"empty change or control characters")
        if field=="text":
            left,right = obj["body"],obj["stop"]
            require(tag in ("text","tspan") and obj["children"]==0 and left<right and b"<" not in raw[left:right],
                    "choose a single simple text or tspan leaf")
            require(obj["text"]==before,"stale text")
            value = escape(after).encode("utf-8")
        else:
            require(tag in ("rect","circle","ellipse","path","line","polygon","polyline","text","tspan")
                    and obj["children"]==0 and field in ("fill","stroke","font-size","stroke-width"),"unsupported attribute")
            require(obj["attrs"].get(field)==before,"missing or stale presentation attribute")
            require(not obj["attrs"].get("style") and not obj["attrs"].get("class") and
                    not any(n["tag"]=="style" for n in nodes.values()),"resolve CSS cascade manually")
            if field in ("fill","stroke"):
                require(INK.fullmatch(after),"use #RRGGBB")
            else:
                require(re.fullmatch(r"\d+(?:\.\d+)?",after) and 0<float(after)<10000,"use positive user units")
            tokens = [m for m in ATTR.finditer(raw,obj["start"],obj["body"]) if m[1]==field.encode()]
            require(len(tokens)==1,"cannot isolate attribute")
            left,right = tokens[0].span(3)
            value = after.encode()
        spans.append((left,right,value))
        changes.append(dict(e,element_id=obj["id"],object_path=obj["path"],operation="update",
                            source_locators=[dict(source_id="original",locator=obj["path"]),
                                             dict(source_id="instruction",locator=e["source"])],
                            confirmation="required"))
    parts,offset = [],0
    for left,right,value in sorted(spans):
        require(offset<=left<right,"duplicate or overlapping edits")
        parts.extend((raw[offset:left],value))
        offset = right
    final = b"".join(parts+[raw[offset:]])
    after_nodes = index(final)
    for change in changes:
        n = after_nodes[change["object_path"]]
        actual = n["text"] if change["field"]=="text" else n["attrs"][change["field"]]
        require(actual==change["after"],"edited literal did not survive XML parsing")
    return final,dict(source_sha256=c.sha256_bytes(raw),output_sha256=c.sha256_bytes(final),
                      canvas_changed=False,changes=changes,objects=len(nodes),
                      review="Inspect rendering, protected regions, shared uses and scientific meaning before delivery.")


def run(source,request,out,verify=False,renderer="auto"):
    raw = source.read_bytes()
    spec = c.load_json(request)
    content,log = patch(raw,spec)
    svg = out/"figure.svg"
    if not verify:
        require(not out.exists() or not any(out.iterdir()),"use a fresh directory for each version")
        out.mkdir(parents=True,exist_ok=True)
        c.atomic_json(out/"request.json",spec)
        c.atomic_bytes(svg,content)
        c.atomic_json(out/"change_log.json",log)
        c.export_svg(svg,"png,pdf",renderer,out,out/"export_checks.json")
    require(source.read_bytes()==raw and svg.read_bytes()==content,"outside change or different original")
    require(c.load_json(out/"request.json")==spec and c.load_json(out/"change_log.json")==log,"log or request changed")
    files = {kind:out/("figure."+kind) for kind in ("png","pdf")}
    root,_,_ = c.parse_svg(content)
    errors = check_report(out/"export_checks.json",svg,root,files,
                          dict(png=c.png_audit(files["png"]),pdf=c.pdf_audit(files["pdf"])))
    require(not errors,str(errors))
    return dict(changed_fields=len(log["changes"]),byte_replay=True,review=log["review"])


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("request",type=Path,nargs="?")
    p.add_argument("out",type=Path,nargs="?")
    p.add_argument("--check",action="store_true")
    p.add_argument("--renderer",default="auto",choices=("auto",*c.RENDERERS))
    a = p.parse_args()
    try:
        if not a.request and not a.out and not a.check:
            answer = inventory(a.source.read_bytes())
        elif a.request and a.out:
            answer = run(a.source,a.request,a.out,a.check,a.renderer)
        else:
            p.error("supply source alone for inventory, or source request out")
        print(json.dumps(answer,ensure_ascii=False))
    except (ValueError,KeyError,OSError,TypeError,expat.ExpatError,AttributeError,IndexError) as error:
        p.exit(2,f"partial: {error}\n")
