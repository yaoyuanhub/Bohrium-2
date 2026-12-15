import json,re,math,os,sys,hashlib,subprocess,shutil,tempfile,zipfile,base64
from pathlib import Path
import xml.etree.ElementTree as ET

def need(condition,why):
    if not condition: raise ValueError(why)
def load(p): return json.loads(Path(p).read_text('utf-8-sig'))
def dump(p,x): Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n','utf8')
def digest(b): return hashlib.sha256(b).hexdigest()
def tag(e): return str(e.tag).split('}')[-1]
def index(root):
    out={}
    for el in root.iter():
        k=el.get('id')
        if k:
            need(k not in out,'duplicate ID '+k)
            out[k]=el
    return out
def inside(root,s):
    p=(root/s).resolve()
    need(p.is_relative_to(root.resolve()),'outside root '+str(s))
    return p
def directory(p):
    p.mkdir(parents=True,exist_ok=True)
    return p

def scan_pdf(p,terms):
    import fitz,itertools
    hits={s:dict(total=0,hits=[]) for s in terms}
    edge='(?-i:[a-zA-Z0-9])'
    def pattern(s):
        return re.compile(('(?<!'+edge+')' if re.match(edge,s) else '')+re.escape(' '.join(s.split()))+('(?!'+edge+')' if re.match(edge,s[-1]) else ''),re.I)
    patterns={s:pattern(s) for s in terms}
    empty=[]
    with fitz.open(p) as doc:
        if doc.needs_pass:return dict(issue='password_required')
        for page in doc:
            words=page.get_text('words')
            if not words:empty.append(page.number+1)
            for _,block in itertools.groupby(words,key=lambda w:w[5]):
                line=''; spans=[]
                for w in block:
                    if line:line+=' '
                    spans.append((len(line),len(line)+len(w[4]),fitz.Rect(w[:4])))
                    line+=w[4]
                for s,regex in patterns.items():
                    for m in regex.finditer(line):
                        row=hits[s];row['total']+=1
                        if row['total']>12:continue
                        box=fitz.Rect()
                        for a,b,r in spans:
                            if a<m.end() and b>m.start():box|=r
                        row['hits'].append(dict(page=page.number+1,box_display_pt=[round(x,2) for x in box*page.rotation_matrix],context=line[max(0,m.start()-100):m.end()+160]))
        return dict(pages=len(doc),pages_without_text=empty,matches=hits)

def inventory(root,out,find=()):
    case=load(root/'case.json')
    data=dict(case_id=case['case_id'],output_contract=case['output_contract'],files=[],workorder=[])
    terms=list(dict.fromkeys(t.strip() for t in find))
    if terms:data['pdf_sources']={}
    def walk(x,key=''):
        if isinstance(x,(list,dict)) and x:
            for name,v in (x.items() if isinstance(x,dict) else enumerate(x)):
                walk(v,key+'/'+str(name).replace('~','~0').replace('/','~1'))
        else:data['workorder'].append(dict(file=namepath,pointer=key,value=x))
    for p in sorted(root.rglob('*')):
        if p.is_symlink() or not p.is_file():continue
        namepath=p.relative_to(root).as_posix()
        data['files'].append(dict(path=namepath,bytes=p.stat().st_size))
        if 'workorder' in p.name.lower() and p.suffix.lower()=='.json':walk(load(p))
        if terms and p.suffix.lower()=='.pdf':
            try:report=scan_pdf(p,terms)
            except Exception as e:report=dict(issue=str(e),next='Inspect physical page with another reader or OCR')
            data['pdf_sources'][namepath]=report
    dump(out,data)

def checkfile(p):
    need(p.is_file() and p.stat().st_size,'missing/empty '+str(p))
    ext=p.suffix.lower()
    if ext=='.svg':
        r=ET.parse(p).getroot()
        need(tag(r)=='svg' and any(tag(e) in 'text path rect circle ellipse polygon polyline line use'.split() for e in r.iter()),'no SVG geometry')
    if ext=='.pptx':
        from pptx import Presentation
        with zipfile.ZipFile(p) as z:need(z.testzip() is None,'ZIP checksum')
        slides=Presentation(str(p)).slides
        need(len(slides),'empty slides')
        for s in slides:s.slide_layout,list(s.shapes)
        return len(slides)
    if ext=='.pdf':
        try:import fitz
        except ImportError:
            t=subprocess.check_output(['pdfinfo',str(p)])
            n=int(re.search(rb'Pages:\s+(\d+)',t)[1]);need(n,'empty PDF');return n
        with fitz.open(p) as d:
            need(d.is_pdf and len(d),'invalid PDF')
            for page in d:page.get_displaylist()
            return len(d)
    kinds={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.tif':'TIFF','.tiff':'TIFF'}
    if ext in kinds:
        from PIL import Image
        with Image.open(p) as im:
            need(im.format==kinds[ext],'image format '+str(p));im.verify()
        with Image.open(p) as im:im.load()

def verify(case,out,extra=(),draft=None):
    c=load(case);r=load(draft or out/'result.json')
    need(isinstance(r,dict) and r['case_id']==c['case_id'],'case_id mismatch')
    contract=c['output_contract']
    props=contract.get('properties',{}) if isinstance(contract,dict) else {}
    keys=contract if isinstance(contract,list) else contract.get('required',[] if 'properties' in contract else list(contract))
    for k in keys:need(k in r,'required '+k)
    types=dict(integer=(int,),number=(int,float),boolean=(bool,),null=(type(None),),array=(list,),object=(dict,),string=(str,))
    for k,v in props.items():
        if k in r and 'type' in v:
            t=v['type'];need(any(type(r[k]) in types.get(a,()) for a in (t if isinstance(t,list) else [t])),'type '+k)
    def refs(v):
        if isinstance(v,str) and Path(v).suffix.lower() in '.pptx .svg .pdf .png .eps .jpg .jpeg .tif .tiff'.split():yield inside(out,v)
        if isinstance(v,list):
            for a in v:yield from refs(a)
        if isinstance(v,dict):
            for k in 'path file filename files artifacts pdf png pptx svg preview'.split():yield from refs(v.get(k))
    paths=[inside(out,f) for f in extra]; groups=[]
    for k in ['editable_source','export_artifact']:
        group=list(refs(r.get(k)))
        if k in keys and str(r.get('status')).casefold() in 'success completed complete ok 成功 完成'.split():need(group,'missing artifact '+k)
        paths.extend(group);groups.append(group)
    checked={p:checkfile(p) for p in dict.fromkeys(paths)}
    a,b=([p for p in g if p.suffix.lower()==ext] for g,ext in zip(groups,['.pptx','.pdf']))
    if len(a)==len(b)==1:need(checked[a[0]]==checked[b[0]],'page count')
    if draft:
        with tempfile.NamedTemporaryFile(dir=out,delete=False) as f:tmp=Path(f.name)
        try:dump(tmp,r);os.replace(tmp,out/'result.json')
        finally:tmp.unlink(missing_ok=True)
    print('checked',len(checked),'files')


