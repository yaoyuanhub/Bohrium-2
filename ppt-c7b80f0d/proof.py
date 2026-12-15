"""Five file-oriented commands. A clean structure does not certify a claim."""
import argparse
from importlib import metadata, util
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from office import inspect

def environment():
    packages={}
    for dist,module in (('python-pptx','pptx'),('PyMuPDF','fitz'),('pdfplumber','pdfplumber'),
                        ('pypdf','pypdf'),('Pillow','PIL')):
        ok=util.find_spec(module) is not None
        try:
            version=metadata.version(dist) if ok else None
        except metadata.PackageNotFoundError:
            version=None
        packages[dist]=dict(available=ok,version=version)
    commands={}
    for name in ('soffice','libreoffice','pdftoppm','pdftotext'):
        path=shutil.which(name)
        version=None
        if path:
            try:
                p=subprocess.run([path,'-v' if name.startswith('pdf') else '--version'],
                                 capture_output=True,timeout=5)
                msg=(p.stdout+p.stderr).decode(errors='replace').strip()
                if msg and p.returncode==0:version=msg.splitlines()[0][:200]
            except (OSError,subprocess.TimeoutExpired):
                pass
        commands[name]=dict(available=bool(path),path=path,version=version)
    return dict(python=platform.python_version(),platform=platform.platform(),packages=packages,commands=commands)

def nonempty(x):
    return isinstance(x,str) and bool(x.strip())

def pos(x):
    return type(x) is int and x>0

def limit(case,res):
    v=case.get('max_slides')
    return v if type(v) is int else res.get('max_slides')

