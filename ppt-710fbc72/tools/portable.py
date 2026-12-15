"""Self-contained, editable OOXML writer. Direct invocation does no preflight."""
import argparse
import os
from pathlib import Path
from xml.etree import ElementTree as X
from zipfile import ZipFile, ZIP_DEFLATED
import tempfile
import struct
from support import read, words, say

O="http://schemas.openxmlformats.org/"
A=O+"drawingml/2006/main"
P=O+"presentationml/2006/main"
R=O+"officeDocument/2006/relationships"
for prefix,uri in (("p",P),("a",A),("r",R)):
    X.register_namespace(prefix,uri)
def el(qname,**attrs):
    pre,local=qname.split(":")
    x=X.Element("{"+{"a":A,"p":P}[pre]+"}"+local)
    for k,v in attrs.items():
        x.set("{"+R+"}id" if k=="rid" else k,str(v))
    return x
def add(parent,tag,**kw):
    y=el(tag,**kw)
    parent.append(y)
    return y
def emu(n):
    return round(n*914400)
def fill(obj,value):
    add(add(obj,"a:solidFill"),"a:srgbClr",val=value.lstrip("#"))
def encode(x):
    return X.tostring(x,encoding="utf-8",xml_declaration=True)
def relations(items):
    x=X.Element("Relationships",xmlns=O+"package/2006/relationships")
    for i,(k,path) in enumerate(items,1):
        X.SubElement(x,"Relationship",Id="rId"+str(i),Type=R+"/"+k,Target=path)
    return x
def common(root):
    group=add(add(root,"p:cSld"),"p:spTree")
    nv=add(group,"p:nvGrpSpPr")
    add(nv,"p:cNvPr",id=1,name="")
    add(nv,"p:cNvGrpSpPr")
    add(nv,"p:nvPr")
    add(group,"p:grpSpPr")
    return group
def transform(obj,rect,frame=False):
    x,y,w,h=map(emu,rect)
    tr=add(obj,"p:xfrm" if frame else "a:xfrm")
    add(tr,"a:off",x=x,y=y)
    add(tr,"a:ext",cx=w,cy=h)
def shape(group,kind,name):
    part=add(group,"p:"+kind)
    nv=add(part,"p:nv"+kind[0].upper()+kind[1:]+"Pr")
    add(nv,"p:cNvPr",id=len(group)-1,name=name)
    props=add(nv,"p:cNv"+kind[0].upper()+kind[1:]+"Pr")
    if kind=="sp":
        props.set("txBox","1")
    return part,add(nv,"p:nvPr")

def paragraph(body,text,pt,meta,color,bold,italic,align,after,bullet):
    p=add(body,"a:p")
    pp=add(p,"a:pPr",algn=align)
    add(add(pp,"a:spcAft"),"a:spcPts",val=round(after*100))
    if bullet:
        add(pp,"a:buChar",char="•")
    else:
        add(pp,"a:buNone")
    run=add(p,"a:r")
    rp=add(run,"a:rPr",lang="zh-CN",altLang="en-US",sz=round(pt*100),b=int(bold),i=int(italic))
    fill(rp,color)
    if meta is not None:
        add(rp,"a:latin",typeface=meta.get("font_latin") or "Arial")
        add(rp,"a:ea",typeface=meta.get("font_ea") or "Noto Sans CJK SC")
    add(run,"a:t").text=str(text)

def box(group,meta,label,rect,items,pt,color="1A1A1A",bold=False,italic=False,align="l",
        vert="t",after=6,bullet=False,wrap=True,placeholder=False):
    s,pr=shape(group,"sp",label)
    if placeholder:
        add(pr,"p:ph",type="body",idx=1)
    props=add(s,"p:spPr")
    transform(props,rect)
    add(add(props,"a:prstGeom",prst="rect"),"a:avLst")
    add(props,"a:noFill")
    b=add(s,"p:txBody")
    prop=add(b,"a:bodyPr",anchor=vert,wrap="square" if wrap else "none",
             lIns=36000,rIns=36000,tIns=18000,bIns=18000)
    add(prop,"a:noAutofit")
    add(b,"a:lstStyle")
    for v in items or [""]:
        style=v if isinstance(v,dict) else {}
        paragraph(b,words(v),style.get("size",pt),meta,style.get("color",color),
                  style.get("bold",bold),italic,align,after,style.get("bullet",bullet))

