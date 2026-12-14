"""Derive public-list fields from actual verified artifacts. Preserve other contracts."""
from pathlib import Path
import json
def record(args,case,out,facts,result,draft,errors,save):
    from pptx import Presentation
    from delivery import read_json,digest,expected_pages,planned_timing
    root=Path(args.case).resolve().parent
    order=root/'artifacts/slide-workorder.json'
    if not order.exists() and not (root/'task.md').exists():return
    job=read_json(order) if order.is_file() else {}
    expected_pages(job,facts['slide_count'],errors)
    for m in (job,job.get('constraints',{}),job.get('spec',{}),case):
        if not isinstance(m,dict):continue
        for key in ('total_slides','total_slide_count','required_slides','slide_count'):
            if type(m.get(key)) is int and m[key]!=facts['slide_count']:errors.append('Count differs from '+key)
    plan=read_json(args.plan)
    deck=Presentation(args.deck)
    pages=plan['slides']
    if len(pages)!=len(deck.slides):raise ValueError('Plan page count differs')
    planned_timing(args.plan,job,len(pages),facts,errors)
    if not all(type(s.get('seconds')) in (float,int) and s['seconds']>0 for s in pages):
        errors.append('Missing positive page times')
    proof=read_json(args.evidence_report)['pages']
    rows=[]
    for i,(slide,page) in enumerate(zip(deck.slides,pages),1):
        row=dict(page=i,title=page.get('title'),claim=page.get('claim',page.get('title')),seconds=page.get('seconds'),
                 source_page=page.get('source_page'),change=page.get('change'),layout=slide.slide_layout.name,
                 evidence=page.get('evidence',[]),calculation=page.get('derivation'),citations=proof[i-1].get('citations') if i<=len(proof) else None)
        rows.append(row)
    files={p.name:digest(p) for p in [order,root/'material.json',*order.parent.glob('*.pptx')] if p.is_file()}
    ppt=Path(args.deck).resolve()
    if ppt!=out/'presentation.pptx':errors.append('Use presentation.pptx')
    pdf=facts.get('previews',{}).get(0,{}).get('path')
    checks=dict(planned_seconds=facts.get('planned_seconds'),slides=len(rows),editable_sha256=facts['deck_sha256'],
                review_supplied=bool(args.review),audit='delivery-audit.json')
    for suff in ('.report.json','.diff.json'):
        f=Path(str(ppt)+suff)
        if f.is_file():
            v=read_json(f)
            if v.get('deck_sha256',v.get('output_sha256'))!=facts['deck_sha256']:errors.append('Stale change record')
            if v.get('template_sha256') and files.get('target-template.pptx',v['template_sha256'])!=v['template_sha256']:
                errors.append('Wrong template version')
            checks[f.name]=digest(f)
    save(out/'presentation-plan.json',dict(case_id=case['case_id'],pages=rows,inputs=files,checks=checks,changes=plan.get('changes',[])))
    auto=dict(editable_source=str(ppt),export_artifact=str(out/pdf) if pdf else None,content_map=rows,
              compliance_checks=checks,exceptions=draft.get('exceptions',[]))
    raw=case['output_contract']
    if isinstance(raw,list) and all(isinstance(x,str) for x in raw):
        for k,value in auto.items():
            if k not in raw:continue
            if k in ('editable_source','export_artifact') and draft.get(k):
                if not isinstance(draft[k],str) or not value or (out/draft[k]).resolve()!=Path(value):errors.append('Wrong '+k)
            result[k]=value
