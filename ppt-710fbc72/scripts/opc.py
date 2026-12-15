"""OPC package primitives. Geometry uses integer EMU and path identities, never display names."""
from pathlib import Path
from xml.etree import ElementTree as E
import hashlib, posixpath as pos, zipfile, json, os, re, tempfile, io
from urllib.parse import unquote

NS = dict(p="http://schemas.openxmlformats.org/presentationml/2006/main",
          a="http://schemas.openxmlformats.org/drawingml/2006/main",
          r="http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          rel="http://schemas.openxmlformats.org/package/2006/relationships",
          ct="http://schemas.openxmlformats.org/package/2006/content-types",
          c="http://schemas.openxmlformats.org/drawingml/2006/chart")
for k,v in NS.items():
    E.register_namespace(k,v)
PRES='ppt/presentation.xml'
CT='[Content_Types].xml'
PT=12700
def tag(t):
    ns,name=t.split(':')
    return '{'+NS[ns]+'}'+name
def node(t,**kw): return E.Element(tag(t),{k:str(v) for k,v in kw.items()})
def sub(x,t,**kw):
    n=node(t,**kw); x.append(n); return n
def one(x,s): return x.find(s,NS) if x is not None else None
def many(x,s): return x.findall(s,NS) if x is not None else []
def local(x): return x.tag.split('}')[-1]
def xml(b):
    if b'<!DOCTYPE' in b: raise ValueError('DTD unsupported')
    for _,(prefix,uri) in E.iterparse(io.BytesIO(b),events=('start-ns',)):
        if prefix and not re.fullmatch('ns[0-9]+',prefix) and prefix not in NS:
            E.register_namespace(prefix,uri)
    return E.fromstring(b)
def enc(n):
    # Preserve declarations referenced only by compatibility metadata.
    b=E.tostring(n,encoding='utf-8',xml_declaration=True)
    used=set(re.findall(rb'(?:Ignorable|Requires)="([^"]+)"',b))
    for names in used:
        for k in names.split():
            if b'xmlns:'+k+b'=' not in b:
                uri=next((u for u,p in E._namespace_map.items() if p==k.decode()),None)
                if uri:
                    i=b.index(b'>',b.index(b'?>')+2)
                    b=b[:i]+b' xmlns:'+k+b'="'+uri.encode()+b'"'+b[i:]
    # LibreOffice's OPC reader requires default namespaces for these two roots.
    for pre in ('rel','ct'):
        if n.tag.startswith('{'+NS[pre]+'}'):
            b=b.replace(('xmlns:'+pre+'=').encode(),b'xmlns=').replace(('<'+pre+':').encode(),b'<').replace(('</'+pre+':').encode(),b'</')
    return b
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):return sha(Path(p).read_bytes())
def atomic(p,b):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:f.write(b)
    os.replace(f.name,p)
