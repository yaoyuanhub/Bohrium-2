"""Scoped edits on original XML. Offline; no image reconstruction."""
from pathlib import Path
from urllib.parse import quote,unquote
import base64,zlib,re,json,copy
import _svg_edit as se
import figure_inputs as fi
from _publication import digest,write

def tag(e):return se._ln(e.tag) if isinstance(e.tag,str) else ''

def pages(root):
    if tag(root)=='mxGraphModel':return [(None,root,False)]
    result=[]
    for d in root.iter('diagram'):
        model=d.find('mxGraphModel')
        if model is None:
            body=unquote(zlib.decompress(base64.b64decode((d.text or '').strip()),-15).decode())
            result.append((d,se._pb(body.encode())[1],True))
        else:result.append((d,model,False))
    if not result:raise ValueError('empty document')
    return result

def one(hits):
    if len(hits)!=1:raise ValueError('missing or ambiguous target')
    return hits[0]

def page_number(ps,selector):
    if selector is None:return one(list(range(len(ps))))
    if type(selector)==int:
        if 0<=selector<len(ps):return selector
        raise ValueError('invalid page index')
    if not isinstance(selector,str) or not selector:raise ValueError('invalid page')
    return one([i for i,(d,*_) in enumerate(ps) if d is not None and selector in (d.get('id'),d.get('name'))])

def _text(el):return ''.join(el.itertext())

def _find(scope,uid):
    return one([e for e in scope.iter() if e.get('id')==uid and uid])

def _svg_target(root,p):
    scope=_find(root,p['layer']) if p.get('layer') else root
    if p.get('id'):e=_find(scope,p['id'])
    elif p['attr']=='text':
        e=one([t for t in scope.iter() if tag(t)==p.get('tag','text') and _text(t)==p['before']])
    else:raise ValueError('need unique id')
    parents={c:t for t in root.iter() for c in t}
    a=e
    while a is not None:
        if tag(a) in ('defs','marker','pattern','style','linearGradient','symbol','clipPath') or a.get('display')=='none' or a.get('visibility')=='hidden':
            raise ValueError('shared definition or hidden target')
        a=parents.get(a)
    return e

def _after(p):
    if 'datum' not in p:return str(p['after'])
    if 'after' in p:raise ValueError('use datum once')
    d=p['datum']
    if p['attr']=='fill':
        if d['state']!='number' or p['scale']['clipped']:raise ValueError('need an explicit native missing or clipping key')
        return fi.paint(d,p['scale'])
    if p['attr'] not in ('text','label','value'):raise ValueError('unsupported numeric channel')
    return str(p.get('prefix',''))+fi.display(d,p.get('precision',2))+str(p.get('suffix',''))

def _change(root,ps,p):
    if not p.get('ref') or p.get('allowed_side_effects') or p.get('op','set')!='set':
        raise ValueError('each dependency needs its own supported, sourced patch')
    k=p['attr'];after=_after(p)
    if str(p['before'])==after:raise ValueError('no change')
    if ps:
        ix=page_number(ps,p.get('page'));m=ps[ix][1]
        cells=[e for e in m.find('root') if tag(e) in ('object','UserObject','mxCell') and
               p['id'] in (e.get('id'),e.find('mxCell').get('id') if e.find('mxCell') is not None else None) and p['id']]
        e=one(cells)
        if k in ('value','label'):k='value' if tag(e)=='mxCell' else 'label'
        elif k=='style':e=e if tag(e)=='mxCell' else e.find('mxCell')
        else:raise ValueError('unsupported cell attribute')
        if e.get(k,'')!=p['before']:raise ValueError('wrong old value')
        e.set(k,after)
        return ix
    if p.get('page') is not None:raise ValueError('SVG has no draw.io page')
    e=_svg_target(root,p)
    if k=='text':
        if tag(e) not in ('text','tspan') or _text(e)!=p['before'] or '\n' in after:raise ValueError('wrong old text or multiline replacement')
        structure=lambda x:[(tag(t),dict(t.attrib)) for t in x.iter()]
        shape=structure(e);se.set_text(e,after)
        if shape!=structure(e) or _text(e)!=after:raise ValueError('text layout changed')
    else:
        if k not in ('fill','stroke','marker-end','marker-start','stroke-dasharray','x','y','font-size','font-weight'):raise ValueError('unsupported SVG property')
        if e.get(k)!=p['before'] or re.search(r'(?:^|;)\s*'+re.escape(k)+r'\s*:',e.get('style','')):raise ValueError('wrong old value or inline override')
        if k.startswith('marker-'):
            match=re.fullmatch(r'url\(#([-\w.]+)\)',after)
            if after!='none' and (not match or tag(_find(root,match[1]))!='marker'):raise ValueError('select a defined marker')
            if tag(e) not in ('path','line','polyline','polygon'):raise ValueError('target a single stroke')
        elif 'url(' in after:raise ValueError('supply a local solid color')
        e.set(k,after)
    return None

