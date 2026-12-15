"""Probe the default master layouts. Recommendations are advisory."""
import argparse
import zipfile
import xml.etree.ElementTree as ET
from support import geometry, say, short, slot_type, write

HINTS = {
    "title": ("title slide","标题","title"),
    "section": ("section","节"),
    "bullets": ("title and content","标题和内容","title only","仅标题"),
    "bullets+figure": ("two content","两栏","title and content"),
    "two-col": ("two content","两栏"),
    "table": ("title only","仅标题"),
    "figure": ("picture","图片","title only"),
    "blank": ("blank","空白")
}

def theme(filename, report):
    with zipfile.ZipFile(filename) as z:
        key=next(k for k in z.namelist() if "theme" in k and k.endswith(".xml"))
        doc=ET.fromstring(z.read(key))
    for kind in ("majorFont","minorFont"):
        group=doc.find(".//{*}"+kind)
        if group is not None:
            report["theme_fonts"][kind]={}
            for region in ("latin","ea"):
                f=group.find("{*}"+region)
                report["theme_fonts"][kind][region]=f.get("typeface") if f is not None else None
    for i in range(1,7):
        sample=doc.find(".//{*}clrScheme/{*}accent"+str(i))
        if sample is not None:
            color=sample.find("{*}srgbClr")
            report["theme_colors"].append(color.get("val") if color is not None else None)

def probe(template, open_deck):
    try:
        doc=open_deck(template)
        layouts=[]
        for layout in doc.slide_layouts:
            slots=[dict(idx=s.placeholder_format.idx,type=slot_type(s),name=s.name,geom=geometry(s)) for s in layout.placeholders]
            layouts.append(dict(name=layout.name,placeholders=slots))
        result=dict(template=template,ok=True,slide_size=dict(w_in=round(doc.slide_width/914400,3),
                    h_in=round(doc.slide_height/914400,3)),masters=len(doc.slide_masters),
                    layouts=layouts,theme_fonts={},theme_colors=[],recommendation={},warnings=[])
    except Exception as exc:
        return dict(template=template,ok=False,error=short(exc),fallback="academic_default_layouts",warnings=["template_unusable"])
    if not layouts:
        result["warnings"].append("no_layouts")
    if not any(l["placeholders"] for l in layouts):
        result["warnings"].append("no_placeholders")
    for k,seq in HINTS.items():
        result["recommendation"][k]=next((l["name"] for w in seq for l in layouts if w in l["name"].lower()),None)
    try:
        theme(template,result)
    except Exception as exc:
        result["theme_note"]=short(exc)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template")
    parser.add_argument("--out",default="template_report.json")
    arg=parser.parse_args()
    try:
        from pptx import Presentation
    except ImportError as exc:
        say(ok=False,template=arg.template,error=short(exc))
        return 5
    result=probe(arg.template,Presentation)
    write(arg.out,result)
    if result["ok"]:
        say(ok=True,layouts=len(result["layouts"]),fonts=result["theme_fonts"],out=arg.out,warnings=result["warnings"])
    else:
        say(**result)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
