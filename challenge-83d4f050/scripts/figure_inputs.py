"""Turn a selected source column into editable geometry and an auditable locator."""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import csv, json, math, re
import xml.etree.ElementTree as ET
from _publication import relative, digest

def _source(root,file):
    root=Path(root).resolve()
    p=(root/relative(file)).resolve()
    if not p.is_relative_to(root) or not p.is_file():raise ValueError('source outside input or absent')
    return p

def _raw(x):
    return '' if x is None else str(x)

def _matrix(path,sheet,levels):
    if path.suffix.lower() in ('.csv','.tsv'):
        if sheet is not None:raise ValueError('unexpected sheet')
        rows=[]
        with path.open(encoding='utf-8-sig',newline='') as f:
            rd=csv.reader(f,delimiter='\t' if path.suffix.lower()=='.tsv' else ',')
            start=1
            for row in rd:
                rows.append((start,row))
                start=rd.line_num+1
        return rows,set(),None
    if path.suffix.lower()!='.xlsx':raise ValueError('use csv/tsv/xlsx')
    import openpyxl
    book=openpyxl.load_workbook(path,data_only=False)
    values=openpyxl.load_workbook(path,data_only=True,read_only=True)
    try:
        if sheet is None:
            if len(book.sheetnames)!=1:raise ValueError('specify a unique worksheet')
            sheet=book.sheetnames[0]
        ws=book[sheet]
        rows=[(i,[_raw(x) for x in row]) for i,row in enumerate(values[sheet].values,1)]
        uncached=set()
        for row in ws:
            for cell in row:
                if cell.data_type=='f' and not rows[cell.row-1][1][cell.column-1]:
                    uncached.add((cell.row,cell.column))
        for merge in ws.merged_cells.ranges:
            if merge.min_row<=levels<merge.max_row:raise ValueError('incomplete merged header')
            if merge.max_row<=levels:
                for r,c in merge.cells:
                    rows[r-1][1][c-1]=rows[merge.min_row-1][1][merge.min_col-1]
        return rows,uncached,sheet
    finally:book.close();values.close()

def _headers(rows,levels):
    if levels<1 or len(rows)<levels:raise ValueError('missing header')
    width=max(len(r) for _,r in rows[:levels])
    return [' / '.join(dict.fromkeys(row[i].strip() for _,row in rows[:levels] if i<len(row) and row[i].strip())) for i in range(width)]

def _column(headers,name):
    if isinstance(name,int) and 0<name<=len(headers):return name-1
    if headers.count(name)!=1:raise ValueError('missing or ambiguous header: '+str(name))
    return headers.index(name)

def _value(raw,missing,formula=False):
    if formula:return 'uncached_formula',None
    text=raw.strip()
    if text in missing:return 'na',None
    if not text:return 'empty',None
    try:
        num=float(text.replace('−','-'))
        if math.isfinite(num):return 'number',num
    except ValueError:pass
    return 'invalid',None

class BoundTable:
    def __init__(self,meta,entries):
        self.meta=meta
        self.entries=entries

    def lookup(self,*key):
        if len(key)!=len(self.meta['keys']):raise ValueError('key arity')
        k=tuple(map(str,key));hits=self.entries.get(k,())
        d=dict(self.meta,row_key=list(k),row=None,raw=None,value=None)
        if len(hits)!=1:
            return dict(d,state='ambiguous' if hits else 'unmatched',rows=[h[0] for h in hits])
        row,raw,state,value=hits[0]
        return dict(d,row=row,raw=raw,state=state,value=value)

