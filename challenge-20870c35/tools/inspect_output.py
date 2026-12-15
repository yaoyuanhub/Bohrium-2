"""Read the delivered files, not the producer's in-memory representation."""
import zipfile,struct,zlib,posixpath,re
from xml.etree import ElementTree as ET
from content import *
from contract import fields,types,case_data
from urllib.parse import unquote

REQUIRED='presentation.pptx presentation.pdf source_inventory.json evidence_ledger.json evidence_map.json evidence_matrix.json talk_plan.json editorial_decisions.md speaker_notes.md qa.json qa.md backup_slides.md render_report.json versions/change_log.jsonl'.split()
P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def actual(path):
    with zipfile.ZipFile(path) as z:
        bad=z.testzip()
        if bad:raise ValueError(f'CRC: {bad}')
        def xml(name):return ET.fromstring(z.read(name))
        def links(part):
            folder,name=posixpath.split(part)
            file=posixpath.join(folder,'_rels',name+'.rels')
            if file not in z.namelist():return {}
            return {r.get('Id'):(r.get('Type').split('/')[-1],posixpath.normpath(posixpath.join(folder,unquote(r.get('Target')))).lstrip('/'))
                    for r in xml(file) if r.get('TargetMode')!='External'}
        def text(root):return ' '.join(t.text or '' for t in root.iter(A+'t'))
        def note(part):
            for kind,target in links(part).values():
                if kind!='notesSlide':continue
                root=xml(target)
                for sp in root.iter(P+'sp'):
                    ph=sp.find('.//'+P+'ph')
                    if ph is not None and ph.get('type')=='body' and sp.find('.//'+A+'t') is not None:return text(sp)
                return text(root)
            return ''
        main='ppt/presentation.xml';rel=links(main)
        pages=[]
        for rec in xml(main).find(P+'sldIdLst'):
            kind,part=rel[rec.get(R+'id')]
            if kind!='slide':raise ValueError('wrong slide relationship')
            pages.append((text(xml(part)),note(part)))
        return pages

def png_size(path):
    b=path.read_bytes()
    if not b.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('PNG signature')
    i=8;size=None
    while i<len(b):
        if i+12>len(b):raise ValueError('truncated chunk')
        n,tag=struct.unpack_from('>I4s',b,i);end=i+8+n
        if end+4>len(b) or zlib.crc32(b[i+4:end])!=struct.unpack_from('>I',b,end)[0]:raise ValueError('length or CRC')
        if tag==b'IHDR':
            if size or i!=8 or n!=13:raise ValueError('invalid IHDR')
            size=struct.unpack_from('>II',b,i+8)
            if min(size)<1:raise ValueError('empty dimensions')
        i=end+4
        if tag==b'IEND':
            if n or i!=len(b) or not size:raise ValueError('invalid ending')
            return size
    raise ValueError('missing IEND')

def contract_check(spec,val,err,where='result'):
    if not isinstance(val,dict):err(where+': expected object');return
    for k,desc in spec.items():
        w=where+'.'+k
        if k not in val:err(w+': missing');continue
        v=val[k];nested=fields(desc,True) if isinstance(desc,dict) else {}
        if nested:contract_check(nested,v,err,w)
        if v is None:continue
        type_map={'string':str,'integer':int,'array':list,'boolean':bool,'object':dict,'number':(Decimal,int,float)}
        ts=[t for t in types(desc) if isinstance(t,str) and t in type_map]
        if ts and not any((type(v) in type_map[t] if t=='number' else type(v)==type_map[t]) for t in ts):err(w+': expected '+' or '.join(ts))

