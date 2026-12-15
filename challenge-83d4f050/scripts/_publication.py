"""One case, one coherent set. A single writer owns the output directory."""
from pathlib import Path, PurePosixPath
import hashlib, json, os, shutil, tempfile
import xml.etree.ElementTree as ET

FORMATS = ('svg','drawio','png','pdf')
RESERVED = ('edit_record.json','result.json')

def relative(value):
    if not isinstance(value,str) or not value or value!=value.strip():
        raise ValueError('invalid name')
    if any(c in value for c in '\\:*?"<>|\n\r\t') or any(
            x in ('','.','..') or x.endswith(('.', ' ')) for x in value.split('/')):
        raise ValueError('unsafe path '+value)
    return PurePosixPath(value).as_posix()

def resolve_contract(case, order):
    """File requirements only. Schema projection stays in _delivery.project."""
    plan={'items':[], 'issues':[]}
    def issue(x):plan['issues'].append(str(x))
    def add(fmt, name=None, role=None):
        fmt=str(fmt or '').lower().lstrip('.')
        if name is not None:
            name=relative(name)
            if name in RESERVED:return
            ext=Path(name).suffix[1:].lower()
            if not fmt:fmt=ext
            if ext!=fmt:raise ValueError('extension mismatch '+name)
        if fmt not in FORMATS:raise ValueError('unresolved file format '+fmt)
        if name and any("/" in name and name.split("/")[0].casefold()==r for r in RESERVED):raise ValueError("metadata path conflict")
        if name and any(v['name'] and (v['name'].casefold()==name.casefold() or v['name'].casefold().startswith(name.casefold()+"/") or name.casefold().startswith(v['name'].casefold()+"/")) for v in plan['items']):
            raise ValueError('duplicate path '+name)
        plan['items'].append(dict(format=fmt,name=name,role=role))
    def parse(v,fmt='',role=None):
        try:
            if isinstance(v,list):
                for it in v:parse(it,fmt,role)
            elif isinstance(v,dict):
                if set(v)&{'format','filename','path','file','name','type'}:
                    name=next((v[k] for k in ('path','filename','file','name') if k in v),None)
                    parse(name if name is not None else True,v.get('format',fmt or v.get('type','')),v.get('role',role))
                else:
                    for key,val in v.items():
                        if str(key).lower() in FORMATS:parse(val,str(key).lower(),role)
                        elif key in RESERVED or val in RESERVED:continue
                        else:parse(val,role=key)
            elif isinstance(v,str):
                if v.lower() in FORMATS:
                    if fmt and fmt.lower()!=v.lower():issue("conflicting format "+fmt+" / "+v)
                    else:add(fmt or v,None,role)
                elif not fmt and ' ' in v:issue('use explicit path descriptor: '+v)
                else:add(fmt,v,role)
            elif v is True:add(fmt,None,role)
            elif v is not False:issue('unresolved deliverable '+str(role or fmt))
        except (TypeError,ValueError) as ex:issue(ex)
    for obj in (case,order):
        if isinstance(obj,dict) and obj.get('required_deliverables'):parse(obj['required_deliverables'])
    if isinstance(order,dict):
        for key in ("outputs","figures"):
            for obj in order.get(key,[]) if isinstance(order.get(key),list) else []:
                if isinstance(obj,dict) and obj.get("required_deliverables"):
                    parse(obj["required_deliverables"],role=obj.get("role") or obj.get("id"))
    return plan

def select(plan,stem,source,role=None,extra=False):
    names,issues={},list(plan['issues'])
    for fmt in FORMATS:
        choices=[v for v in plan['items'] if v['format']==fmt]
        if fmt=='drawio' and source!='drawio' and not extra:
            if choices:issues.append('missing editable drawio')
            continue
        if fmt=='svg' and source=='drawio' and not choices:continue
        if len(choices)>1:
            hit=[v for v in choices if v['role'] and v['role']==role]
            issues.append('multiple '+fmt+' roles; outstanding '+str([v for v in choices if v not in hit]))
            if len(hit)!=1:continue
            choices=hit
        names[fmt]=relative((choices[0]['name'] if choices else None) or stem+'.'+fmt)
    return names,issues

def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else hashlib.sha256(f.read()).hexdigest()

def snapshot(d):
    return {p.relative_to(d).as_posix():digest(p) for p in sorted(d.rglob('*')) if p.is_file() and not p.is_symlink()}