def bind_table(index,*,file,keys,metric,where=None,sheet=None,na_tokens=(),unit='',header_rows=1):
    """index is the intake summary or input root. Integer selectors are one-based."""
    summary=index if isinstance(index,dict) else {'input_dir':str(index)}
    path=_source(summary['input_dir'],file)
    cached=next((r for r in summary.get('tables',[]) if r['file']==file and r.get('json_path')),None)
    matrix=None
    if cached and not sheet and header_rows==1 and path.suffix.lower() in ('.csv','.tsv'):
        obj=json.loads(Path(cached['json_path']).read_bytes())
        if obj.get('source_sha256')==digest(path) and 'line_numbers' in obj:
            matrix=[(1,obj['headers']),*zip(obj['line_numbers'],obj['rows'])]
            uncached=set()
    if matrix is None:matrix,uncached,sheet=_matrix(path,sheet,header_rows)
    headers=_headers(matrix,header_rows)
    if not keys or isinstance(keys,str):raise ValueError('pass a list of key columns')
    kk=[_column(headers,x) for x in keys]
    ww={_column(headers,x):str(y) for x,y in (where or {}).items()}
    ci=_column(headers,metric)
    meta=dict(file=file,sheet=sheet,keys=[i+1 for i in kk],column=ci+1,metric=headers[ci],headers=headers,
              condition={str(i+1):v for i,v in ww.items()},unit=unit,na_tokens=sorted(na_tokens),
              transform='identity',header_rows=header_rows)
    entries=defaultdict(list)
    for line,row in matrix[header_rows:]:
        if not any(row):continue
        if len(row)!=len(headers):raise ValueError('ragged row '+str(line))
        if any(row[i]!=v for i,v in ww.items()):continue
        key=tuple(row[i] for i in kk)
        if any(not x.strip() for x in key):continue
        entries[key].append((line,row[ci],*_value(row[ci],na_tokens,(line,ci+1) in uncached)))
    return BoundTable(meta,entries)

def _ready(d):
    if d['state'] not in ('na','number'):raise ValueError(str(d['row_key'])+': '+d['state'])
    if (d['state']=='number')!=(d['value'] is not None):raise ValueError('inconsistent datum')

def Scale(data,*,domain=None,signed=None):
    ds=list(data)
    if not ds:raise ValueError('no data')
    for d in ds:_ready(d)
    keys={(d['metric'],d['unit'],d['transform']) for d in ds}
    if len(keys)!=1:raise ValueError('different units, transforms or metrics')
    metric,unit,transform=keys.pop()
    if signed is None:signed=metric.lower() in ('log2fc','log2foldchange','log2_fc')
    nums=[d['value'] for d in ds if d['state']=='number']
    bound=max(map(abs,nums),default=0.)
    if not signed and any(x<0 for x in nums):raise ValueError('declare signed scale')
    lo,hi=map(float,domain if domain is not None else (-bound if signed else 0.,bound))
    if not math.isfinite(lo+hi) or hi<lo or (signed and lo!=-hi) or (not signed and lo<0) or (hi==lo and (bound or lo)):raise ValueError('invalid domain')
    return dict(metric=metric,unit=unit,transform=transform,domain=[lo,hi],midpoint=0 if signed else None,
                palette='RdBu_r' if signed else 'sequential',missing_style='pat-na-hatch',
                mode='absent' if not nums else 'zero' if not bound and domain is None else 'continuous',
                clipped=any(x<lo or x>hi for x in nums))

def paint(d,s):
    _ready(d)
    if any(d[k]!=s[k] for k in ('unit','metric','transform')):raise ValueError('scale mismatch')
    if d['state']=='na':return 'url(#pat-na-hatch)'
    import bio_canvas as bc
    lo,hi=s['domain'];v=d['value']
    if s['midpoint']==0:return bc.map_rdbu_r(v/hi if hi else 0,1.)[0]
    t=min(1,max(0,(v-lo)/(hi-lo or 1)))
    return bc._hex(247-218*t,251-173*t,255-134*t)

def display(d,precision=2):
    _ready(d)
    return 'NA' if d['state']=='na' else format(d['value'],'.'+str(precision)+'f').replace('-','−')

def add_bound_node(canvas,placement,datum,scale,precision=2):
    from bio_canvas import _sid
    d,s=datum,scale
    fill=paint(d,s)
    text=display(d,precision)
    opts=dict(placement)
    uid=opts['nid']
    opts.setdefault('entity_id','|'.join(d['row_key']))
    opts.setdefault('condition',d['condition'])
    opts.setdefault('source_ref',d['file'] if d['sheet'] is not None else d['file']+'#L'+str(d['row']))
    if any(k in opts for k in ('is_na','log2fc','sublabel','fill','weight')):raise ValueError('do not re-enter values')
    canvas.add_node(**opts,sublabel=text if text!='NA' else None,fill=fill if text!='NA' else None,is_na=text=='NA')
    canvas._bindings.append(dict(svg_id=_sid(uid,'node'),kind='node',datum=d,scale=s,precision=precision))
    return uid