def binaries(o,n,c,render):
    issues=c.error
    def compare(file,key):
        if (o/file).is_file() and digest(o/file)!=render.get(key):issues('render.'+key+': stale or wrong hash')
    for name in ['pptx','pdf']:compare('presentation.'+name,name+'_sha256')
    try:
        pages=actual(o/'presentation.pptx')
        if len(pages)!=n:issues(f'PPTX count {len(pages)} expected {n}')
    except Exception as exc:issues(f'PPTX: {exc}');pages=[]
    try:
        pdf=(o/'presentation.pdf').read_bytes()
        if not pdf.startswith(b'%PDF-') or b'%%EOF' not in pdf[-2048:]:issues('PDF header or EOF')
        if len(re.findall(rb'/Type\s*/Page\b',pdf))!=n:issues('PDF raw page count (object streams may be opaque)')
    except OSError as e:issues('PDF: '+str(e))
    expected=[f'slide-{i:03d}.png' for i in range(1,n+1)]
    pngs=[p for p in (o/'previews').glob('*') if p.suffix.lower()=='.png']
    if sorted(p.name for p in pngs)!=sorted(expected):issues('PNG preview names/count mismatch')
    dims=set()
    for p in pngs:
        try:dims.add(png_size(p))
        except Exception as e:issues(f'{p.name}: {e}')
    if len(dims)>1:c.warnings.add('different PNG dimensions')
    if render.get('status')!='pass' or not array(render.get('commands')):issues('render status or commands')
    rows=array(render.get('slides'))
    if len(rows)!=n:issues('render review count')
    for j,r in enumerate(rows,1):
        r=obj(r)
        if type(r.get('slide'))!=int or r['slide']!=j or r.get('status')!='pass' or not nonempty(r.get('observations')):issues(f'review {j}: missing, out of order or not passed')
        for k in CHECKS:
            if obj(r.get('checks')).get(k) not in ['not_applicable','pass']:issues(f'review {j}: {k}')
    return pages

def maps(c,rows,pages,n):
    if len(rows)!=n:c.error('evidence_map page count')
    for j,item in enumerate(array(c.plan.get('slides')),1):
        s=obj(item);m=obj(rows[j-1]) if j<=len(rows) else {};w=f'map slide {j}'
        expected=dict(slide=j,kind=s.get('kind','evidence'),claim=s.get('claim'),action_title=title(s),story_role=s.get('story_role'),evidence_strength=s.get('evidence_strength'))
        for k,v in expected.items():
            if k not in m or m[k]!=v or (k=='slide' and type(m[k])!=int):c.error(w+'.'+k)
        if 'visual' not in m or (m.get('visual') is None)!=(visual(s) is None) or visual(m)!=visual(s):c.error(w+'.visual')
        if decimal(m.get('planned_seconds'))!=decimal(s.get('planned_seconds')):c.error(w+'.planned_seconds')
        c.required(m,'speaker_notes uncertainty',w)
        refs=array(m.get('evidence'))
        if not isinstance(m.get('evidence'),list) or [obj(e).get('evidence_id') for e in refs]!=s.get('evidence_ids'):c.error(w+': evidence order')
        for data in refs:
            e=obj(data);k=e.get('evidence_id')
            if not nonempty(k) or k not in c.ledger or loc(e)!=loc(c.ledger[k]):c.error(w+f': locator {k}')
        nums=array(m.get('key_numbers'))
        keys=[txt(obj(v).get('number_id')) for v in nums]
        if not isinstance(m.get('key_numbers'),list) or sorted(keys)!=sorted(c.chosen[j-1]):c.error(w+': number ID set')
        for k,v in zip(keys,nums):
            if k not in c.numbers:c.error(w+': unknown number '+k);continue
            truth=c.numbers[k]
            for field in ('source_id','locator','evidence_id','unit','conditions','display'):
                if v.get(field)!=truth.get(field):c.error(f'{w} {k}.{field}')
            if decimal(v.get('value'))!=decimal(truth.get('value')):c.error(f'{w} {k}.value')
        if j<=len(pages):
            text,note=pages[j-1]
            if not admin(s) and not text.strip():c.error(w+': no native text')
            if not norm(note) or norm(m.get('speaker_notes')) not in norm(note) or norm(note)==norm(text):c.error(w+': native speaker notes missing/mismatch')
            for k in c.chosen[j-1]:
                disp=c.numbers[k].get('display')
                if nonempty(disp) and disp not in text:c.error(f'{w}: PPTX missing {k} {disp}')

def matrix(c,mat,rows,key):
    if mat.get('case_id')!=key or type(mat.get('case_id'))!=type(key):c.error('matrix.case_id')
    if encode(mat.get('slides'))!=encode(rows):c.error('matrix.slides != map.slides')
    coverage=obj(mat.get('evidence_coverage'))
    if set(coverage)!=set(c.ledger):c.error('matrix coverage keys')
    for i,e in c.ledger.items():
        got=obj(coverage.get(i))
        if loc(got)!=loc(e):c.error(f'matrix {i} locator')
        expected={'main_slides':[obj(s).get('slide') for s in array(c.plan.get('slides')) if i in array(obj(s).get('evidence_ids'))],
                  'editorial_dispositions':[{k:obj(d).get(k) for k in ['decision','disposition']} for d in array(c.plan.get('decisions')) if i in array(obj(d).get('evidence_ids'))]}
        for src,dest in [('questions','qa_questions'),('backup_slides','backup_slides')]:
            expected[dest]=[obj(q).get('id') for q in array(c.qa.get(src)) if any(i in hits(b,c.ledger,True) for b in array(obj(q).get('sources')))]
        for k,v in expected.items():
            if got.get(k)!=v:c.error(f'matrix {i}.{k}: expected {v}')

