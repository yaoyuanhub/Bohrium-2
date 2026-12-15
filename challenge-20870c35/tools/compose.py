"""Author native objects only. Page text and editorial decisions belong to the caller."""
import io,zipfile,platform
from datetime import datetime
from PIL import Image
import pptx
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER as PH, MSO_SHAPE_TYPE
from pptx.util import Pt
from content import *

def choose(layouts,requested,idx):
    if not layouts:raise ValueError('template has no layouts')
    if requested:
        matches=[v for v in layouts if str(v.part.partname).lstrip('/')==requested.lstrip('/')]
        if not matches:matches=[v for v in layouts if v.name==requested]
        if len(matches)!=1:
            raise ValueError(f'slide {idx} layout {requested}: choose an exact part from '+', '.join(str(v.part.partname) for v in matches or layouts))
        return matches[0]
    if idx==1:
        for v in layouts:
            if 'title' in v.name.lower() and 'content' not in v.name.lower():return v
    for v in layouts:
        if any(x.placeholder_format.type in [PH.BODY,PH.OBJECT] for x in v.placeholders):return v
    return layouts[min(6,len(layouts)-1)]

def put(frame,strings,size):
    frame.clear();frame.word_wrap=True
    for i,t in enumerate(strings):
        p=frame.add_paragraph() if i else frame.paragraphs[0]
        p.text=t
        p.space_after=Pt(6)
        p.font.size=Pt(size)
        for r in p.runs:r.font.size=Pt(size)

def speaker(s,refs):
    spoken=str(s.get('speaker_notes',s.get('notes',''))).strip()
    notes=[spoken] if spoken else []
    v=visual(s) or {}
    if not admin(s):notes.append('Delivery claim: '+s['claim'])
    notes.extend(['Audience purpose: '+s['audience_reason'],f"Timing: {s['planned_seconds']} s (transition included)"])
    pointer=v.get('pointer',v.get('use',v.get('locator')))
    if pointer:notes.append('Point at: '+str(pointer))
    caveat=txt(s.get('uncertainty')) or ' / '.join(r['uncertainty'] for r in refs) or 'No additional limitations stated.'
    notes+=['Caveat: '+caveat,'Transition: '+s['transition']]
    return '\n'.join(notes),caveat

def mapping(c,s):
    ids=s['evidence_ids'];refs=[c.ledger[i] for i in ids]
    notes,limit=speaker(s,refs)
    return dict(slide=s['slide'],kind=s.get('kind','evidence'),claim=s.get('claim'),action_title=title(s),
        story_role=s.get('story_role'),evidence_strength=s['evidence_strength'],
        evidence=[dict(evidence_id=e['evidence_id'],source_id=e['source_id'],locator=e['locator'],supports=e['proposition']) for e in refs],
        key_numbers=[c.numbers[n] for n in c.chosen[s['slide']-1]],visual=visual(s),
        planned_seconds=s['planned_seconds'],speaker_notes=notes,uncertainty=limit)

def reverse(c,slides):
    coverage={k:dict(source_id=e['source_id'],locator=e['locator'],excerpt=e['excerpt'],main_slides=[],qa_questions=[],backup_slides=[],editorial_dispositions=[]) for k,e in c.ledger.items()}
    for m in slides:
        for e in m['evidence']:coverage[e['evidence_id']]['main_slides'].append(m['slide'])
    for key,out in [('questions','qa_questions'),('backup_slides','backup_slides')]:
        for q in c.qa.get(key,[]):
            for r in q['sources']:
                for i in hits(r,c.ledger,True):coverage[i][out].append(q['id'])
    for d in c.plan['decisions']:
        for i in d.get('evidence_ids',[]):coverage[i]['editorial_dispositions'].append({k:d[k] for k in ['decision','disposition']})
    return dict(case_id=c.plan.get('case_id'),slides=slides,evidence_coverage=coverage,scope='Declared uses and dispositions, in input order.')

def sources(refs):
    return ' | '.join(' '.join([r.get('evidence_id') or '',r['source_id'],r['locator']]).strip() for r in refs)

def documents(c,slides):
    files={'evidence_map.json':dump(dict(slides=slides)),'evidence_matrix.json':dump(reverse(c,slides))}
    files['speaker_notes.md']=''.join(f"## {s['slide']}  {s['action_title']}\n\n{s['speaker_notes']}\n\n" for s in slides)
    files['editorial_decisions.md']=''.join(f"## {d['candidate']} ({d['decision']})\n\n{d['rationale']}\n\n{d['disposition']}\n\n{', '.join(d.get('evidence_ids',[])) or 'No evidence assigned'}\n\n" for d in c.plan['decisions'])
    if c.qa:
        files['qa.md']=''.join(f"## {q['id']}  {q['question']}\n\n{q['challenge_type']} · {q['answerability']}\n\n{' '.join(q['answer_points'])}\n\n{sources(q['sources'])}\n\n{q['uncertainty']}\n\n→ {q['backup_slide']}\n\n" for q in c.qa['questions'])
        files['backup_slides.md']=''.join(f"## {b['id']}  {b['claim']}\n\n{sources(b['sources'])}\n\n{b['speaker_notes']}\n\n{b['uncertainty']}\n\n" for b in c.qa['backup_slides'])
    return files