def table(group,rows,size):
    if not rows or not max(map(len,rows)):
        raise ValueError("cannot build an empty table")
    n=max(map(len,rows))
    frame,_=shape(group,"graphicFrame","Data")
    transform(frame,(.7,1.5,11.9,4.8),True)
    tbl=add(add(add(frame,"a:graphic"),"a:graphicData",uri=O+"drawingml/2006/table"),"a:tbl")
    add(tbl,"a:tblPr",firstRow=1,bandRow=1)
    grid=add(tbl,"a:tblGrid")
    for _ in range(n):
        add(grid,"a:gridCol",w=round(emu(11.9)/n))
    for i,row in enumerate(rows):
        tr=add(tbl,"a:tr",h=380000)
        for j in range(n):
            cell=add(tr,"a:tc")
            body=add(cell,"a:txBody")
            add(body,"a:bodyPr")
            add(body,"a:lstStyle")
            paragraph(body,row[j] if j<len(row) else "",size,None,"1A1A1A",i==0,False,"l",0,False)
            fill(add(cell,"a:tcPr"),"E3EBF6" if not i else "FFFFFF")

def pixels(b):
    if b.startswith(b"\x89PNG\r\n\x1a\n") and len(b)>=24:
        return struct.unpack(">II",b[16:24])
    if b[:2]==b"\xff\xd8":
        i=2
        while i+9<len(b):
            if b[i]!=255:
                break
            code=b[i+1]
            if 192<=code<=195:
                h,w=struct.unpack(">HH",b[i+5:i+9])
                return w,h
            i+=2+int.from_bytes(b[i+2:i+4],"big")
    return 1600,1200

def photo(group,meta,fig,large,data,rid):
    x,y,w,h=(1.2,1.35,10.9,5.1) if large else (8.35,1.45,4.35,4.6)
    iw,ih=pixels(data)
    if min(iw,ih)<=0:
        iw,ih=w,h
    scale=min(w/iw,h/ih)
    width,height=iw*scale,ih*scale
    pic,_=shape(group,"pic","Figure")
    wrapper=add(pic,"p:blipFill")
    add(wrapper,"a:blip").set("{"+R+"}embed",rid)
    add(add(wrapper,"a:stretch"),"a:fillRect")
    sp=add(pic,"p:spPr")
    transform(sp,(x+(w-width)/2,y+(h-height)/2 if large else y,width,height))
    add(add(sp,"a:prstGeom",prst="rect"),"a:avLst")
    if fig.get("caption"):
        rect=(1.2,6.5,10.9,.5) if large else (x,y+h+.08,w,.75)
        box(group,meta,"Caption",rect,[fig["caption"]],11 if large else 10,"555555",italic=True,
            align="ctr" if large else "l",after=0)