class Review:
    def __init__(self):
        self.errors=[]
        self.warnings=[]
        self.data={}
    def err(self,loc,why):
        self.errors.append({'at':loc,'reason':why})
    def warn(self,loc,why):
        self.warnings.append({'at':loc,'reason':why})
    def obj(self,x,at,fields=''):
        if not isinstance(x,dict):
            self.err(at,'expected object')
            return {}
        for k in fields.split():
            if k not in x:self.err(at+'.'+k,'required')
        return x
    def arr(self,x,at):
        if not isinstance(x,list):
            self.err(at,'expected array')
            return []
        return x
    def text(self,row,at,keys):
        for k in keys.split():
            if not nonempty(row.get(k)):self.err(at+'.'+k,'empty or not text')
    def unique(self,d,x,at):
        if not nonempty(x) or x in d:
            self.err(at,'missing or duplicate identifier')
        else:
            d.add(x)
    def refs(self,refs,at,known):
        valid=[]
        for i,k in enumerate(self.arr(refs,at)):
            if not nonempty(k) or k not in known:self.err(at+'[%d]'%i,'unknown reference '+str(k))
            else:valid.append(k)
        return valid
    def result(self,doc,c):
        doc=self.obj(doc,'root','case_id status status_reason result evidence uncertainty sources change_record')
        cid=doc.get('case_id')
        if (not nonempty(cid) and type(cid) is not int) or ('case_id' in c and cid!=c['case_id']):
            self.err('case_id','empty or wrong case')
        status=doc.get('status')
        if status not in ('success','partial','failed','stuck'):self.err('status','invalid')
        if not isinstance(doc.get('status_reason'),str) or (status!='success' and not nonempty(doc.get('status_reason'))):
            self.err('status_reason','string required; explain non-success')
        r=self.obj(doc.get('result'),'result','audience duration_minutes max_slides narrative_outline slides render_file')
        if r.get('task_type')!='paper_to_ppt':self.warn('result.task_type','expected paper_to_ppt')
        if not nonempty(r.get('deck_file')):self.warn('result.deck_file','not supplied')
        contract=c.get('output_contract',{})
        if isinstance(contract,dict):
            keys=contract.get('required') if isinstance(contract.get('required'),list) else contract
        elif isinstance(contract,list):keys=contract
        else:
            self.err('case.output_contract','unsupported type')
            keys=[]
        for k in keys:
            if not isinstance(k,str) or k not in doc and k not in r:self.err('output_contract','missing '+str(k))
        uncertainty=self.obj(doc.get('uncertainty'),'uncertainty')
        for k in ('not_reported','uncertain','inferred','conflicts'):
            self.arr(uncertainty.get(k),'uncertainty.'+k)
        src=set()
        for i,item in enumerate(self.arr(doc.get('sources'),'sources')):
            at='sources[%d]'%i
            s=self.obj(item,at,'source_id path type readable notes')
            self.unique(src,s.get('source_id'),at)
            if s.get('type') not in ('paper','template','supplement','deck','external'):self.err(at+'.type','invalid')
            if not isinstance(s.get('readable'),bool):self.err(at+'.readable','expected boolean')
        for i,item in enumerate(self.arr(doc.get('change_record'),'change_record')):
            self.obj(item,'change_record[%d]'%i,'step reason')
        evidence=self.arr(doc.get('evidence'),'evidence')
        if status=='success' and not evidence:self.err('evidence','success requires facts')
        ids=set()
        for i,e in enumerate(evidence):
            if isinstance(e,dict):self.unique(ids,e.get('evidence_id'),'evidence[%d]'%i)
        graph={}
        inferred=False
        for i,item in enumerate(evidence):
            at='evidence[%d]'%i
            e=self.obj(item,at,'evidence_id source_id claim kind anchor interpretation')
            self.text(e,at,'claim')
            eid=e.get('evidence_id')
            if not nonempty(e.get('source_id')) or e.get('source_id') not in src:self.err(at+'.source_id','unknown')
            a=self.obj(e.get('anchor'),at+'.anchor')
            page=a.get('page')
            if page is not None and not pos(page):self.err(at+'.page','expected positive integer')
            if not pos(page) and not nonempty(a.get('section')):self.err(at+'.anchor','need page or section')
            deps=self.refs(e.get('depends_on',[]),at+'.depends_on',ids)
            if nonempty(eid):graph[eid]=deps
            if eid in deps:self.err(at+'.depends_on','self reference')
            if e.get('kind')=='inferred':
                inferred=True
                if not deps:self.err(at+'.depends_on','cannot derive without facts')
                self.text(e,at,'reasoning')
            elif e.get('kind')!='reported':self.err(at+'.kind','invalid')
        done=set()
        def visit(key,path):
            if key in path:
                self.err('evidence.'+key,'cycle in inference')
                return
            if key in done:return
            for child in graph.get(key,[]):visit(child,path|{key})
            done.add(key)
        for key in graph:visit(key,set())
        if inferred and not uncertainty.get('inferred'):self.warn('uncertainty.inferred','summary missing')
        outline=self.obj(r.get('narrative_outline'),'result.narrative_outline')
        for k in ('research_question','background_gap','methods','key_evidence','conclusions','limitations'):
            v=outline.get(k)
            if not v or isinstance(v,str) and not v.strip():self.warn('narrative_outline.'+k,'missing or empty')
        for i,item in enumerate(self.arr(outline.get('key_evidence',[]),'narrative_outline.key_evidence')):
            at='key_evidence[%d]'%i
            row=self.obj(item,at,'ref claim evidence_refs')
            self.text(row,at,'claim')
            self.refs(row.get('evidence_refs'),at+'.evidence_refs',ids)
        slides=self.arr(r.get('slides'),'result.slides')
        if status=='success' and not slides:self.err('result.slides','success without pages')
        cap=limit(c,r)
        if type(cap) is int and len(slides)>cap:self.err('result.slides','exceeds cap '+str(cap))
        direct=set()
        used=set()
        for i,item in enumerate(slides,1):
            at='slides[%d]'%(i-1)
            s=self.obj(item,at,'slide_id role title claim key_points figures_tables_refs evidence_refs speaker_notes layout_ref')
            sid=s.get('slide_id')
            self.unique(used,sid,at)
            if sid!='S%02d'%i:self.err(at+'.slide_id','expected S%02d'%i)
            role=s.get('role')
            if role not in ('title','background','method','result','discussion','conclusion'):self.err(at+'.role','invalid')
            self.text(s,at,'title claim speaker_notes')
            points=self.arr(s.get('key_points'),at+'.key_points')
            if not all(nonempty(v) for v in points):self.err(at+'.key_points','expected short texts')
            self.arr(s.get('figures_tables_refs'),at+'.figures_tables_refs')
            refs=self.refs(s.get('evidence_refs'),at+'.evidence_refs',ids)
            direct.update(refs)
            if role!='title':
                if not 2<=len(points)<=4:self.warn(at+'.key_points','expected two to four points')
                if not s.get('evidence_refs'):self.warn(at+'.evidence_refs','no direct evidence')
        if ids-direct:self.warn('evidence','no direct slide reference: '+', '.join(sorted(ids-direct)))
        self.data=dict(pages=len(slides),evidence=len(ids),cap=cap)
    def notes(self,text,doc):
        defs={e['evidence_id'] for e in doc['evidence']}
        pages=[s['slide_id'] for s in doc['result']['slides']]
        actual=re.findall(r'^###[ \t]+(S\d+)(?=[ \t]|$)',text,re.M)
        refs=set(re.findall(r'\[(E\d+)\]',text))
        for k in sorted(refs-defs):self.err('notes','undefined '+k)
        if defs-refs:self.warn('notes','unused: '+', '.join(sorted(defs-refs)))
        if not refs:self.warn('notes','no evidence marks')
        if actual!=pages:self.warn('notes.headings','unexpected sequence '+str(actual))
        for n,line in enumerate(text.splitlines(),1):
            if re.search(r'\{\s*(research_question|background_gap|methods|conclusions|limitations|claim|role|layout_ref|title|speaker_notes|key_evidence|evidence_refs)\s*\}',line):
                self.err('notes line '+str(n),'unfilled variable')
        self.data=dict(headings=actual,references=sorted(refs))
    def deck(self,path,c,doc,basic):
        d=inspect(path,basic)
        self.data=d
        count=d['slide_count']
        r=doc['result'] if doc is not None else {}
        if not count:self.err('slides','empty presentation')
        if doc is not None and count!=len(r['slides']):self.err('slides','count differs from result')
        cap=limit(c,r)
        if type(cap) is int and count>cap:self.err('slides','exceeds cap '+str(cap))
        for s in d['slides']:
            loc='S%02d'%s['page']
            if not s['chars'] and not s['pictures'] and not s['tables']:self.err(loc,'no text, picture or table')
            if s['chars']>420:self.warn(loc,'visible text exceeds 420 characters')
            if s['min_pt'] is not None and s['min_pt']<10:self.warn(loc,'explicit font below 10 pt')
            if not s['notes']:self.warn(loc,'speaker notes not found')