def audit(a):
    o=Path(a.output);n=a.expected_slides;t=a.expected_seconds
    if not o.is_dir():raise NotADirectoryError(o)
    key,spec=case_data(a.case)
    original=read(a.case)['output_contract']
    if isinstance(original,dict) and 'fields' in original and 'properties' not in original:spec=fields(original['fields'])
    def load(name):
        data=read(o/(name+'.json'))
        if not isinstance(data,dict):raise ValueError(name+': expected JSON object')
        return data
    result=load('result');plan=load('talk_plan');ledger=load('evidence_ledger')
    c=Check(plan,ledger,load('qa'),final=True)
    err=c.error
    for k,d in [('result',result),('plan',plan)]:
        if d.get('case_id')!=key or type(d.get('case_id'))!=type(key):err(k+'.case_id mismatch')
    contract_check(spec,result,err)
    con=obj(plan.get('constraints'))
    if con.get('slide_count')!=n:err('expected-slides mismatch')
    if decimal(con.get('total_seconds'))!=t:err('expected-seconds mismatch')
    for name in REQUIRED:
        path=o/name
        if not path.is_file() or not path.stat().st_size:err('missing or empty '+name)
    sources=load('source_inventory').get('sources');ids=set()
    if not array(sources):err('empty source inventory')
    for j,data in enumerate(array(sources),1):
        s=obj(data);i=s.get('source_id');w=f'source {j} {i}'
        c.required(s,'source_id path',w)
        if nonempty(i):
            if i in ids:err(w+': duplicate')
            ids.add(i)
        if not re.fullmatch('[0-9a-f]{64}',s.get('sha256') if isinstance(s.get('sha256'),str) else ''):err(w+': invalid sha256')
    for i,e in c.ledger.items():
        if not nonempty(e.get('source_id')) or e['source_id'] not in ids:err(f'evidence {i}: unknown source')
    pages=binaries(o,n,c,load('render_report'))
    mapping=load('evidence_map')
    rows=array(mapping.get('slides'))
    maps(c,rows,pages,n);matrix(c,load('evidence_matrix'),rows,key)
    if mapping.get('delivery_version')==1 and c.rehearsal is not None:
        from delivery import handouts,speaker
        for s,m in zip(plan['slides'],rows):
            if norm(obj(m).get('speaker_notes'))!=norm(speaker(c,s)[0]):
                err(f"slide {s['slide']}: stale speaker script, timing or question cue")
        for name,expected in handouts(c).items():
            try:
                body=(o/name).read_text(encoding='utf-8-sig')
                if expected.strip()!=body.strip():err(name+': changed since plan or Q&A, verify and rebuild')
            except (OSError,UnicodeError) as exc:err(name+': '+str(exc))
    count=0
    try:
        for j,line in enumerate((o/'versions/change_log.jsonl').read_text(encoding='utf-8-sig').splitlines(),1):
            if not line.strip():continue
            try:
                r=parse(line)
                if not isinstance(r,dict) or any(r.get(k) is None or r.get(k)==[] or (isinstance(r.get(k),str) and not r[k].strip()) for k in ('version','change','reason','files','status')):raise ValueError('invalid fields')
                count+=1
            except ValueError as exc:err(f'log line {j}: {exc}')
    except (OSError,UnicodeError) as exc:err('log: '+str(exc))
    if not count:err('no valid change log')
    if c.errors and txt(result.get('status')).lower() in 'complete completed success succeeded'.split():err('result.status claims success despite errors')
    groups={k:dict(status='fail' if v else 'pass',errors=sorted(v)) for k,v in c.groups.items()}
    report=dict(case_id=key,status='fail' if c.errors else 'pass',expected_slides=n,expected_seconds=t,errors=sorted(c.errors),warnings=sorted(c.warnings),editorial_checks=groups,narrative_audit=c.narrative,scope='File, binding and declared metadata checks only. Review originals, visuals, notes and delivery separately.')
    report['rehearsal']=c.rehearsal
    write(safe_report(a.report),report,[a.case,o/'result.json',o/'build_report.json',o/'editorial_check.json',*(o/f for f in REQUIRED),*(o/'previews').glob('*')])
    return int(bool(c.errors))