def theme():
    root=el("a:theme",name="Academic")
    t=add(root,"a:themeElements")
    colors=add(t,"a:clrScheme",name="Academic")
    names="dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink".split()
    palette="1A1A1A FFFFFF 2B3A55 F2F5F9 2B5BA8 3E7CB1 6AA1C4 8FB8D8 B3CFE5 D7E6F2 2B5BA8 6AA1C4".split()
    for name,val in zip(names,palette):
        add(add(colors,"a:"+name),"a:srgbClr",val=val)
    fonts=add(t,"a:fontScheme",name="Academic")
    for key in ("majorFont","minorFont"):
        group=add(fonts,"a:"+key)
        for label,value in (("latin","Arial"),("ea","Noto Sans CJK SC"),("cs","Arial")):
            add(group,"a:"+label,typeface=value)
    style=add(t,"a:fmtScheme",name="Academic")
    for kind in ("fillStyleLst","lnStyleLst","effectStyleLst","bgFillStyleLst"):
        group=add(style,"a:"+kind)
        for i in range(3):
            if kind=="effectStyleLst":
                add(add(group,"a:effectStyle"),"a:effectLst")
            else:
                dest=add(group,"a:ln",w=(i+1)*12700) if kind=="lnStyleLst" else group
                add(add(dest,"a:solidFill"),"a:schemeClr",val="phClr")
    return root

