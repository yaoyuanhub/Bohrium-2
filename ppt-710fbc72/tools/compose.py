"""Create an editable slide for every plan entry, appending to any existing template pages."""
import argparse
from pathlib import Path
from support import read, write, say, short, slot_type, words
from measure import preflight

LOOKUP={
 "title":("title slide","标题幻灯片","title","标题"),
 "closing":("title slide","thank","title","标题"),
 "section":("section header","节标题","title","标题"),
 "bullets":("title and content","标题和内容","1 title and content","title only","标题"),
 "bullets+figure":("two content","两栏内容","title and content","title only","标题"),
 "two-col":("two content","两栏内容","two content","title only"),
 "table":("title only","仅标题","title and content","blank"),
 "figure":("title only","仅标题","picture","title and content","blank"),
 "blank":("blank","空白")
}

def layout_for(layouts,key,using):
    seq=list(layouts)
    if not seq:
        raise ValueError("no usable slide layouts")
    if not using:
        return next((x for x in seq if x.name.lower() in ("blank","空白")),seq[6] if len(seq)>6 else seq[-1])
    for word in LOOKUP.get(key,LOOKUP["bullets"]):
        for item in seq:
            if word in item.name.lower():
                return item
    return next((x for x in seq if any(slot_type(s) in ("title","ctrTitle") for s in x.placeholders)),seq[-1])

def dependencies():
    global Presentation, Inches, Pt, RGBColor, Align, Auto, OxmlElement, Image
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN as Align, MSO_AUTO_SIZE as Auto
    from pptx.oxml.xmlchemy import OxmlElement
    from PIL import Image