class PathProblem(Exception):pass

def path_of(s):
    p=Path(s)
    if not p.is_file():raise PathProblem('not a file: '+str(p))
    return p

def load(s):
    return json.loads(path_of(s).read_text(encoding='utf-8-sig'))

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='cmd',required=True)
    for name in ('env','template','result','notes','deck'):
        a=sub.add_parser(name)
        if name!='env':a.add_argument('file')
        if name in ('template','deck'):a.add_argument('--basic',action='store_true',help='OOXML without optional libraries')
        if name in ('result','deck'):a.add_argument('--case')
        if name=='notes':a.add_argument('result')
        if name=='deck':a.add_argument('--result')
        a.add_argument('-o','--out')
    args=parser.parse_args()
    rev=Review()
    code=0
    try:
        cmd=args.cmd
        c=load(args.case) if getattr(args,'case',None) else {}
        if not isinstance(c,dict):raise ValueError('case must be an object')
        if cmd=='env':rev.data=environment()
        elif cmd=='template':rev.data=inspect(path_of(args.file),args.basic)
        elif cmd=='result':rev.result(load(args.file),c)
        elif cmd=='notes':rev.notes(path_of(args.file).read_text(encoding='utf-8-sig'),load(args.result))
        else:rev.deck(path_of(args.file),c,load(args.result) if args.result else None,args.basic)
        code=int(bool(rev.errors))
    except (PathProblem,json.JSONDecodeError,PermissionError) as e:
        rev.err(type(e).__name__,str(e));code=2
    except Exception as e:
        rev.err(getattr(args,'file',cmd),type(e).__name__+': '+str(e));code=1
    raw=json.dumps(dict(command=cmd,exit_code=code,error_count=len(rev.errors),
                  warning_count=len(rev.warnings),errors=rev.errors,warnings=rev.warnings,
                  data=rev.data),ensure_ascii=False,indent=2)+'\n'
    if args.out:
        try:
            out=Path(args.out)
            if any(out.resolve()==Path(t).resolve() for t in (getattr(args,k,None) for k in ('file','case','result')) if t):
                raise OSError('report must not overwrite an input')
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(raw,encoding='utf8')
        except OSError as e:
            print(str(e),file=sys.stderr);return 2
    else:sys.stdout.buffer.write(raw.encode('utf8'))
    return code

if __name__=='__main__':sys.exit(main())