def build(plan,output):
    meta=plan.get("deck_meta",{})
    ct=X.Element("Types",xmlns=O+"package/2006/content-types")
    for ext,fmt in [("xml","application/xml"),("rels","application/vnd.openxmlformats-package.relationships+xml"),
                    ("png","image/png"),("jpg","image/jpeg"),("jpeg","image/jpeg")]:
        X.SubElement(ct,"Default",Extension=ext,ContentType=fmt)
    data={"_rels/.rels":encode(relations([("officeDocument","ppt/presentation.xml")]))}
    def part(path,obj,kind=None,refs=None):
        data["ppt/"+path]=encode(obj)
        if kind:
            suffix="theme" if kind=="theme" else "presentationml."+kind
            X.SubElement(ct,"Override",PartName="/ppt/"+path,
                         ContentType="application/vnd.openxmlformats-officedocument."+suffix+"+xml")
        if refs:
            parent,_,name=path.rpartition("/")
            data["ppt/"+(parent+"/" if parent else "")+"_rels/"+name+".rels"]=encode(relations(refs))
    part("theme/theme1.xml",theme(),"theme")
    mapping=dict(bg1="lt1",tx1="dk1",bg2="lt2",tx2="dk2",accent1="hlink",accent2="folHlink",
                 accent3="accent1",accent4="accent2",accent5="accent3",accent6="accent4",hlink="accent5",folHlink="accent6")
    master=el("p:sldMaster")
    common(master)
    add(master,"p:clrMap",**mapping)
    add(add(master,"p:sldLayoutIdLst"),"p:sldLayoutId",id=2147483649,rid="rId1")
    part("slideMasters/slideMaster1.xml",master,"slideMaster",
         [("slideLayout","../slideLayouts/slideLayout1.xml"),("theme","../theme/theme1.xml")])
    layout=el("p:sldLayout",type="blank",preserve=1)
    common(layout)
    layout[0].set("name","Blank")
    add(add(layout,"p:clrMapOvr"),"a:masterClrMapping")
    part("slideLayouts/slideLayout1.xml",layout,"slideLayout",[("slideMaster","../slideMasters/slideMaster1.xml")])
    presentation=el("p:presentation")
    add(add(presentation,"p:sldMasterIdLst"),"p:sldMasterId",id=2147483648,rid="rId1")
    links=[("slideMaster","slideMasters/slideMaster1.xml")]
    if any(p.get("notes") for p in plan["slides"]):
        # PowerPoint requires a distinct theme part for the notes master.
        part("theme/theme2.xml",theme(),"theme")
        nm=el("p:notesMaster")
        box(common(nm),meta,"Notes",(.6,5.1,6.3,4.2),[""],12,placeholder=True)
        add(nm,"p:clrMap",**mapping)
        add(nm,"p:notesStyle")
        part("notesMasters/notesMaster1.xml",nm,"notesMaster",[("theme","../theme/theme2.xml")])
        add(add(presentation,"p:notesMasterIdLst"),"p:notesMasterId",rid="rId%d"%(len(plan["slides"])+2))
    ids=add(presentation,"p:sldIdLst")
    add(presentation,"p:sldSz",cx=12192000,cy=6858000)
    add(presentation,"p:notesSz",cx=6858000,cy=9144000)
    for i,p in enumerate(plan["slides"],1):
        path="slides/slide%d.xml"%i
        add(ids,"p:sldId",id=255+i,rid="rId%d"%(i+1))
        links.append(("slide",path))
        refs=[("slideLayout","../slideLayouts/slideLayout1.xml")]
        slide=el("p:sld")
        g=common(slide)
        def draw(*args,**kw):
            box(g,meta,*args,**kw)
        draw("Number",(12.45,7.05,.6,.35),[i],10,"808080",align="r",after=0,wrap=False)
        kind=p.get("layout","bullets")
        title=[p.get("title","")]
        size=p.get("title_size",28)
        body=p.get("body_size",18)
        if kind in ("title","closing"):
            draw("Title",(1,2.7,11.33,1.3),title,size+8,"2B3A55",True,align="ctr",vert="ctr",after=10)
            sub=p.get("subtitle")
            if sub:
                draw("Subtitle",(1,4,11.33,1.4),[sub] if isinstance(sub,str) else sub,16,"444444",align="ctr",after=4)
        elif kind=="section":
            draw("Section",(1,3,11.33,1.5),title,34,"2B5BA8",True,align="ctr",vert="ctr",after=0)
        elif kind in ("bullets","bullets+figure","two-col","table","figure"):
            draw("Title",(.6,.35,12.13,.9),title,size,"2B3A55",True,after=0)
            fig=p.get("figure") or {}
            if kind in ("figure","bullets+figure") and fig.get("path"):
                src=Path(fig["path"])
                ext=src.suffix.lower()
                if ext not in (".jpg",".jpeg",".png"):
                    raise ValueError("expected PNG/JPEG")
                asset="media/image%d%s"%(i,ext)
                b=src.read_bytes()
                data["ppt/"+asset]=b
                refs.append(("image","../"+asset))
                photo(g,meta,fig,kind=="figure",b,"rId%d"%len(refs))
            if kind=="table":
                matrix=(p.get("table") or {}).get("rows",p.get("rows",[[""]]))
                table(g,matrix,p.get("body_size",13))
            elif kind=="two-col":
                for j,col in enumerate(p.get("columns",[[],[]])[:2]):
                    draw("Column",(.6+6.2*j,1.45,5.85,5.3),[str(t) for t in col],body,bullet=True)
            elif p.get("bullets"):
                draw("Body",(.6,1.45,7.5 if kind=="bullets+figure" else 12.13,5.3),p["bullets"],body,bullet=True)
        if p.get("notes"):
            np="notesSlides/notesSlide%d.xml"%i
            refs.append(("notesSlide","../"+np))
            note=el("p:notes")
            box(common(note),meta,"Notes",(.6,5.1,6.3,4.2),p["notes"].splitlines(),12,placeholder=True)
            add(add(note,"p:clrMapOvr"),"a:masterClrMapping")
            part(np,note,"notesSlide",[("slide","../"+path),("notesMaster","../notesMasters/notesMaster1.xml")])
        add(add(slide,"p:clrMapOvr"),"a:masterClrMapping")
        part(path,slide,"slide",refs)
    if len(presentation.findall("{"+P+"}notesMasterIdLst")):
        links.append(("notesMaster","notesMasters/notesMaster1.xml"))
    part("presentation.xml",presentation,"presentation.main",links)
    data["[Content_Types].xml"]=encode(ct)
    with tempfile.TemporaryDirectory(dir=Path(output).resolve().parent,prefix="portable-") as tmp:
        dest=Path(tmp)/"new.pptx"
        with ZipFile(dest,"w",ZIP_DEFLATED) as z:
            for k,v in data.items():
                z.writestr(k,v)
        os.replace(dest,output)

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    ap.add_argument("out")
    a=ap.parse_args()
    build(read(a.deck),a.out)
    say(out=a.out,builder="stdlib")
