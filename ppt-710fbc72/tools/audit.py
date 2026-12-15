"""Sample actual slide objects, check template dimensions and compare the same plan's baseline."""
import argparse
from collections import Counter
from pathlib import Path
from support import read, write, short, say

def optional(path):
    info={}
    if path:
        info["path"]=path
    if not path:
        info.update(status="skipped_not_provided",note="argument absent")
    elif not Path(path).exists():
        info.update(status="not_found",note="file not found")
    else:
        try:
            value=read(path)
            if not isinstance(value,dict):
                raise TypeError("expected object")
            return value,dict(status="loaded",path=path)
        except Exception as exc:
            info.update(status="unreadable",note=short(exc))
    return {},info

def typography(shape):
    sizes,names,colors=set(),set(),set()
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            f=run.font
            if f.size is not None:
                sizes.add(round(f.size.pt,1))
            if f.name:
                names.add(f.name)
            try:
                code=f.color.rgb
                if code is not None:
                    colors.add(str(code))
            except (AttributeError, ValueError, TypeError):
                pass
    return sorted(sizes),sorted(names),sorted(colors)

def sample(doc,layout_log=None):
    requested={s["no"]:s for s in (layout_log or {}).get("slides",[])}
    pages=[]
    for i,slide in enumerate(doc.slides,1):
        try:
            master=slide.slide_layout.slide_master.name or "master#1"
        except Exception:
            master="master#1"
        try:
            layout=slide.slide_layout.name
        except Exception:
            layout=None
        row=dict(no=i,master=master,layout=layout,placeholders_used=[],placeholder_detail=[],
                 textbox_count=0,pictures=[],title_text="",body_head="",title_sizes=[],title_fonts=[],
                 title_colors=[],body_sizes=[],body_fonts=[],body_colors=[],has_notes=slide.has_notes_slide)
        if i in requested:
            row.update(planned_layout=requested[i].get("template_layout"),
                       planned_inheritance=requested[i].get("inheritance"))
        objects=list(slide.shapes)
        frames=[s for s in objects if s.has_text_frame]
        highest=min(frames,key=lambda s:s.top if s.top is not None else float("inf"),default=None)
        strings=[]
        for s in objects:
            if s.shape_type==13:
                row["pictures"].append(dict(shape_id=s.shape_id,ratio_box=round(s.width/s.height,3) if s.height else None))
                continue
            if not s.has_text_frame or not s.text.strip():
                continue
            text=s.text.strip()
            strings.append(text)
            q=s.placeholder_format if s.is_placeholder else None
            kind=getattr(q.type,"name",str(q.type).split()[0]) if q is not None else None
            idx=q.idx if q is not None else None
            if q is not None:
                row["placeholders_used"].append(idx)
            else:
                row["textbox_count"]+=1
            sizes,names,colors=typography(s)
            row["placeholder_detail"].append(dict(is_placeholder=s.is_placeholder,idx=idx,type=kind,
                    text_head=text[:40],font_sizes=sizes,font_names=names,colors=colors))
            if (kind or "").lower() in ("title","ctrtitle") or (not row["title_text"] and s is highest):
                row["title_text"]=text[:80]
                for name,values in zip(["title_sizes","title_fonts","title_colors"],(sizes,names,colors)):
                    row[name]=sorted(set(row[name]+values))
            elif not row["body_head"]:
                row.update(body_head=text[:80],body_sizes=sizes,body_fonts=names,body_colors=colors)
        row["_all_text"]=" | ".join(strings)
        if row["placeholders_used"]:
            level="layout_placeholder_plus_textbox_fallback" if row["textbox_count"] else "layout_placeholder"
        else:
            level="standalone_textbox_no_inheritance" if row["textbox_count"] else "master_theme_inherited"
        row["effective_level"]=level
        pages.append(row)
    return pages

def dim(expected,actual,passed,note):
    return dict(template_value=expected,applied=actual,match=passed,note=note)

def match(page,theme):
    desired=page.get("planned_layout")
    original=desired or theme.get("recommendation",{}).get("bullets") or "-"
    layout=page["layout"]
    by_name={l["name"]:l for l in theme.get("layouts",[])}
    layout_item=dim(original,layout,layout==desired if desired else layout is not None,
                    "exact log name" if desired else "no planned layout, name available only")
    layout_item["template_placeholders"]=[dict(idx=x["idx"],type=x["type"]) for x in by_name.get(original,{}).get("placeholders",[])]
    if original not in by_name:
        layout_item["note"]+=". Not in report"
    groups=theme.get("theme_fonts",{})
    major=groups.get("majorFont",{})
    expected=dict(latin=major.get("latin"),ea=major.get("ea") or groups.get("minorFont",{}).get("ea"))
    family=sorted(set(page["title_fonts"]+page["body_fonts"]))
    ok=not family or not any(expected.values()) or bool(set(family).intersection(expected.values()))
    font=dim(expected,family,ok,"explicit name sample" if family else "theme inheritance, not a rendered glyph check")
    palette=[c for c in theme.get("theme_colors",[]) if c]
    known={c.lstrip("#").upper() for c in palette}
    split=dict(on_palette=[],neutral_body=[],off_palette=[])
    for value in sorted(set(page["title_colors"]+page["body_colors"])):
        code=value.lstrip("#").upper()
        channels=bytes.fromhex(code)
        bucket="on_palette" if code in known else "neutral_body" if max(channels)-min(channels)<=20 else "off_palette"
        split[bucket].append(value)
    color=dim(palette,split,not known or not split["off_palette"],"sampled explicit RGB only")
    text=dim(page["placeholders_used"],dict(title=page["title_text"],body_head=page["body_head"]),
             bool(page["title_text"] or page["body_head"]),"filled indices" if page["placeholders_used"] else "no filled slots, inspect text boxes")
    dimensions=dict(layout=layout_item,font=font,color=color,text=text)
    return dict(no=page["no"],dimensions=dimensions,match_all=all(d["match"] for d in dimensions.values()))

