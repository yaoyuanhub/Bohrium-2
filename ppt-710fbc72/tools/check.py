"""Read structure from the output; the evidence token check separately uses the plan."""
import re
import argparse
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from support import geometry,read,write,say,evidence,words,short
from measure import notes_check

def objects(pptx):
    from pptx import Presentation
    doc=Presentation(pptx)
    result=[]
    for slide in doc.slides:
        texts=[]
        boxes=[]
        pictures=0
        for shape in slide.shapes:
            if shape.has_text_frame:
                boxes.append(geometry(shape))
                if shape.text.strip():
                    texts.append(shape.text.strip())
            if shape.shape_type==13 or hasattr(shape,"image"):
                pictures+=1
        notes=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        result.append(dict(texts=texts,images=pictures,notes=notes.text.strip() if notes else "",boxes_in=boxes))
    return result

def xml_objects(pptx):
    def strings(x):
        return [t.text.strip() for t in x.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t") if t.text and t.text.strip()]
    with zipfile.ZipFile(pptx) as z:
        paths=sorted((int(m[1]),name) for name in z.namelist() if (m:=re.fullmatch(r"ppt/slides/slide(\d+)\.xml",name)))
        records=[]
        for i,(_,name) in enumerate(paths,1):
            slide=ET.fromstring(z.read(name))
            np="ppt/notesSlides/notesSlide%d.xml"%i
            notes=" ".join(strings(ET.fromstring(z.read(np)))) if np in z.namelist() else ""
            records.append(dict(texts=strings(slide),images=len(slide.findall(".//{*}pic")),notes=notes,boxes_in=[]))
    return records

def outside(box):
    x,y,w,h=(box[k] for k in ("x","y","w","h"))
    if None in (x,y,w,h):
        raise ValueError("incomplete geometry")
    return x<-.05 or y<-.05 or round(x+w,2)>13.4 or round(y+h,2)>7.6

NUMBER=re.compile(r"\d+(?:\.\d+)?\s*%|\d+\.\d+|\d+(?:\.\d+)?\s*(?:x|×|倍|万|亿|GB|MB|ms|s|h|K|k)")

def numeric(page):
    tokens=[page.get("title","")]
    tokens.extend(map(words,page.get("bullets",[])))
    for column in page.get("columns",[]):
        tokens.extend(map(words,column))
    for row in (page.get("table") or {}).get("rows") or page.get("rows",[]):
        tokens.extend(map(str,row))
    tokens.append((page.get("figure") or {}).get("caption") or "")
    return list(dict.fromkeys("".join(s.split()) for s in NUMBER.findall(" ".join(tokens))))

def coverage(plan,rows,count):
    covered=sorted(set(r["slide_no"] for r in rows))
    full=bool(covered and covered[0]==1 and covered[-1]==count and len(covered)>=count)
    evidence_map=dict(rows=len(rows),slides_covered=covered,covers_all=full)
    gate=dict(status="enforced" if rows else "skipped_no_evidence",fail_slides=0,warn_slides=0)
    if not rows:
        gate["note"]="No usable evidence rows. Coverage not tested"
        return evidence_map,gate,[]
    checks=[]
    for page in plan:
        group=[r for r in rows if r["slide_no"]==page["no"]]
        quote="".join("".join((r.get("quote") or "").split()) for r in group)
        values=numeric(page)
        absent=[v for v in values if v not in quote]
        verdict="fail" if not group else "warn" if absent else "pass"
        if verdict!="pass":
            gate[verdict+"_slides"]+=1
        checks.append(dict(slide_no=page["no"],role=page.get("role"),evidence_rows=len(group),
                      has_locator=bool(group) and all((r.get("locator") or "").strip() for r in group),
                      notes_chars=len(page.get("notes") or ""),numeric_tokens=values,numeric_unbacked=absent,verdict=verdict))
    return evidence_map,gate,checks

def verify(filename,plan,rows):
    try:
        pages=objects(filename)
        if any(None in b.values() for p in pages for b in p["boxes_in"]):
            raise ValueError("incomplete text geometry")
        engine="python-pptx"
    except Exception as exc:
        say(high_level_error=short(exc))
        pages=xml_objects(filename)
        engine="raw-xml"
    count=len(pages)
    numbers=dict(planned=len(plan),actual=count,match=len(plan)==count)
    report=dict(pptx=filename,engine=engine,slide_count=numbers,slides=[])
    fail=int(not numbers["match"])
    warn=0
    for i,(actual,desired) in enumerate(zip(pages,plan),1):
        strings=actual["texts"]
        body=" ".join(strings)
        key=desired.get("layout","bullets")
        checks=dict(has_text=bool(strings),title=bool(body.strip()) if key in ("title","section","closing") else bool(strings))
        if not checks["has_text"]:
            checks["has_text_verdict"]="fail"
            fail+=1
        if not checks["title"] and key not in ("figure","blank"):
            checks["title_verdict"]="fail"
            fail+=1
        n=sum(map(len,strings))
        checks["body_density"]=dict(chars=n,over_limit=n>700)
        if n>700:
            checks["body_density"]["verdict"]="warn"
            warn+=1
        notes=notes_check(actual["notes"],body)
        if not notes["ok"]:
            fail+=1
            notes["verdict"]="fail"
        checks["notes"]=notes
        planned=bool(desired.get("figure"))
        figure=dict(planned=planned,embedded_images=actual["images"],ok=not planned or actual["images"]>0)
        if not figure["ok"]:
            fail+=1
            figure["verdict"]="fail"
        checks["figure"]=figure
        valid=not any(outside(box) for box in actual["boxes_in"])
        checks["geometry_in_bounds"]=valid
        fail+=int(not valid)
        report["slides"].append(dict(no=i,checks=checks))
    info,gate,checks=coverage(plan,rows,count)
    fail+=gate["fail_slides"]
    warn+=int(not info["covers_all"])+gate["warn_slides"]
    summary=dict(fail=fail,warn=warn,verdict="fail" if fail else "pass",
                 numeric_unbacked={str(s["slide_no"]):s["numeric_unbacked"] for s in checks if s["numeric_unbacked"]},
                 coverage_fail_slides=[s["slide_no"] for s in checks if s["verdict"]=="fail"])
    report.update(fail=fail,warn=warn,evidence_map=info,coverage_gate=gate,slide_coverage=checks,summary=summary)
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx")
    ap.add_argument("deck")
    ap.add_argument("--evidence")
    ap.add_argument("--out")
    a=ap.parse_args()
    report=verify(a.pptx,read(a.deck)["slides"],evidence(a.evidence))
    out=a.out or str(Path(a.pptx).with_suffix(".verify_report.json"))
    write(out,report)
    say(summary=report["summary"],out=out,engine=report["engine"],slide_count=report["slide_count"],
        issues=[s for s in report["slides"] if any(v is False or (isinstance(v,dict) and v.get("verdict")) for v in s["checks"].values())])
    return int(bool(report["fail"]))

if __name__=="__main__":
    raise SystemExit(main())