def scale_legend(c):
    """A separate legend row per measurement; do not invent an extent for all missing values."""
    import bio_canvas as bc
    scales=[]
    for row in c._bindings:
        s=row['scale']
        if row['kind']=='node' and s not in scales:scales.append(s)
    def sample(d,s,x):
        return paint(dict(d,value=x,state='number'),s)
    for i,s in enumerate(scales):
        d=next(r['datum'] for r in c._bindings if r['scale']==s)
        lo,hi=s['domain']
        title=s['metric']+(' ('+s['unit']+')' if s['unit'] else '')
        if s['clipped']:title+=' · clipped'
        if s['mode']=='absent':title+=' · NA only'
        vals=[] if s['mode']=='absent' else [0] if s['mode']=='zero' else [lo,(lo+hi)/2,hi]
        y=c._bot+27
        sid='scale-'+str(i)
        parts=['<g id="'+sid+'">',c._tx(36,y,bc._esc(title),12,'600')]
        x=max(200,48+bc._mpx(title,12,1))
        for val in vals:
            parts.extend([bc._rc(x,y-12,22,14,2,sample(d,s,val),'#64748B',.6),c._tx(x+29,y,bc._esc(f'{val:g}'),12)])
            x+=max(96,42+bc._mpx(f'{val:g}',12))
        c._L['layer-legend'].append(''.join(parts)+'</g>')
        c._tr(y+6)
        c._scales.append(dict(svg_id=sid,scale=s))

def legacy_check(entities,work,intake):
    """Unbound numbers are explicitly unverified. Only compare unambiguous exact columns."""
    ws=[]
    for e in entities:
        if e.get('log2fc') is None and not e.get('is_na'):continue
        ref=str(e.get('source_ref') or '')
        fn,_,line=ref.partition('#L')
        code='UNVERIFIED_BINDING'
        for t in (intake or {}).get('tables',[]):
            try:
                obj=json.loads(Path(t['json_path']).read_bytes())
                if not line.isdigit() or obj['file']!=fn or 'column' not in e:continue
                h=obj['headers'];ci=_column(h,e['column'])
                loc=obj.get('line_numbers',list(range(2,len(obj['rows'])+2)))
                row=obj['rows'][loc.index(int(line))]
                state,num=_value(str(row[ci]),['NA'])
                if (state=='number' and (e.get('is_na') or e.get('log2fc')!=num)) or (state=='na' and not e.get('is_na')):
                    code='TABLE_VALUE_MISMATCH'
            except (ValueError,TypeError,KeyError,OSError,IndexError):pass
        ws.append(dict(code=code,detail=str(e.get('id'))+' check original metric and key'))
    return ws

def verify(d,root,cache):
    """Reopen the original, independent of the intake snapshot and index."""
    p=_source(root,d['file'])
    k=(p,d['sheet'],d['header_rows'])
    if k not in cache:
        rows,miss,_=_matrix(*k)
        cache[k]=(rows,dict(rows),miss,{})
    rows,byline,miss,keys=cache[k]
    h=_headers(rows,k[2]);ci=d['column']-1
    if h!=d['headers'] or h[ci]!=d['metric']:raise ValueError('column/header mismatch')
    ix=tuple(d['keys'])
    group=(ix,tuple(sorted(d['condition'].items())))
    if group not in keys:
        bucket=defaultdict(list)
        for r,cells in rows[k[2]:]:
            if len(cells)==len(h) and all(cells[int(j)-1]==v for j,v in group[1]):
                bucket[tuple(cells[j-1] for j in ix)].append(r)
        keys[group]=bucket
    if keys[group][tuple(d['row_key'])]!=[d['row']]:raise ValueError('row, condition or key mismatch')
    raw=byline[d['row']][ci]
    if (d['row'],ci+1) in miss or raw!=d['raw'] or d['transform']!='identity':raise ValueError('source or formula mismatch')
    if d['state']=='na':
        if raw.strip() not in d['na_tokens'] or d['value'] is not None:raise ValueError('missing state mismatch')
    elif d['state']!='number' or raw.strip() in d['na_tokens'] or float(raw.replace('−','-'))!=d['value']:raise ValueError('numeric mismatch')

