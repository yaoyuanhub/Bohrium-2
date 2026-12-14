"""Compose SVGs in a shared physical canvas with independent identifiers."""
import argparse
import html
import math
from pathlib import Path
import re

from edit_ga_svg import parse_svg
from ga_common import PRESETS, SVG, VERSION, report, viewbox

FONT = "Arial, Helvetica, 'Liberation Sans', 'DejaVu Sans', 'Noto Sans CJK SC', sans-serif"

def panel_dimensions(root):
    if root.get("viewBox"):
        try:
            return viewbox(root)
        except ValueError:
            pass
    sizes=[]
    for key,default in (("width",800),("height",600)):
        match=re.search(r"[-+]?(?:\d*\.\d+|\d+)",root.get(key,""))
        value=float(match[0]) if match else default
        if value<=0:
            raise ValueError(f"Invalid panel {key}: {value}")
        sizes.append(value)
    return (0,0,*sizes)


def compose(items, cols, width_mm, title=""):
    roots=[parse_svg(path).getroot() for _,path in items]
    box=[panel_dimensions(root) for root in roots]
    cols=max(1,min(cols,len(items)))
    margin,gap,cell,tag=28.0,28.0,560.0,24.0
    head=44 if title else 8
    rows=math.ceil(len(items)/cols)
    widths=[cell*h/w for _,_,w,h in box]
    heights=[round(max(widths[i:i+cols])+tag,1) for i in range(0,len(items),cols)]
    w=2*margin+cols*cell+(cols-1)*gap
    h=round(2*margin+head+sum(heights)+(rows-1)*gap,1)
    physical_height=round(width_mm*(h/w),1)
    panels=[]
    for i,(label,path) in enumerate(items):
        row,col=divmod(i,cols)
        x,y=margin+col*(cell+gap),margin+head+sum(heights[:row])+row*gap
        pid="panel-"+(re.sub(r"[^A-Za-z0-9]+","_",label) or str(i+1))
        panels.append(dict(panel_label=label,panel_id=pid,source_svg=path,
                           placement=dict(x=x,y=round(y+tag,1),width=cell,height=round(widths[i],1))))
    return dict(schema_version=VERSION,width_mm=width_mm,height_mm=physical_height,viewBox=[0,0,w,h],
                    cols=cols,rows=rows,panels=panels)


def panel_fragment(path,prefix):
    raw=Path(path).read_text(encoding="utf-8")
    ids=set(re.findall(r'\bid="([^"]+)"',raw))
    start=re.search(r"<svg\b[^>]*>",raw,re.S)
    stop=raw.rfind("</svg>")
    fragment=raw[start.end():stop] if start is not None and stop>=start.end() else raw.strip()
    pattern=r'(?P<attr>\b(?:id="|href="#))(?P<id>[^"]+)"|url\(#(?P<url>[^)]+)\)'
    def qualify(match):
        key=match["id"] or match["url"]
        if key not in ids:
            return match[0]
        qualified=f"{prefix}_{key}"
        return f'url(#{qualified})' if match["url"] else f'{match["attr"]}{qualified}"'
    fragment=re.sub(pattern,qualify,fragment)
    return re.sub(r'<text\b(?=[^>]*\bid="[^"]*figure-panel-label")[^>]*>.*?</text>\s*',"",fragment,flags=re.S)


def serialize_panels(manifest,title):
    def quote(value):
        return html.escape(str(value),quote=True).replace("&#x27;","&apos;")
    def tag(name,attributes):
        return "<"+name+" "+" ".join(f'{key}="{quote(val)}"' for key,val in attributes.items())+">"
    def text_line(key,x,y,value,center=False):
        attrs=dict(id=key,x=x,y=y)
        if center:
            attrs["text-anchor"]="middle"
        attrs.update({"font-family":FONT,"font-size":18,"font-weight":700,"fill":"#0F172A"})
        return "    "+tag("text",attrs)+quote(value)+"</text>"
    _,_,width,height=manifest["viewBox"]
    attrs={"xmlns":SVG,"xmlns:xlink":"http://www.w3.org/1999/xlink","width":f"{manifest['width_mm']}mm",
           "height":f"{manifest['height_mm']}mm","viewBox":f"0 0 {width} {height}","version":"1.1"}
    output=['<?xml version="1.0" encoding="UTF-8"?>',tag("svg",attrs)]
    output.append('  <g id="layer-background" data-layer="background">')
    background=dict(id="canvas-bg",x=0,y=0,width=width,height=height,fill="#FFFFFF")
    output.extend(["    "+tag("rect",background)[:-1]+"/>","  </g>"])
    if title:
        output.extend(['  <g id="layer-master-title" data-layer="titles-panels">',
                       text_line("master-title",round(width/2,1),48.0,title,True),"  </g>"])
    for index,panel in enumerate(manifest["panels"],1):
        pid,label,path=panel["panel_id"],panel["panel_label"],panel["source_svg"]
        pos=panel["placement"]
        x,y=pos["x"],pos["y"]
        origin_x,origin_y,w,_=panel_dimensions(parse_svg(path).getroot())
        transform=f"translate({x},{y}) scale({pos['width']/w:.6f})"
        if origin_x or origin_y:
            transform+=f" translate({-origin_x},{-origin_y})"
        attrs={"id":pid,"data-layer":"panel","data-panel-label":label,"data-source-ref":path}
        output.extend(["  "+tag("g",attrs),text_line(pid+"-tag",x,round(y-8,1),label),
                       "    "+tag("g",dict(id=pid+"-content",transform=transform)),
                       panel_fragment(path,f"p{index}"),"    </g>","  </g>"])
    return "\n".join([*output,"</svg>",""])


def main():
    p=argparse.ArgumentParser(description="Compose multiple editable SVGs into one multi-panel figure.")
    p.add_argument("--panel",action="append",required=True,help="Panel entry in 'LABEL:PATH' format (e.g. 'a:/app/output/schematic.svg'), repeatable")
    p.add_argument("--cols",type=int,default=2,help="Number of columns (default: 2)")
    p.add_argument("--preset",default="nature_double",help="Journal preset for physical width_mm")
    p.add_argument("--width-mm",type=float,default=0,help="Explicit width in mm (overrides preset)")
    p.add_argument("--title",default="",help="Optional overall figure title")
    p.add_argument("--out-svg",required=True,help="Output combined editable SVG path")
    p.add_argument("--out-manifest",default="",help="Optional manifest JSON output path")
    a=p.parse_args()
    items=[]
    for item in a.panel:
        label,separator,path=item.partition(":")
        if not separator:
            raise ValueError(f"Expected 'LABEL:PATH' format, got: {item}")
        if not Path(path).exists():
            raise FileNotFoundError(f"Panel SVG not found: {Path(path)}")
        items.append((label.strip(),str(Path(path))))
    width=float(a.width_mm if a.width_mm>0 else PRESETS.get(a.preset,(180,))[0])
    manifest=compose(items,a.cols,width,a.title)
    target=Path(a.out_svg)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(serialize_panels(manifest,a.title),encoding="utf-8")
    if a.out_manifest:
        report(manifest,a.out_manifest)
    print(report(dict(status="ok",svg=str(Path(a.out_svg)),**manifest)))


if __name__=="__main__":
    main()