def read(p):
    try:return json.loads(p.read_text('utf8'))
    except (OSError,ValueError):return {}

def write(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def atomic_json(p,obj):
    f=p.with_suffix('.new')
    write(f,obj)
    os.replace(f,p)

def reopen(path):
    ext=path.suffix.lower()
    if ext in ('.drawio','.svg'):
        root=ET.parse(path).getroot()
        if root.tag.split('}')[-1] not in (('svg',) if ext=='.svg' else ('mxfile','mxGraphModel')):
            raise ValueError('unexpected source root')
    if ext=='.png':
        from PIL import Image
        with Image.open(path) as f:f.load()
    if ext=='.pdf':
        try:import fitz
        except ImportError:
            from pypdf import PdfReader
            assert len(PdfReader(str(path)).pages)>0
        else:
            with fitz.open(path) as f:
                if not f.is_pdf or not len(f):raise ValueError('empty PDF')
                f[0].get_pixmap(matrix=fitz.Matrix(.15,.15))
    if ext=='.json':json.loads(path.read_bytes())

def publish(out,work,batch,previous,replace=os.replace):
    """Stage on target volume. Roll back caught exceptions including a failed final swap."""
    out.mkdir(exist_ok=True,parents=True)
    current=snapshot(batch)
    assert 'result.json' in current
    for n in current:reopen(batch/n)
    names=set(current)|set(previous)
    for n in names:
        p=out/relative(n)
        if p.resolve()!=out.resolve()/n or p.is_symlink():raise ValueError('unsafe target '+n)
    backup=Path(tempfile.mkdtemp(prefix='rollback-',dir=work))
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.pending-') as td:
        tmp=Path(td)
        for n,h in current.items():
            (tmp/n).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(batch/n,tmp/n)
            if digest(tmp/n)!=h:raise IOError('staged digest '+n)
        for n in names:
            if (out/n).is_file():
                (backup/n).parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(out/n,backup/n)
        changed=[]
        try:
            for n in sorted(names,key=lambda name:(name=='result.json',name)):
                dest=out/n
                dest.parent.mkdir(exist_ok=True,parents=True)
                if n in current:replace(tmp/n,dest)
                elif dest.is_file():dest.unlink()
                changed.append(n)
            if any(digest(out/n)!=h for n,h in current.items()):raise IOError('delivery digest')
        except BaseException:
            for n in reversed(changed):
                if (backup/n).is_file():shutil.copyfile(backup/n,out/n)
                else:(out/n).unlink(missing_ok=True)
            raise
    return current

def scope(inputs,case,order,plan,original):
    data=[case,order,plan,digest(original) if original and original.is_file() else None]
    if inputs and inputs.is_dir():data.append(snapshot(inputs))
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def identity(scope_key,source,manifest,build,changes,extra):
    return dict(scope=scope_key,source=source,manifest=manifest,
                build=digest(build) if build and Path(build).is_file() else None,
                changes=digest(changes) if changes and changes.is_file() else None,extra=extra)

def intact(out,state):
    return bool(state.get('files')) and all((out/relative(n)).is_file() and digest(out/n)==h for n,h in state['files'].items())

def seal(out,work,state,key,preview):
    if not intact(out,state) or state.get('key')!=key or not state.get('preview') or not preview.is_file() or digest(preview)!=state['preview']:
        print('[REVIEW_REQUIRED] stale input, source, declaration or preview; run checkpoint')
        return 3,dict(promoted=False)
    batch=Path(tempfile.mkdtemp(prefix='seal-',dir=work))
    for n in state['files']:
        (batch/n).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(out/n,batch/n)
    obj=read(batch/'result.json')
    er=read(batch/'edit_record.json')
    er['preview_sha256']=state['preview']
    er['preview_checked']=True
    cc=obj.get('compliance_checks')
    if isinstance(cc,dict) and 'multimodal_preview_checked' in cc:cc['multimodal_preview_checked']=True
    write(batch/'edit_record.json',er)
    write(batch/'result.json',obj)
    state['files']=publish(out,work,batch,state['files'])
    state['sealed']=True
    atomic_json(work/'.published.json',state)
    print('[FINAL_LOCKED_STOP_NOW]',obj.get('status'))
    return 0,dict(promoted=True,fast_sealed=True,result=obj)