def page(prs,layout,s,m,ledger):
    sl=prs.slides.add_slide(layout);W=prs.slide_width;H=prs.slide_height
    def u(i):return int(Decimal(str(i))*914400)
    A=W-u(1.30);B=H-u(2.05)
    if min(A,B-u(.35))<=0:raise ValueError('template page too small')
    head=sl.shapes.title
    if head is None:head=sl.shapes.add_textbox(u(.55),u(.30),W-u(1.1),u(.65))
    put(head.text_frame,[m['action_title']],28)
    path=(m['visual'] or {}).get('path')
    body=next((v for v in sl.placeholders if v.placeholder_format.type in [PH.BODY,PH.OBJECT,PH.SUBTITLE]),None)
    dims=(u(.65),u(1.30),A//2 if path else A,B-u(.35))
    if body is None:body=sl.shapes.add_textbox(*dims)
    else:body.left,body.top,body.width,body.height=dims
    put(body.text_frame,lines(s,ledger),18)
    if path:
        with Image.open(path) as im:
            x,y=im.size
            im.verify()
        fw=A*46//100;fh=B-u(.25)
        if min(x,y,fw,fh)<=0:raise ValueError('non-positive picture size')
        ratio=min(Fraction(fw,x),Fraction(fh,y))
        w,h=int(x*ratio),int(y*ratio)
        if min(w,h)<=0:raise ValueError('zero scaled image')
        pic=sl.shapes.add_picture(str(path),u(.65)+A*54//100+(fw-w)//2,u(1.30)+(fh-h)//2,w,h)
        pic.name=f"Evidence {s['slide']:03d}"
    if m['evidence']:
        foot=sl.shapes.add_textbox(u(.65),H-u(.62),A,u(.35))
        put(foot.text_frame,['Sources: '+sources(m['evidence'])],12)
    put(sl.notes_slide.notes_text_frame,m['speaker_notes'].split('\n'),12)
    return dict(slide=s['slide'],layout=layout.name,layout_part=str(layout.part.partname),title=title(s),
                native_text_objects=sum(bool(v.has_text_frame and v.text.strip()) for v in sl.shapes),
                pictures=sum(v.shape_type==MSO_SHAPE_TYPE.PICTURE for v in sl.shapes),notes_chars=len(sl.notes_slide.notes_text_frame.text),evidence_ids=s['evidence_ids'])

def canonical(prs,case):
    core=prs.core_properties
    core.created=core.modified=datetime(2000,1,1)
    core.revision=1;core.last_modified_by=''
    core.title=str(case) if case is not None else 'Research talk'
    core.subject='Editable academic presentation'
    core.comments='Evidence-linked oral presentation with speaker notes.'
    raw=io.BytesIO();prs.save(raw)
    output=io.BytesIO()
    with zipfile.ZipFile(raw) as src,zipfile.ZipFile(output,'w') as dst:
        for p in sorted(src.namelist()):
            info=zipfile.ZipInfo(p,(1980,1,1,0,0,0))
            info.create_system=0;info.external_attr=0o600<<16
            dst.writestr(info,src.read(p),compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()

def make(c,a,report,protected):
    out=Path(a.output_dir)
    prs=Presentation(a.template)
    template={'mode':'provided' if a.template else 'default','path':a.template,'sha256':digest(a.template) if a.template else None}
    if not a.template:report['warnings']=sorted(set(report['warnings']+['default layout; not compliant if an external template is required']))
    ids=prs.slides._sldIdLst
    for old in list(ids):
        prs.part.drop_rel(old.rId);ids.remove(old)
    layouts=[v for master in prs.slide_masters for v in master.slide_layouts]
    slides=[];details=[]
    for s in c.plan['slides']:
        m=mapping(c,s);slides.append(m)
        if (m['visual'] or {}).get('path'):protected.append(m['visual']['path'])
        details.append(page(prs,choose(layouts,s.get('layout'),s['slide']),s,m,c.ledger))
    files=documents(c,slides)
    files['presentation.pptx']=canonical(prs,c.plan.get('case_id'))
    report.update(status='built_export_pending',template=template,python=platform.python_version(),python_pptx=pptx.__version__,pptx='presentation.pptx',
        pptx_sha256=hashlib.sha256(files['presentation.pptx']).hexdigest(),slide_count=len(slides),total_seconds=c.plan['constraints']['total_seconds'],
        slides=details,scope='Rebuilt slides only. Render, inspect and audit separately.')
    files['build_report.json']=dump(report)
    path='versions/change_log.jsonl'
    prior=(out/path).read_bytes() if (out/path).exists() else b''
    entry=dict(version=f'build-{len(prior.splitlines())+1}',change='Rebuilt editable slides and linked evidence',reason='Apply supplied talk plan',files=sorted(files),affected_slides=list(range(1,len(slides)+1)),status='built_export_pending')
    files[path]=prior+(b'\n' if prior and not prior.endswith(b'\n') else b'')+(encode(entry,compact=True)+'\n').encode()
    publish({out/k:v for k,v in files.items()},protected=protected)