def dump(p,x):atomic(p,(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode())
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def safe(root,name):
    p=(Path(root)/name).resolve()
    if not p.is_relative_to(Path(root).resolve()): raise ValueError('path outside input: '+str(name))
    return p
def pack(p):
    with zipfile.ZipFile(p) as z:
        names=[n for n in z.namelist() if not n.endswith('/')]
        if len(names)!=len(set(names)) or any(pos.normpath(n)!=n or n.startswith(('/','../')) for n in names):
            raise ValueError('ambiguous package names')
        return {n:z.read(n) for n in names}
def save(p,d):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for n,v in d.items():z.writestr(n,v)
    atomic(p,b.getvalue())
def rp(n):return pos.join(pos.dirname(n),'_rels',pos.basename(n)+'.rels')
def rels(d,n):return xml(d[rp(n)]) if rp(n) in d else node('rel:Relationships')
def absolute(n,t):return pos.normpath(pos.join(pos.dirname(n),unquote(t))).lstrip('/')
def relative(n,t):return pos.relpath(t,pos.dirname(n))
def links(d,n,kind=None):
    return {e.get('Id'):absolute(n,e.get('Target')) for e in rels(d,n)
            if e.get('TargetMode')!='External' and (not kind or e.get('Type').endswith('/'+kind))}
def target(d,n,kind):
    out=list(links(d,n,kind).values())
    if len(out)!=1: raise ValueError(f'{n}: expected one {kind}, got {len(out)}')
    return out[0]
def bind(rs,n,t,kind):
    used={x.get('Id') for x in rs}; i=1
    while 'rId%d'%i in used:i+=1
    rid='rId%d'%i
    sub(rs,'rel:Relationship',Id=rid,Type=NS['r']+'/'+kind,Target=relative(n,t))
    return rid
def order(d):
    ids=links(d,PRES,'slide')
    return [ids[x.get(tag('r:id'))] for x in many(xml(d[PRES]),'p:sldIdLst/p:sldId')]
def canvas(d):
    size=one(xml(d[PRES]),'p:sldSz')
    w,h=int(size.get('cx')),int(size.get('cy'))
    if min(w,h)<=0:raise ValueError('invalid canvas')
    return [w,h]
def tid(x):
    n=one(x,'.//p:cNvPr')
    return n.get('id') if n is not None else None
def label(x):
    n=one(x,'.//p:cNvPr')
    return n.get('name','') if n is not None else ''
def shapes(x):
    return [s for s in many(x,'p:cSld/p:spTree/*') if local(s) in ('sp','pic','graphicFrame','cxnSp','grpSp','contentPart','AlternateContent')]
def text(x):
    return '\n'.join(''.join(t.text or '' for t in p.iter(tag('a:t'))) for p in x.iter(tag('a:p'))).strip()
def placeholder(x):
    ph=one(x,'./*/p:nvPr/p:ph')
    if ph is None:return None
    return dict(idx=int(ph.get('idx','0')),type=ph.get('type','obj'),name=label(x))
def transform(s):
    for p in ('p:spPr/a:xfrm','p:xfrm','p:grpSpPr/a:xfrm'):
        n=one(s,p)
        if n is not None:return n
def box(x):
    a=transform(x); o=one(a,'a:off'); e=one(a,'a:ext')
    if o is not None and e is not None:
        return [int(o.get('x')),int(o.get('y')),int(e.get('cx')),int(e.get('cy'))]
def move(x,rect):
    a=transform(x)
    if a is None:
        pr=one(x,'p:spPr')
        if pr is None:raise ValueError('shape has no transform '+label(x))
        a=node('a:xfrm');pr.insert(0,a)
    for k,attrs in [('a:off',dict(x=rect[0],y=rect[1])),('a:ext',dict(cx=rect[2],cy=rect[3]))]:
        t=one(a,k)
        if t is None:t=sub(a,k)
        t.attrib.update({k:str(round(v)) for k,v in attrs.items()})
def typ(x):
    for k in ('a:tbl','c:chart','a:videoFile','a:audioFile'):
        if one(x,'.//'+k) is not None:return k.split(':')[1]
    return local(x)
def notes(d,n):
    parts=list(links(d,n,'notesSlide').values())
    if not parts:return ''
    return '\n'.join(text(s) for s in shapes(xml(d[parts[0]])) if (placeholder(s) or {}).get('type')=='body').strip()
def protected(d):
    return {n:sha(b) for n,b in d.items() if n.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/'))}
def theme(d,m):
    parts=list(links(d,m,'theme').values())
    if not parts:return {}
    x=xml(d[parts[0]])
    colors={local(k):k[0].get('lastClr',k[0].get('val')) for k in many(x,'.//a:clrScheme/*') if len(k)}
    fonts={}
    for kind in ('majorFont','minorFont'):
        fonts[kind]={a.get('script',local(a)):a.get('typeface') for a in many(x,'.//a:'+kind+'/*') if a.get('typeface') and (local(a) in ['latin','ea'] or a.get('script') in ['Hans','Hant','Jpan'])}
    return dict(part=parts[0],colors=colors,fonts=fonts)
def region(w,h,obstacles):
    left,top,right,bottom=.052*w,.055*h,.948*w,.94*h
    for x,y,b,c in obstacles:
        if c<h*.26 and b<w*1.1:
            if y+c<h*.24:top=max(top,y+c+.01*h)
            if y>h*.76:bottom=min(bottom,y-.01*h)
        if c>h*.38 and b<w*.22:
            if x+b<w*.22:left=max(left,x+b+.012*w)
            if x>w*.78:right=min(right,x-.012*w)
    return [round(left),round(top),round(right-left),round(bottom-top)]
def family(k):
    return 'title' if k in ('title','ctrTitle') else 'body' if k in ('obj','body','subTitle') else k
def slots(x,parent=()):
    rows=[]
    for s in shapes(x):
        ph=placeholder(s)
        if ph is None:continue
        bytype=[r for r in parent if family(r['type'])==family(ph['type'])]
        inherited=next((r for r in bytype if r['idx']==ph['idx']),next(iter(bytype),{}))
        rows.append(dict(**ph,box=box(s) or inherited.get('box'),inherited=box(s) is None))
    return rows
def luminance(rgb):
    channels=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb]
    return sum(x*y for x,y in zip(channels,(.2126,.7152,.0722)))
def contrast(a,b):
    return (max(a,b)+.05)/(min(a,b)+.05)
def palette(colors,mapping):
    out={}
    for key in ('bg1','tx1','accent1','dk2','lt2'):
        val=colors.get(mapping.get(key,key),'')
        if val and re.fullmatch('[0-9a-fA-F]{6}',val):out[key]=luminance([c/255 for c in bytes.fromhex(val)])
    return out
def inspect(d):
    w,h=canvas(d)
    info=dict(size=[w,h],masters={},layouts={},sample_slides=order(d),protected=protected(d))
    paths=links(d,PRES,'slideMaster')
    for mi,el in enumerate(many(xml(d[PRES]),'p:sldMasterIdLst/p:sldMasterId'),1):
        m=paths[el.get(tag('r:id'))];mx=xml(d[m]);ms=slots(mx)
        info['masters'][m]=dict(theme=theme(d,m),slots=ms,name=one(mx,'p:cSld').get('name',''))
        ids=links(d,m,'slideLayout')
        for li,ref in enumerate(many(mx,'p:sldLayoutIdLst/p:sldLayoutId'),1):
            path=ids[ref.get(tag('r:id'))];lx=xml(d[path])
            if target(d,path,'slideMaster')!=m:raise ValueError('inconsistent layout master')
            items=slots(lx,ms)
            fixed=[dict(name=label(s),box=box(s),kind=typ(s)) for s in (shapes(mx) if lx.get('showMasterSp')!='0' else [])+shapes(lx) if not placeholder(s) and box(s)]
            edges=[p for p in items if p['type'] in ['dt','ftr','sldNum','hdr']]
            area=region(w,h,[r['box'] for r in fixed+edges if r.get('box')])
            mapping=dict(getattr(one(mx,'p:clrMap'),'attrib',{}))
            ov=one(lx,'p:clrMapOvr/a:overrideClrMapping')
            if ov is not None:mapping.update(ov.attrib)
            pal=palette(info['masters'][m]['theme'].get('colors',{}),mapping)
            info['layouts'][path]=dict(master=m,palette=pal,key=f'M{mi}L{li}',name=one(lx,'p:cSld').get('name',''),type=lx.get('type','custom'),slots=items,usable=area,fixed=fixed,furniture=edges)
    if not info['layouts']:raise ValueError('template has no layouts')
    return info
def choose(info,page):
    style=page.get('layout','bullets')
    need=page.get('layout_key')
    candidates=[]
    for path,lay in info['layouts'].items():
        if need and need not in (path,lay['name'],lay['key']):continue
        kinds=[p['type'] for p in lay['slots'] if p['box']]
        body=sum(k in ('obj','body') for k in kinds)
        score=8*('title' in kinds or 'ctrTitle' in kinds)
        if style in ('title','closing'):score+=14*('ctrTitle' in kinds)+9*('subTitle' in kinds)
        elif style=='section':score+=15*(lay['type']=='secHead')
        elif style in ('two-col','bullets+figure'):score+=10*min(body,2)+3*('pic' in kinds)
        elif style in ('table','figure','blank','objects'):score+=10*(lay['type']=='titleOnly')+2*('pic' in kinds)
        else:score+=12*(body==1)+3*(body>0)-5*('ctrTitle' in kinds)
        candidates.append((score,path))
    if not candidates or (need and len(candidates)>1):raise ValueError('unknown/ambiguous layout '+str(need))
    return max(candidates,key=lambda row:row[0])[1]
def inherited(s,lay):
    ph=placeholder(s)
    slot=next((i for i in lay['slots'] if ph and i['idx']==ph['idx']),None)
    return box(s) or (slot or {}).get('box')