def _color(v,s):
    if v is None:return 'url(#pat-na-hatch)'
    lo,hi=s['domain']
    f=max(0,min(1,(v-lo)/(hi-lo))) if hi!=lo else (.5 if s['midpoint']==0 else 0)
    stops=['2166AC','4393C3','92C5DE','D1E5F0','F7F7F7','FDDBC7','F4A582','D6604D','B2182B'] if s['midpoint']==0 else ['F7FBFF','1D4E79']
    x=(min(1,max(-1,v/hi))+1)*4 if hi and s["midpoint"]==0 else f*(len(stops)-1);a=math.floor(x);b=math.ceil(x)
    return '#'+''.join('%02X'%round(i+(j-i)*(x-a)) for i,j in zip(bytes.fromhex(stops[a]),bytes.fromhex(stops[b])))

def check(cond,msg):
    if not cond:raise ValueError(msg)

def audit(man,xml,root):
    report=dict(blockers=[],warnings=[],uncertainty=[],checked=[],coverage=[])
    if not man:return report
    def problem(uid,detail):
        report['blockers'].append(dict(code='SOURCE_GRAPHIC',detail=str(uid)+': '+str(detail),penalty=4))
    try:doc=ET.fromstring(xml)
    except ET.ParseError:
        problem('source','invalid XML');return report
    ids=defaultdict(list)
    hidden=set()
    def walk(el,parent_hidden=False):
        hide=parent_hidden or el.get('display')=='none' or el.get('visibility')=='hidden' or el.get('opacity')=='0' or bool(re.search(r'(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:;|$))',el.get('style','')))
        if hide:hidden.add(el)
        if el.get('id'):ids[el.get('id')].append(el)
        for e in el:walk(e,hide)
    walk(doc)
    def unique(uid):
        check(len(ids[uid])==1 and ids[uid][0] not in hidden,'missing, duplicate or hidden object')
        return ids[uid][0]
    requirements=man.get('requirements',{})
    realized=defaultdict(list)
    for item in man.get('entities',[])+man.get('edges',[])+man.get('panels',[])+man.get('embedded_charts',[])+man.get('observations',[]):
        req=item.get('req_id')
        if not req and item.get('type')!='observation':continue
        uid=item.get('svg_id',item['id'])
        try:
            g=unique(uid)
            check(any(e not in hidden and e.tag.split('}')[-1] in ['text','rect','path','ellipse','circle','polygon'] for e in g.iter()),'empty group')
            if item.get('label') and item.get('kind'):
                check(''.join(item['label'].split()) in ''.join(''.join(t.text or '' for t in g.iter() if t not in hidden).split()),'missing visible label')
            if item.get('type')=='observation':
                seen=''.join(''.join(t.text or '' for t in g.iter() if t not in hidden).split())
                check(''.join(item['result'].split()) in seen,'observation missing')
                if item.get('datum'):verify(item['datum'],root,{})
                if not req:continue
            for k in req if isinstance(req,list) else [req]:realized[k].append(uid)
        except Exception as ex:problem(uid,ex)
    for req,desc in requirements.items():
        status='shown' if realized[req] else 'omitted'
        report['coverage'].append(dict(req_id=req,request=desc,status=status,objects=realized[req]))
        if not realized[req]:problem(req,'missing requirement: '+str(desc))
    cache={}
    for item in man.get('bindings',[]):
        uid=item['svg_id']
        try:
            g=unique(uid);d=item['datum'];s=item['scale']
            verify(d,root,cache)
            check(all(s[k]==d[k] for k in ('unit','metric','transform')),'scale mismatch')
            v=d['value']
            if item['kind']=='dot':
                axis=unique('value-axis');x=float(axis.get('x1'));r=float(axis.get('x2'))
                lo,hi=s['domain']
                dots=g.findall('{*}circle')
                texts=[''.join(e.itertext()).strip() for e in g.findall('{*}text') if e not in hidden]
                check(texts==[item['label'],display(d,item['precision'])],'point labels')
                if v is None:check(not dots,'NA plotted as value')
                else:
                    check(len(dots)==1 and dots[0] not in hidden and abs(float(dots[0].get('cx'))-(x+(r-x)*(v-lo)/(hi-lo)))<.13,'point position')
                    check(dots[0].get('fill')==_color(v,s),'dot paint')
                report['checked'].append(uid)
                continue
            if item['kind']=='node':
                marks=[e for e in g if e.get('stroke-width')=='1.7' and e.get('fill')!='none']
                check(any(a['scale']==s for a in man.get('scales',[])),'missing scale legend')
                label='NA' if v is None else ('%.*f'%(item['precision'],v)).replace('-','−')
            else:
                marks=g.findall('{*}rect')
                label='NA' if v is None else ('0.00' if abs(v)<.005 else ('+' if v>0 else '−')+format(abs(v),'.2f'))
                zb=item['zero'];unit=item['pixels_per_unit']
                axis=unique(item['axis'])
                check(abs(float(axis.get('x1'))-zb)<.11 and axis.get('x1')==axis.get('x2'),'baseline')
                if v is not None:
                    end=zb+max(-s['domain'][1],min(s['domain'][1],v))*unit
                    check(abs(float(marks[0].get('x'))-min(zb,end))<.11 and abs(float(marks[0].get('width'))-abs(end-zb))<.11,'bar endpoint')
                chart=unique(item['chart'])
                title=s['metric']+(' ('+s['unit']+')' if s['unit'] else '')
                if any(q.get('sem') and q.get('chart')==item['chart'] for q in man['bindings']):title+=' ± SEM'
                texts=[''.join(e.itertext()) for e in chart.findall('{*}text') if e not in hidden]
                lim=s['domain'][1]
                check(all(t in texts for t in [title,'−'+format(lim,'g'),'0','+'+format(lim,'g')]),'bar scale or units')
                grad=unique('grad-rdbu-r')
                stops=[(e.get('offset'),e.get('stop-color')) for e in grad]
                check(stops==[(f'{j*12.5:g}%',_color(lim*(j-4)/4,s)) for j in range(9)],'bar gradient')
                check(any(e.get('fill')=='url(#grad-rdbu-r)' and e not in hidden for e in chart.findall('{*}rect')),'bar key')
                if item.get('sem') and item['sem']['value']>0:
                    verify(item['sem'],root,cache)
                    pts=[float(x) for x in re.findall(r'-?\d+\.?\d*',g.find('{*}path').get('d'))]
                    check(all(abs(pts[2*j]-(zb+(v+f*item['sem']['value'])*unit))<.11 for j,f in enumerate((-1,1))),'SEM endpoints')
            check(marks and marks[0] not in hidden and not marks[0].get('style') and marks[0].get('fill')==_color(v,s),'incorrect color or missing texture')
            texts=[''.join(e.itertext()).strip() for e in g.findall('{*}text') if e not in hidden]
            check(texts and texts[-1]==label,'visible label '+label)
            if item['kind']=='bar':check(''.join(item['label'].split())==''.join(''.join(texts[:-1]).split()),'row label')
            if v is None:
                pat=unique('pat-na-hatch')
                check(pat.find('{*}line') is not None and pat.get('patternTransform')=='rotate(45)','missing hatch definition')
            report['checked'].append(uid)
        except Exception as ex:problem(uid,ex)
    for item in man.get('scales',[]):
        uid=item['svg_id']
        try:
            s=item['scale'];el=unique(uid)
            lo,hi=s['domain']
            vals=[] if s['mode']=='absent' else [0] if s['mode']=='zero' else [lo,(lo+hi)/2,hi]
            labels=[''.join(e.itertext()) for e in el.findall('{*}text') if e not in hidden]
            title=s['metric']+(' ('+s['unit']+')' if s['unit'] else '')+(' · clipped' if s['clipped'] else '')+(' · NA only' if s['mode']=='absent' else '')
            check(labels==[title]+[f'{x:g}' for x in vals] and [e.get('fill') for e in el.findall('{*}rect') if e not in hidden]==[_color(x,s) for x in vals],'legend values, units or swatches')
        except Exception as ex:problem(uid,ex)
    return report
