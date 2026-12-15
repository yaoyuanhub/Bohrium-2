"""Optional native production helpers. The agent supplies the claims and measured layout."""
from pathlib import Path
import json,hashlib,subprocess,shutil,tempfile,os,sys,zipfile,time,copy,re
from office import inspect, P, A

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def save(path,data):
    Path(path).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def marks(refs):return ' '.join('['+r+']' for r in refs)

def manuscript(data):
    r=data['result']
    n=r['narrative_outline']
    lines=['# 主线概览','']
    for k,label in zip(('research_question','background_gap','methods','key_evidence','conclusions','limitations'),
                       ('问题','缺口','方法','关键证据','结论','边界')):
        val=n.get(k,'')
        if k=='key_evidence':val='；'.join(e['claim']+'（'+e['ref']+'）' for e in val)
        lines.append('- **'+label+'**　'+str(val))
    lines+=['','## 逐页提纲与备注']
    for page in r['slides']:
        lines+=['','### '+page['slide_id']+' '+page['title'],'',
                page['role']+' · '+page['layout_ref'],'','**主张**　'+page['claim'],'']
        lines+=['- '+t for t in page['key_points']]
        lines+=['','**图表**　'+('；'.join(page['figures_tables_refs']) or '无'),'',
                '**证据**　'+marks(page['evidence_refs']),'','**讲稿**','',page['speaker_notes'],'']
    lines+=['## 证据边界','']
    for k,label in zip(('not_reported','uncertain','inferred','conflicts'),('材料缺口','无法核实','推断','冲突')):
        lines.append('- **'+label+'**　'+('；'.join(x if isinstance(x,str) else json.dumps(x,ensure_ascii=False)
                                                    for x in data['uncertainty'][k]) or '无已知事项'))
    lines+=['','## 模板与渲染记录','']
    for a in data['change_record']:lines.append('- '+str(a['step'])+'　'+a['reason'])
    lines+=['','状态 '+data['status']+'　'+data['status_reason']]
    return '\n'.join(lines)+'\n'