def create(plan,output,template,report,log):
    log["builder"]="python-pptx"
    doc=None
    if template:
        if Path(template).is_file():
            try:
                doc=Presentation(template)
            except Exception as exc:
                log["warnings"].append(dict(issue="template_unusable",detail=short(exc),fallback="academic_default_layout"))
        else:
            log["warnings"].append(dict(issue="template_not_found",fallback="academic_default_layout"))
    using=doc is not None
    if not using:
        doc=Presentation()
        doc.slide_width=Inches(13.333)
        doc.slide_height=Inches(7.5)
    meta=plan.get("deck_meta",{})
    explicit=not using or bool(meta.get("font_latin") or meta.get("font_ea"))
    log["font_mode"]="explicit" if explicit else "theme_inherit"
    latin=meta.get("font_latin") or "Arial"
    east=meta.get("font_ea") or "Noto Sans CJK SC"
    rgb=RGBColor.from_string
    accent=next((s for s in report.get("theme_colors",[]) if isinstance(s,str) and len(s)==6),None)
    try:
        emphasis=rgb(accent or "2B5BA8")
    except ValueError:
        accent=None
        emphasis=rgb("2B5BA8")
    log["accent_color"]=accent
    ink=rgb("1A1A1A")
    title_color=None if using else rgb("2B3A55")

    for page,row in zip(plan["slides"],log["slides"]):
        layout=row["layout"]
        layout_object=layout_for(doc.slide_layouts,layout,using)
        slide=doc.slides.add_slide(layout_object)
        def candidate(tags):
            return next((s for s in slide.placeholders if slot_type(s) in tags),None)
        top=candidate(("title","ctrTitle"))
        body=candidate(("body","subTitle","objText"))
        indices=[s.placeholder_format.idx for s in (top,body) if s is not None]
        row.update(template_layout=layout_object.name,placeholders_used=indices,inheritance="real" if indices else "standalone")

        def draw(items,box,size,slot=None,color=None,bold=False,italic=False,align=None,wrap=True,individual=False):
            free=slot is None
            shape=slide.shapes.add_textbox(*(Inches(v) for v in box)) if free else slot
            frame=shape.text_frame
            frame.clear()
            if free:
                frame.word_wrap=wrap
                frame.auto_size=Auto.NONE
            for i,v in enumerate(items):
                patch=v if individual and isinstance(v,dict) else {}
                par=frame.add_paragraph() if i else frame.paragraphs[0]
                if free:
                    par.space_after=Pt(6)
                    if align is not None:
                        par.alignment=align
                run=par.add_run()
                run.text=words(v)
                font=run.font
                font.size=Pt(patch.get("size",size))
                if free or bold:
                    font.bold=patch.get("bold",bold)
                if free or italic:
                    font.italic=italic
                tint=patch.get("color",color)
                if tint is not None:
                    font.color.rgb=tint
                if explicit:
                    font.name=latin
                    ea=OxmlElement("a:ea")
                    ea.set("typeface",east)
                    run._r.get_or_add_rPr().append(ea)
            return shape

        if not indices:
            draw([row["no"]],(12.4,7.05,.7,.35),10,color=rgb("808080"),align=Align.RIGHT,wrap=False)
        title=[page.get("title","")]
        ts=page.get("title_size",28)
        bs=page.get("body_size") or 18
        if layout in ("title","closing"):
            draw(title,(1,2.7,11.33,1.3),ts+8,top,title_color,True,align=Align.CENTER)
            sub=page.get("subtitle")
            if sub:
                draw([sub] if isinstance(sub,str) else sub,(1,4,11.33,1.4),16,body,rgb("555555"),align=Align.CENTER)
        elif layout=="section":
            draw(title,(1,3,11.33,1.5),34,top,emphasis,True,align=Align.CENTER)
        else:
            draw(title,(.6,.35,12.13,.9),ts,top,title_color,True)
            fig=page.get("figure") or {}
            path=fig.get("path")
            width=12.13
            if path and Path(path).exists():
                large=layout=="figure"
                x,y,w,h=(1.2,1.35,10.9,5.0) if large else (8.35,1.45,4.35,4.6)
                if not large:
                    width=7.5
                try:
                    with Image.open(path) as im:
                        rw,rh=im.width/96,im.height/96
                        im.load()
                    k=min(w/rw,h/rh)
                    rect=(x+(w-rw*k)/2,y+(h-rh*k)/2,rw*k,rh*k)
                    slide.shapes.add_picture(path,*(Inches(v) for v in rect))
                except Exception as exc:
                    log["warnings"].append(dict(slide=row["no"],issue="figure_embed_failed",detail=short(exc)))
                else:
                    if fig.get("caption"):
                        draw([fig["caption"]],(x,min(y+h+.08,6.9),w,.5),10,color=rgb("555555"),
                             italic=True,align=Align.CENTER if large else None)
            if layout=="table":
                matrix=(page.get("table") or {}).get("rows") or page.get("rows") or []
                if matrix:
                    n=max(map(len,matrix))
                    rect=(.7,1.5,11.9,min(len(matrix)*.5,5.2))
                    table=slide.shapes.add_table(len(matrix),n,*(Inches(v) for v in rect)).table
                    for i,line in enumerate(matrix):
                        for j in range(n):
                            cell=table.cell(i,j)
                            value=line[j] if j<len(line) else ""
                            if not isinstance(value,str):
                                raise TypeError("table cells require text")
                            run=cell.text_frame.paragraphs[0].add_run()
                            run.text=value
                            run.font.bold=(i==0)
                            run.font.size=Pt(page.get("body_size") or 13)
                            run.font.color.rgb=ink
            elif layout=="two-col":
                for j,column in enumerate(page.get("columns",[[],[]])[:2]):
                    strings=[words(v) for v in column]
                    draw([v if v.startswith("• ") else "• "+v for v in strings],
                         (.6+j*6.2,1.45,5.85,5.3),bs,color=ink)
            else:
                bullets=page.get("bullets",[])
                if body is not None and layout!="bullets+figure":
                    draw(["• "+words(v) for v in bullets],None,bs,body)
                else:
                    draw(bullets,(.6,1.45,width,5.3),bs,color=ink,individual=True)
        if page.get("notes"):
            slide.notes_slide.notes_text_frame.text=page["notes"]
    doc.save(output)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("out")
    ap.add_argument("template",nargs="?")
    ap.add_argument("--report")
    ap.add_argument("--log")
    a=ap.parse_args()
    plan=read(a.deck)
    log=dict(template=a.template,warnings=[])
    log["slides"]=preflight(plan["slides"],log["warnings"])
    try:
        dependencies()
    except ImportError as exc:
        from portable import build
        log["builder"]="pptx_minimal(fallback, stdlib-only)"
        for row in log["slides"]:
            row["inheritance"]="standalone_minimal_fallback"
        if a.template and Path(a.template).is_file():
            log["warnings"].append(dict(issue="template_requires_pythonpptx",detail=short(exc),fallback="standalone_minimal_fallback"))
        build(plan,a.out)
    else:
        try:
            report=read(a.report) if a.report else {}
        except (ValueError,OSError):
            report={}
        create(plan,a.out,a.template,report,log)
    output=a.log or str(Path(a.out).with_suffix(".layout_log.json"))
    write(output,log)
    say(out=a.out,log=output,builder=log["builder"],warnings=log["warnings"])

if __name__=="__main__":
    main()
