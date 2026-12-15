"""Print diagnostic budgets at 11.5 by 5 inches. Composition uses its own specified boxes."""
import math
import re
import argparse
from support import words, read, say

SIZES=(18,16,14,12,11,10)
CJK=re.compile(r"[\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF\u3000-\u303F]")

def lines(text,f,w):
    n=len(CJK.findall(text))
    return max(1,math.ceil((n+(len(text)-n)*0.55)*f/(72*w)))

def budget(slide,w=11.5,h=5.0,steps=None,floor=10):
    floor=floor or 10
    items=[words(x) for x in slide.get("bullets",[])]
    for col in slide.get("columns",[]):
        items.extend(map(words,col))
    rows=(slide.get("table") or {}).get("rows",[])
    limit=h*72
    result=dict(font_pt=floor,fits=False,lines_total=sum(lines(x,floor,w) for x in items),
                height_needed_pt=None,height_avail_pt=limit,action="trim")
    for rank,f in enumerate(steps or SIZES):
        if f<floor:
            break
        total=sum(lines(x,f,w) for x in items)+sum(lines(" ".join(row),f,w) for row in rows)
        required=1.32*f*total+6*max(len(items)-1,0)
        fits=required<=limit
        result=dict(font_pt=f,fits=fits,lines_total=total,height_needed_pt=round(required,1),
                    height_avail_pt=round(limit,1),action=("ok" if rank==0 else "shrunk") if fits else "trim")
        if fits:
            break
    return result

def notes_check(notes,body):
    text=(notes or "").strip()
    if not text:
        return dict(ok=False,reason="notes_missing")
    n=len(text)
    if n<40 or n>800:
        return dict(ok=False,reason="notes_too_short" if n<40 else "notes_too_long",len=n)
    a,b=["".join(t.split()) for t in (text,body)]
    if b and a.startswith(b):
        return dict(ok=False,reason="notes_duplicate_body")
    score=len(set(a)&set(b))/max(1,len(set(a)|set(b)))
    if b and score>.85:
        return dict(ok=False,reason="notes_near_duplicate",jaccard=round(score,2))
    return dict(ok=True,len=n)

def preflight(slides,warnings):
    rows=[]
    for i,p in enumerate(slides,1):
        layout=p.get("layout","bullets")
        if layout in ("title","closing","section"):
            fit=dict(font_pt=p.get("title_size",28),action="ok")
        elif layout=="figure":
            fit=dict(font_pt=p.get("body_size",18),action="ok")
        else:
            w={"two-col":5.7,"bullets+figure":7.4}.get(layout,11.5)
            fit=budget(p,w,5.1)
        p.setdefault("body_size",fit["font_pt"])
        if fit["action"]=="shrunk":
            p["body_size"]=fit["font_pt"]
        if fit["action"]=="trim" and p.get("bullets"):
            p["body_size"]=max(10,fit["font_pt"])
            warnings.append(dict(slide=i,issue="content_exceeds_page",detail=fit))
        if lines(p.get("title",""),p.get("title_size",28),12)>2:
            p["title_size"]=24
            warnings.append(dict(slide=i,issue="title_too_long"))
        notes=notes_check(p.get("notes")," ".join(map(words,p.get("bullets",[]))))
        if not notes["ok"]:
            warnings.append(dict(slide=i,issue=notes["reason"],detail=notes))
        rows.append(dict(no=i,layout=layout,body_font_pt=p["body_size"],title_font_pt=p.get("title_size"),
                         notes=notes,budget={k:fit[k] for k in ("font_pt","action")}))
    return rows

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("deck")
    for i,slide in enumerate(read(ap.parse_args().deck)["slides"],1):
        say(no=i,**budget(slide))