def documents(data,out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    save(out/'result.json',data)
    (out/'slides.md').write_text(manuscript(data),encoding='utf8')

def paint(data,target,template=None):
    from pptx import Presentation
    from pptx.util import Inches,Pt
    from pptx.enum.text import PP_ALIGN,MSO_ANCHOR,MSO_AUTO_SIZE
    from pptx.dml.color import RGBColor
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.oxml.ns import qn
    from PIL import Image
    if template and Path(template).resolve()==Path(target).resolve():raise ValueError('protect input')
    doc=Presentation(str(template)) if template else Presentation()
    if len(doc.slides):raise ValueError('template contains live slides; preserve them or use edit mode')
    if not template:
        doc.slide_width=Inches(13+1/3);doc.slide_height=Inches(7.5)
    width=doc.slide_width/914400; height=doc.slide_height/914400
    ink,accent,muted,pale=data.get('palette',['15364D','006F67','425B6A','E6F3F1'])
    font=data.get('font','Noto Sans CJK SC')
    def text(sh,msg,pt,color,bold=False,align=PP_ALIGN.LEFT):
        f=sh.text_frame
        f.clear();f.word_wrap=True;f.auto_size=MSO_AUTO_SIZE.NONE
        f.margin_left=f.margin_right=Inches(.025)
        f.margin_top=f.margin_bottom=Inches(.015)
        f.vertical_anchor=MSO_ANCHOR.MIDDLE
        p=f.paragraphs[0]
        p.alignment=align;p.line_spacing=1.15;p.space_after=Pt(6);p.space_before=Pt(0)
        p._p.get_or_add_pPr().append(OxmlElement('a:buNone'))
        run=p.add_run();run.text=str(msg)
        run.font.name=font;run.font.size=Pt(pt);run.font.bold=bold
        run.font.color.rgb=RGBColor.from_string(color)
        ea=OxmlElement('a:ea');ea.set('typeface',font);run._r.get_or_add_rPr().append(ea)
    for i,page in enumerate(data['result']['slides'],1):
        g=page['design']
        layout=doc.slide_masters[g['master']].slide_layouts[g['layout']]
        if layout.name!=page['layout_ref']:raise ValueError('wrong layout on '+page['slide_id'])
        s=doc.slides.add_slide(layout)
        def box(name,rect,msg,pt,col=ink,bold=False,placeholder=None,align=PP_ALIGN.LEFT):
            x,y,w,h=rect
            if min(x,y)<0 or min(w,h)<=0 or x+w>width+.002 or y+h>height+.002:
                raise ValueError('outside canvas '+name)
            if placeholder is not None:
                sh=s.placeholders[placeholder]
                sh.left,sh.top,sh.width,sh.height=map(Inches,rect)
            else:sh=s.shapes.add_textbox(*map(Inches,rect))
            sh.name=name
            text(sh,msg,pt,col,bold,align)
            return sh
        opening=page['role']=='title'
        x,y,w,h=g['body']
        box('Headline',g['heading'],page['title'],g.get('title_pt',27),ink,True,g.get('title_idx'))
        if opening:
            box('Subtitle',(x,y,w,h),g['subtitle'],17,accent,False,g.get('body_idx'))
        else:
            if 'lead' in g:
                box('Lead',(x,y,w,.72),g['lead'],g.get('lead_pt',23),accent,True)
                y+=.94;h-=.94
            pts=page['key_points']
            step=h/max(1,len(pts))
            for j,line in enumerate(pts):
                box('Order %s'%j,(x,y+j*step,.44,step),'%02d'%(j+1),14,accent,True)
                box('Point %s'%j,(x+.52,y+j*step,w-.52,step),line,g.get('body_pt',17),ink,False,
                    g.get('body_idx') if j==0 else None)
        if g.get('table'):
            t=g['table'];rows=t['rows'];n=len(rows);m=len(rows[0])
            if not 1<=n<=6 or not 1<=m<=5 or any(len(r)!=m for r in rows):raise ValueError('reduce table')
            x,y,w,h=t['box']
            frame=s.shapes.add_table(n,m,*map(Inches,(x,y,w,h)));frame.name='Evidence table'
            tab=frame.table
            if 'fractions' in t:
                if abs(sum(t['fractions'])-1)>1e-6:raise ValueError('column fractions')
                for col,f in zip(tab.columns,t['fractions']):col.width=Inches(w*f)
            for a,row in enumerate(rows):
                for b,v in enumerate(row):
                    cell=tab.cell(a,b)
                    best=[a,b] in t.get('emphasis',[])
                    cell.fill.solid()
                    cell.fill.fore_color.rgb=RGBColor.from_string(ink if a==0 else pale if a%2==0 else 'F2F6F8')
                    text(cell,v,t.get('pt',13),'FFFFFF' if a==0 else accent if best else ink,
                         not a or not b or best,PP_ALIGN.RIGHT if b else PP_ALIGN.LEFT)
                    cell.margin_left=cell.margin_right=Inches(.07)
                    cell.margin_top=cell.margin_bottom=Inches(.02)
                    cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            if t.get('caption'):box('Table source',(x,y+h+.08,w,.5),t['caption'],11,muted)
        if g.get('image'):
            pic=g['image'];x,y,w,h=pic['box']
            with Image.open(pic['path']) as img:pw,ph=img.size
            scale=min(w/pw,h/ph)
            nw,nh=pw*scale,ph*scale
            shape=s.shapes.add_picture(str(pic['path']),*map(Inches,(x+(w-nw)/2,y+(h-nh)/2,nw,nh)))
            shape.name='Source panel'
            if pic.get('caption'):box('Figure source',(x,y+h+.05,w,.56),pic['caption'],11,muted)
        if g.get('source'):
            box('Evidence locator',g.get('source_box',(.69,height-1.12,width-2.1,.43)),g['source'],11,muted)
        if g.get('folio',True):
            box('Page index',(width-1.44,height-1.12,.75,.43),'%02d'%i,11,muted,False,None,PP_ALIGN.RIGHT)
        s.notes_slide.notes_text_frame.text=page['speaker_notes']
    doc.save(str(target))
    reopened=Presentation(str(target))
    for s,p in zip(reopened.slides,data['result']['slides']):
        if s.notes_slide.notes_text_frame.text.strip()!=p['speaker_notes'].strip():
            raise ValueError('notes lost on '+p['slide_id'])

def edit_text(src,dst,permit):
    """Replace a single run in place. Refuse ambiguous targets or altered inputs."""
    from lxml import etree as et
    if Path(src).resolve()==Path(dst).resolve():raise ValueError('preserve original')
    info=inspect(src)
    i=permit['page']
    if not 1<=i<=info['slide_count']:raise ValueError('invalid page')
    slide=info['slides'][i-1]
    matches=[o for o in slide['objects'] if o['id']==permit['id']]
    if (len(matches)!=1 or matches[0]['text']!=permit['old'] or matches[0]['box']!=permit['box']
        or not permit['new'].strip() or permit.get('source_sha256')!=digest(src)):
        raise ValueError('edit does not match the permission record')
    part=slide['part']
    with zipfile.ZipFile(src) as z:
        dom=et.fromstring(z.read(part))
        targets=[s for s in dom.iter(P+'sp') if s.find(P+'nvSpPr/'+P+'cNvPr').get('id')==str(permit['id'])]
        if len(targets)!=1:raise ValueError('non-unique shape')
        runs=list(targets[0].iter(A+'t'))
        if len(runs)!=1 or runs[0].text!=permit['old']:raise ValueError('no unambiguous single run')
        runs[0].text=permit['new']
        revised=et.tostring(dom,encoding='UTF-8',xml_declaration=True,standalone=True)
        with zipfile.ZipFile(dst,'w') as out:
            for member in z.infolist():
                out.writestr(copy.copy(member),revised if member.filename==part else z.read(member))
    after=inspect(dst)
    matches[0]['text']=permit['new']
    slide['chars']+=len(permit['new'])-len(permit['old'])
    if matches[0]['kind'] in ('title','ctrTitle'):slide['title']=permit['new']
    if info!=after:raise ValueError('unexpected change in reread')

def render(src,work,dest,engine='auto'):
    """Render into a new directory and publish only a freshly validated PDF."""
    src,work,dest=[Path(x).resolve() for x in (src,work,dest)]
    if dest.exists():raise FileExistsError('quarantine previous preview first: '+str(dest))
    dest.parent.mkdir(exist_ok=True,parents=True)
    where=Path(tempfile.mkdtemp(prefix='export-',dir=work))
    candidate=where/(src.stem+'.pdf')
    before=digest(src)
    office=shutil.which('soffice') or shutil.which('libreoffice')
    flags={}
    if engine=='auto':engine='libreoffice' if office else 'powerpoint' if os.name=='nt' else 'missing'
    if engine=='libreoffice' and office:
        args=[office,'-env:UserInstallation='+(where/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',str(where),str(src)]
    elif engine=='powerpoint' and os.name=='nt':
        ps="""$ErrorActionPreference='Stop'
$app=New-Object -ComObject PowerPoint.Application
$old=$app.AutomationSecurity
try {
$app.AutomationSecurity=3
$deck=$app.Presentations.Open($env:SLIDE_SOURCE,-1,0,0)
try { $deck.SaveAs($env:SLIDE_DEST,32) } finally { $deck.Close() }
} finally { $app.AutomationSecurity=$old;[void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) }"""
        args=['powershell.exe','-NoProfile','-NonInteractive','-Command',ps]
        flags={'env':dict(os.environ,SLIDE_SOURCE=str(src),SLIDE_DEST=str(candidate)),
               'creationflags':subprocess.CREATE_NO_WINDOW}
    else:raise RuntimeError('no usable renderer')
    started=time.time()
    p=subprocess.run(args,capture_output=True,timeout=100,**flags)
    (where/'export.log').write_bytes(p.stdout+p.stderr)
    if p.returncode or not candidate.is_file() or candidate.stat().st_mtime+2<max(started,src.stat().st_mtime) or digest(src)!=before:
        raise RuntimeError('source or export failed, see '+str(where))
    count=inspect(src,True)['slide_count']
    try:
        import pypdfium2 as pdf
    except ImportError:
        try:
            import fitz
        except ImportError:
            from pypdf import PdfReader
            if len(PdfReader(candidate).pages)!=count:raise ValueError('page count')
            subprocess.run(['pdftoppm','-r','150','-png',str(candidate),str(where/'slide')],check=True,timeout=100)
        else:
            with fitz.open(str(candidate)) as f:
                if len(f)!=count:raise ValueError('page count')
                for i,pag in enumerate(f):pag.get_pixmap(dpi=150).save(str(where/('slide-%02d.png'%(i+1))))
    else:
        pdfdoc=pdf.PdfDocument(str(candidate))
        if len(pdfdoc)!=count:raise ValueError('page count')
        for i in range(count):
            pdfdoc[i].render(scale=150/72).to_pil().save(where/('slide-%02d.png'%(i+1)))
        pdfdoc.close()
    images=sorted(where.glob('slide-*.png'),key=lambda f:int(f.stem.split('-')[-1]))
    if not count or len(images)!=count:raise ValueError('preview incomplete')
    shutil.copyfile(candidate,dest)
    report=dict(engine=engine,source_sha256=before,pdf_sha256=digest(dest),pages=count,
                exit_code=p.returncode,started=started,finished=time.time(),dpi=150,
                previews=[str(x.relative_to(work)) for x in images])
    save(where/'render.json',report)
    return report


def reconcile(data,deck,md,case,render_record=None,pdf_path=None):
    """Independent, stricter pre-review for authored files. Return actionable issues."""
    issues=[]
    r=data['result']
    def issue(s,why):issues.append(dict(location=s,reason=why))
    if case.get('case_id')!=data['case_id']:issue('case','identity')
    if isinstance(case.get('max_slides'),int) and case['max_slides']!=r['max_slides']:
        issue('case','check cap discrepancy')
    for k,v in case.get('output_contract',{}).items() if isinstance(case.get('output_contract'),dict) else []:
        if k in ('properties','required','type'):continue
        actual=data.get(k,r.get(k))
        typ=v.get('type') if isinstance(v,dict) else v
        native={'array':list,'object':dict,'string':str,'boolean':bool,'integer':int}.get(str(typ))
        if native and not isinstance(actual,native):issue(k,'contract type '+str(typ))
    for e in data['evidence']:
        if not e['anchor'].get('page'):issue(e['evidence_id'],'find physical page or explain')
    sections=re.split(r'(?m)^###\s+(S\d+)[ \t]+',Path(md).read_text(encoding='utf8'))
    material=dict(zip(sections[1::2],sections[2::2]))
    deckinfo=inspect(deck)
    if not deckinfo['font_known']:issue('deck','unknown font sizes; inspect actual file')
    if len(r['slides'])!=len(deckinfo['slides']):issue('deck','page count')
    for plan,page in zip(r['slides'],deckinfo['slides']):
        sid=plan['slide_id']
        block=material.get(sid,'').split('\n## ')[0].strip()
        if not block.startswith(plan['title']+'\n'):issue(sid,'Markdown title')
        mark=re.search(r'(?m)^\*\*证据\*\*[^\n]*',block)
        refs=re.findall(r'\[(E\d+)\]',mark[0] if mark else block)
        if set(refs)!=set(plan['evidence_refs']):issue(sid,'page evidence differs from manuscript')
        if plan['speaker_notes'] not in block or page['notes']!=plan['speaker_notes'].strip():issue(sid,'notes mismatch')
        if plan['title']!=(page['title'] or next((x['text'] for x in page['objects'] if x['name']=='Headline'),'')):
            issue(sid,'actual heading differs')
        if page['layout_name']!=plan['layout_ref']:issue(sid,'layout differs')
        g=plan.get('design',{})
        if g.get('table') and not page['tables']:issue(sid,'missing editable table')
        if g.get('image') and not page['pictures']:issue(sid,'missing picture')
        for p in plan['key_points']:
            if p not in block or not any(p in x['text'] for x in page['objects']):issue(sid,'point missing: '+p)
    if deckinfo['font_known']:
        from pptx import Presentation
        for slide,plan in zip(Presentation(str(deck)).slides,r['slides']):
            sid=plan['slide_id']
            for sh in slide.shapes:
                if sh.has_table:
                    cells=[[c.text for c in row.cells] for row in sh.table.rows]
                    expected=plan.get('design',{}).get('table',{}).get('rows')
                    if expected and cells!=[[str(x) for x in row] for row in expected]:issue(sid,'cell value or attribution differs')
                if sh.has_text_frame:
                    floor=20 if sh.name=='Headline' else 14 if sh.name.startswith(('Point ','Lead','Subtitle')) else 10
                    for p in sh.text_frame.paragraphs:
                        for run in p.runs:
                            if run.font.size and run.font.size.pt<floor:issue(sid,sh.name+' below '+str(floor)+' pt')
    if render_record is not None:
        if render_record.get('source_sha256')!=digest(deck):issue('render','outdated source')
        if not pdf_path or not Path(pdf_path).is_file() or render_record.get('pdf_sha256')!=digest(pdf_path):
            issue('render','missing or changed preview')
    return issues