def _execute(raw,plan):
    tree,root=se._pb(raw)
    ps=[] if tag(root)=='svg' else pages(root)
    applied=[];skipped=[];touched=set()
    # Resolve every selector against the immutable source first.
    for i,p in enumerate(plan):
        try:
            trial=se._pb(raw)[1]
            _change(trial,pages(trial) if ps else [],p)
            if not ps:
                # Bind id-less text to its original position and never reselect a different label.
                orig=se._pb(raw)[1]
                if list(orig.iter()).index(_svg_target(orig,p))!=list(root.iter()).index(_svg_target(root,p)):
                    raise ValueError('selector drift')
            prior=copy.deepcopy(root)
            snapshot=(prior,pages(prior) if ps else [])
            for j in touched:
                if ps[j][2]:snapshot[1][j]=(snapshot[1][j][0],copy.deepcopy(ps[j][1]),True)
            try:ix=_change(root,ps,p)
            except Exception:
                root,ps=snapshot
                tree=se._ET.ElementTree(root)
                raise
            if ps:touched.add(ix)
            applied.append(dict(p,op='set',page_index=ix,resolved=_after(p)))
        except Exception as ex:skipped.append(dict(index=i,req_id=p.get('req_id'),id=p.get('id'),reason=str(ex)))
    for ix in touched:
        d,m,z=ps[ix]
        if z:
            co=zlib.compressobj(9,zlib.DEFLATED,-15)
            payload=quote(se._ET.tostring(m,encoding='utf-8').decode(),safe="~()*!.'").encode()
            d.text=base64.b64encode(co.compress(payload)+co.flush()).decode()
    return se._ser(tree,raw) if applied else raw,applied,skipped,sorted(touched)

def _canonical(raw):
    root=se._pb(raw)[1]
    if tag(root)!='svg':
        for d,m,z in pages(root):
            if z:d.text=None;d.append(m)
    def signature(e):
        return (tag(e) or str(e.tag),sorted(e.attrib.items()),e.text,e.tail,tuple(signature(c) for c in e))
    return signature(root)

def apply_patches(original,patches,staging,record_path):
    src,out,log=map(Path,(original,staging,record_path))
    if len({p.resolve() for p in (src,out,log)})<3:raise ValueError('separate input, output and record')
    plan=json.loads(json.dumps(list(patches),allow_nan=False))
    raw=src.read_bytes()
    record=dict(protocol='scoped-v1',original=digest(src),plan=plan)
    write(log,record)
    data,ops,skipped,pg=_execute(raw,plan)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(data)
    if _canonical(out.read_bytes())!=_canonical(data):raise IOError('staged content changed')
    record.update(operations=ops,skipped=skipped,pages=pg)
    write(log,record)
    return record

def review(original,edited,log,inputs):
    r=dict(blockers=[],warnings=[],uncertainty=[],page_index=0,coverage=[],unsafe=False)
    if not original:return r
    def flag(reason):r['blockers'].append(dict(code='EDIT_SCOPE',detail=reason,penalty=4))
    try:
        rec=json.loads(Path(log).read_bytes()) if log else {}
        if rec.get('protocol')!='scoped-v1':
            flag('legacy diff lacks an advance edit scope; verify changes manually')
            return r
        if digest(original)!=rec['original']:raise ValueError('original changed')
        expected,ops,skip,pg=_execute(original.read_bytes(),rec['plan'])
        if _canonical(expected)!=_canonical(edited.read_bytes()) or ops!=rec['operations'] or skip!=rec['skipped']:raise ValueError('unauthorized XML differences or log mismatch')
        if not ops:flag('no applied edits')
        if pg:r['page_index']=pg[0]
        if len(pg)>1:flag('preview covers one of several changed pages')
        cache={}
        for p in ops:
            if 'datum' in p:
                fi.verify(p['datum'],inputs,cache)
                if p['attr']=='fill' and p['resolved']!=fi._color(p['datum']['value'],p['scale']):raise ValueError('wrong quantitative fill')
            if p['attr'].startswith('marker-') or p['attr']=='style':
                r['uncertainty'].append(str(p['id'])+' confirm endpoints, condition and legend against '+str(p['ref']))
            if p.get('req_id'):r['coverage'].append(dict(req_id=p['req_id'],status='applied',id=p.get('id'),page=p['page_index']))
        for x in skip:
            flag(str(x));r['coverage'].append(dict(x,status='omitted'))
        r.update(verified=len(ops),full_structure=True)
    except Exception as ex:
        r['unsafe']=True;flag(str(ex))
    return r
