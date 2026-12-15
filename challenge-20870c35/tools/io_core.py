"""Shared, standard-library only. Transactions own only the named files."""
from pathlib import Path
import os, tempfile, hashlib, json
from decimal import Decimal
from uuid import uuid4

def pairs(seq):
    out={}
    for k,v in seq:
        if k in out:
            raise ValueError(f'duplicate JSON key: {k}')
        out[k]=v
    return out

def invalid(x):
    raise ValueError('invalid JSON number '+x)

def parse(text):
    return json.loads(text,object_pairs_hook=pairs,parse_float=Decimal,parse_constant=invalid)

def read(file):
    try:
        return parse(Path(file).read_text(encoding='utf-8-sig'))
    except Exception as exc:
        raise ValueError(f'{file}: {exc}') from exc

def encode(x,level=0,compact=False):
    # Preserve input decimals as JSON numbers without a binary float round trip.
    if isinstance(x,Decimal):
        if not x.is_finite(): raise ValueError('nonfinite decimal')
        return str(x)
    if isinstance(x,(list,dict)) and x:
        pad='' if compact else '\n'+'  '*(level+1)
        def nextval(v):return encode(v,level+1,compact)
        if isinstance(x,list):
            a,b,parts='[',']',[nextval(v) for v in x]
        else:
            a,b,parts='{','}',[nextval(k)+': '+nextval(x[k]) for k in sorted(x)]
        return a+pad+(','+pad).join(parts)+pad[:-2]+b
    return json.dumps(x,ensure_ascii=False,allow_nan=False)

def dump(x):return encode(x)+'\n'
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def nonempty(x):return isinstance(x,str) and bool(x.strip())
def norm(x):return ' '.join(str(x or '').split())
def decimal(x):
    try:
        if isinstance(x,bool):return None
        v=Decimal(str(x))
        if v.is_finite():return v
    except ArithmeticError:pass

def positive(s):
    v=int(s)
    if v<=0:raise ValueError('expected positive integer')
    return v

def safe_dest(dst,protected=()):
    dst=Path(dst)
    if dst.is_symlink() or (dst.exists() and not dst.is_file()):
        raise ValueError(f'unsafe destination {dst}')
    for p in protected:
        if p and (Path(p).resolve()==dst.resolve() or
                  (dst.exists() and Path(p).exists() and dst.samefile(p))):
            raise ValueError(f'path conflict: {dst}')
    return dst

def safe_report(path,protected=()):
    p=safe_dest(path,protected)
    reserved={'presentation.pptx','presentation.pdf','result.json','talk_plan.json','qa.json',
              'source_inventory.json','evidence_ledger.json','evidence_map.json','evidence_matrix.json',
              'speaker_notes.md','qa.md','backup_slides.md','editorial_decisions.md','change_log.jsonl'}
    if p.name.lower() in reserved or p.suffix.lower() in ('.pptx','.png','.pdf'):
        raise ValueError(f'report conflicts with artifact: {p}')
    return p

def publish(items,remove=(),protected=()):
    """Stage beside each target, including when system temporary storage is on another drive."""
    payload=list(items.items())+[(p,None) for p in remove]
    paths=[]; pending={}; backups={}; changed=[]
    try:
        for p,data in payload:
            p=safe_dest(p,[*protected,*paths])
            paths.append(p)
            if data is None:continue
            p.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
                pending[p]=Path(f.name)
                f.write(data.encode('utf8') if isinstance(data,str) else data)
                f.flush();os.fsync(f.fileno())
        if len(paths)==1 and pending:
            os.replace(pending[paths[0]],paths[0])
            return
        for p in paths:
            if p.exists():
                bak=p.with_name('.prior-'+uuid4().hex)
                os.replace(p,bak)
                backups[p]=bak
            if p in pending:
                os.replace(pending[p],p)
                changed.append(p)
    except Exception as exc:
        issues=[]
        for p in reversed(paths):
            try:
                if p in backups:os.replace(backups[p],p)
                elif p in changed:p.unlink(missing_ok=True)
            except Exception as e:issues.append(f'{p} from {backups.get(p)}: {e}')
        if issues:raise RuntimeError(f'{exc}; restore failed: {issues}') from exc
        raise
    finally:
        for p in pending.values():p.unlink(missing_ok=True)
    for p in backups.values():p.unlink(missing_ok=True)

def write(p,data,protected=()):
    publish({Path(p):dump(data)},protected=protected)

CHECKS=('claims_sources','notes','layout_text','images_fonts','export_consistency')