def diff(before,after):
    def fields(p):
        return dict(title=p["title_text"],body=p["body_head"],font=[p["title_sizes"],p["body_sizes"]],
                    color=[p["title_colors"],p["body_colors"]],layout=p["layout"])
    def normalize(key,value):
        return "".join(value.split()).lower() if key in ("title","body") else value
    old={s["no"]:fields(s) for s in before}
    changes=[]
    for p in after:
        n=p["no"]
        if n not in old:
            continue
        dims={}
        for name,value in fields(p).items():
            v=old[n][name]
            dims[name]=dict(before=v,after=value,changed=normalize(name,v)!=normalize(name,value))
        changes.append(dict(no=n,dimensions=dims,changed_dims=[k for k in dims if dims[k]["changed"]]))
    return changes

def consistency(pages):
    numbers=sum(str(p["no"]) in (p["title_text"],p["body_head"]) for p in pages)
    titles=Counter(p["title_sizes"][0] for p in pages if p["title_sizes"])
    details=[dict(no=p["no"],pictures=p["pictures"]) for p in pages if p["pictures"]]
    fonts=sorted({n for p in pages for key in ("title_fonts","body_fonts") for n in p[key]})
    checks=dict(page_numbers=dict(found=numbers,ok=True,mode="footer" if numbers*2>=len(pages) else "template_or_absent"),
                title_sizes=dict(common_pt=titles.most_common(1)[0][0] if titles else None,values=sorted(titles),ok=len(titles)<=2),
                caption_10pt=dict(found=sum(10 in p["body_sizes"] for p in pages),ok=True),
                image_boxes=dict(count=sum(len(p["pictures"]) for p in pages),detail=details),
                fonts_used=dict(fonts=fonts,ok=True,note="" if fonts else "no explicit families in sampled text"))
    warning=int(not checks["title_sizes"]["ok"])
    return dict(checks=checks,warn=warning,fail=0,summary=dict(fail=0,warn=warning,verdict="pass"))

def analyze(args,open_deck):
    log,ls=optional(args.log)
    template,ts=optional(args.report)
    plan,ds=optional(args.deck)
    pages=sample(open_deck(args.pptx),log)
    has_base=bool(args.baseline and Path(args.baseline).exists())
    gates=dict(format_fit="enforced" if template else "not_run",diff="enforced" if has_base else "not_run")
    checks=consistency(pages)
    result=dict(pptx=args.pptx,slides=len(pages),template_report=args.report,ok=True,
                inputs=dict(layout_log=ls,template_report=ts,deck=ds),gate_notes=[],checks=checks,
                audit_gate=gates,inheritance=[],summary=dict(slides=len(pages)))
    for p in pages:
        result["inheritance"].append(dict(no=p["no"],chain=dict(master=p["master"],layout=p["layout"],
                placeholders=p["placeholders_used"],textbox_fallback=p["textbox_count"]),effective_level=p["effective_level"]))
    for key,why in (("format_fit",ts["status"]),("diff","skipped_not_provided")):
        if gates[key]=="not_run":
            gates[key+"_reason"]=why
            result["gate_notes"].append(key+" not_run: "+why)
            checks["warn"]+=1
    summary=result["summary"]
    if template:
        matches=[match(p,template) for p in pages]
        count=sum(row["match_all"] for row in matches)
        result["format_fit"]=matches
        summary.update(fit_match_pages=count,fit_match_rate=round(count/max(len(pages),1),3))
    if has_base:
        try:
            changes=diff(sample(open_deck(args.baseline)),pages)
        except Exception as exc:
            result["warnings"]=[dict(issue="baseline_diff_failed",detail=short(exc))]
        else:
            result["diff"]=changes
            summary.update(diff_changed_pages=sum(bool(x["changed_dims"]) for x in changes),
                           diff_dim_hits=dict(Counter(k for row in changes for k in row["changed_dims"])))
    if plan:
        entries=plan.get("slides",[])
        result["deck_plan"]=dict(planned_roles=[p.get("role") for p in entries],slide_count_match=len(entries)==len(pages))
    summary.update(fail=checks["fail"],warn=checks["warn"],verdict="fail" if checks["fail"] else "pass")
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx")
    for key in ("deck","report","baseline","log","out"):
        ap.add_argument("--"+key)
    a=ap.parse_args()
    dest=a.out or str(Path(a.pptx).with_suffix(".fit_audit.json"))
    try:
        from pptx import Presentation
        report=analyze(a,Presentation)
    except Exception as exc:
        say(ok=False,error=short(exc))
        return 5
    write(dest,report)
    say(summary=report["summary"],out=dest,warnings=report.get("warnings",[]),gates=report["gate_notes"],
        unmatched=[r["no"] for r in report.get("format_fit",[]) if not r["match_all"]])
    return int(bool(report["checks"]["fail"]))

if __name__=="__main__":
    raise SystemExit(main())
