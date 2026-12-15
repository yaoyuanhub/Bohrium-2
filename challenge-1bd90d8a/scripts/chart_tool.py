"""Cell-bound chart compiler. Python 3.10+, no network or model calls."""
import argparse,ast,base64,copy,csv,hashlib,importlib,json,math,os,posixpath,re,shutil,struct,subprocess,sys,tempfile,zipfile,zlib
from decimal import Decimal,InvalidOperation
from pathlib import Path
from collections import Counter,defaultdict
from contextlib import contextmanager
import xml.etree.ElementTree as X
VERSION='1.1.0'
def need(test,reason):
    if not test: raise ValueError(reason)
def number(x):
    return type(x) in (float,int) and math.isfinite(x)
def token(s):
    need(isinstance(s,str) and re.fullmatch('[A-Za-z_][A-Za-z0-9_.-]*',s),f'bad ID {s}')
    return s
def text(s):
    return isinstance(s,str) and bool(s.strip())
def unique(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,f'duplicate {k}')
        result[k]=v
    return result
def finite(s):
    x=float(s)
    need(number(x),'nonfinite '+str(s))
    return x
def parse(s):
    return json.loads(s,object_pairs_hook=unique,parse_float=finite,parse_constant=finite)
def read(path):return parse(Path(path).read_text(encoding='utf8'))
def pack(x):return (json.dumps(x,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()
def digest(b):return hashlib.sha256(b).hexdigest()
def sha(p):return digest(Path(p).read_bytes())
def write(p,obj):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    f=tempfile.NamedTemporaryFile(dir=p.parent,delete=False)
    try:
        with f:
            f.write(obj if isinstance(obj,bytes) else pack(obj));f.flush();os.fsync(f.fileno())
        os.replace(f.name,p)
    finally:Path(f.name).unlink(missing_ok=True)
@contextmanager
def transaction(paths):
    paths=[Path(p).resolve() for p in paths]
    need(len(set(paths))==len(paths),'output collision')
    old={p:p.read_bytes() if p.exists() else None for p in paths}
    try:yield
    except BaseException:
        for p,b in old.items():
            if b is None:p.unlink(missing_ok=True)
            elif not p.exists() or p.read_bytes()!=b:write(p,b)
        raise
def report(status='pass',**kw):return dict(schema_version='1.0',tool_version=VERSION,status=status,**kw)
def seed(v):
    if isinstance(v,dict):
        for k in ['const','default']:
            if k in v:return v[k]
        if v.get('enum'):return v['enum'][0]
        t=v.get('type')
        if isinstance(t,list):t=next((i for i in t if i!='null'),'null')
        if t=='object':return {k:seed(x) for k,x in v.get('properties',{}).items()}
        if isinstance(t,str):return dict(boolean=False,integer=0,number=0,string='',array=[]).get(t)
        return {k:seed(x) for k,x in v.items()}
    return [] if isinstance(v,list) else '' if isinstance(v,str) else None
def init(case,out,snapshot=None):
    c=read(case);contract=c['output_contract']
    need(type(c['case_id']) in (int,str) and isinstance(contract,dict),'case contract')
    fields=contract['properties'] if contract.get('type')=='object' and isinstance(contract.get('properties'),dict) else contract
    obj={k:seed(v) for k,v in fields.items()}
    obj.update(case_id=c['case_id'],status='partial',uncertainties=[dict(issue='initialization',status='open')],failures=[],provenance=dict(tool_version=VERSION,state='initialized',case_path=str(case)))
    write(out,obj)
    if snapshot:write(snapshot,contract)
def ordinal(s):
    need(re.fullmatch('[1-9][0-9]*',str(s)),'row '+str(s))
    return int(s)
def column(n):
    s=''
    while n:n,i=divmod(n-1,26);s=chr(65+i)+s
    return s
def table_file(path,t):
    p=Path(path)
    if p.suffix.lower()=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:
            rows={i:{column(j):v for j,v in enumerate(r,1)} for i,r in enumerate(csv.reader(f,strict=True))}
        return rows.pop(0),rows,'CSV records after header'
    need(p.suffix.lower()=='.xlsx','unsupported table format')
    with zipfile.ZipFile(p) as z:
        xml=lambda n:X.fromstring(z.read(n))
        links={x.get('Id'):x.get('Target') for x in xml('xl/_rels/workbook.xml.rels')}
        sheets=unique((x.get('name'),links[next(v for k,v in x.attrib.items() if k.endswith('}id'))]) for x in xml('xl/workbook.xml').findall('.//{*}sheet'))
        hint=re.search("sheet '([^']+)'",t.get('locator',''))
        name=t.get('sheet') or (hint[1] if hint else next(iter(sheets)) if len(sheets)==1 else None)
        need(name in sheets,'sheet unresolved')
        def strings(e):return ''.join(x.text or '' for x in e.findall('.//{*}t'))
        pool=[strings(e) for e in xml('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in z.namelist() else []
        rows={}
        for r in xml(posixpath.normpath(posixpath.join('xl',sheets[name])).lstrip('/')).findall('.//{*}sheetData/{*}row'):
            i=ordinal(r.get('r'));need(i not in rows,'duplicate row');rows[i]={}
            for c in r.findall('{*}c'):
                m=re.fullmatch('([A-Z]+)'+str(i),c.get('r'))
                need(m and m[1] not in rows[i],'bad cell locator')
                typ=c.get('t','n');v=c.findtext('{*}v')
                need(c.find('{*}f') is None or v not in (None,''),'formula missing cache '+c.get('r'))
                need(typ in ['s','inlineStr','str','n','b','d'],'unsupported cell')
                if typ=='s':need(0<=int(v)<len(pool),'string index')
                rows[i][m[1]]=pool[int(v)] if typ=='s' else strings(c) if typ=='inlineStr' else v or ''
        return rows.pop(ordinal(t.get('header_row',1))),rows,'physical sheet '+name
def index(items,key):return unique((token(x[key]),x) for x in items)
def cellcheck(raw,c):
    v=c['value']
    try:n=Decimal(raw.strip())
    except InvalidOperation:n=None
    if n is not None and not math.isfinite(float(n)):return 'nonfinite'
    if c['raw']!=raw:return 'raw mismatch; numeric mismatch' if number(v) and n!=Decimal(str(v)) else 'raw mismatch'
    if v is None:return 'zero marked missing' if n==0 else None
    if not raw.strip():return 'blank marked present'
    if isinstance(v,str):return None if v==raw else 'text mismatch'
    return None if number(v) and n==Decimal(str(v)) else 'numeric mismatch'
def audit(j):
    src=index(j['sources'],'source_id');issues=[];tables=[]
    for t in j['tables']:
        s=src[t['source_id']];p=s['path']
        r=dict(table_id=t['table_id'],source_id=s['source_id'],path=p,sha256=s['sha256'],cells=0,missing=0,zero=0,nonfinite=0,issues=[])
        tables.append(r)
        if p.startswith('synthetic://'):r['status']='synthetic_skipped';continue
        try:
            r['actual_sha256']=sha(p);need(r['actual_sha256']==s['sha256'],'source hash')
            h,rows,mode=table_file(p,t);r.update(headers=h,row_basis=mode)
            r['duplicates']=[k for k,n in Counter(h.values()).items() if k and n>1]
            need(not r['duplicates'],'duplicate header')
            cols=unique((c['source_column'].upper(),c['name']) for c in t['columns'])
            for q in t['columns']:
                if 'header' in q:need(h.get(q['source_column'])==q['header'],'header changed '+q['source_column'])
            for row in t['rows']:need(set(row['cells'])==set(cols.values()),'incomplete cells')
            for k in cols:need(re.fullmatch('[A-Z]+',k) and h.get(k),'missing header '+k)
            for i,row in unique((ordinal(x['source_row']),x) for x in t['rows']).items():
                need(i in rows,'missing row '+str(i))
                for k,name in cols.items():
                    c=row['cells'][name];raw=rows[i].get(k,'');err=cellcheck(raw,c)
                    r['cells']+=1;r['missing']+=c['value'] is None;r['zero']+=c['value']==0;r['nonfinite']+=err=='nonfinite'
                    if err:r['issues'].append(dict(location=f'{k}:{i}',reason=err,actual=raw,frozen=c))
        except Exception as e:r['issues'].append(dict(location=t['table_id'],reason=str(e)))
        issues.extend(r['issues']);r['status']='failed' if r['issues'] else 'pass'
    return report('failed' if issues else 'pass',issues=issues,tables=tables)
def command():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--version',action='version',version=VERSION)
    direct=Path(sys.argv[0]).name=='plot_chart.py'
    if not direct:subs=cli.add_subparsers(dest='op',required=True)
    def add(name,required,optional='',desc=''):
        p=cli if direct else subs.add_parser(name,help=desc,description=desc)
        for k in (required+' '+optional).split():
            opt=dict(required=k in required.split())
            if k=='strict':opt.update(action='store_true')
            elif k.startswith('allow-'):opt.update(action='append',default=[])
            elif k in ['final-scale','min-font-size','min-stroke']:opt.update(type=finite,default={'final-scale':1,'min-font-size':7,'min-stroke':.5}[k])
            elif k=='renderer':opt.update(default='auto',choices=['auto','cairosvg','vl-convert','rsvg-convert','inkscape'])
            elif k=='stem':opt.update(default='figure')
            p.add_argument('--'+k,**opt)
        return p
    inputs='data mapping style ';limits=' final-scale min-font-size min-stroke strict'
    if direct:add('',inputs+'output','png pdf renderer')
    else:
        add('init-result','case output','contract-snapshot','Initialize partial result before extraction')
        add('audit-source','mapping output','','Verify every frozen cell against original files')
        add('build',inputs+'out-dir','stem export renderer'+limits,'Double draw, audit and optionally export png,pdf')
        add('export','svg formats','out-dir renderer audit','Export existing SVG to png,pdf or one format')
        for op in ['verify-rerender','recover-marks','audit-design']:
            add(op,inputs+'svg'+('' if op=='verify-rerender' else ' output'),'output' if op=='verify-rerender' else limits if op=='audit-design' else '',op)
        q=add('reverse-lookup','mapping output','','Follow mapping IDs').add_mutually_exclusive_group(required=True)
        for k in ['row','mark','cell']:q.add_argument('--'+k)
        add('update-cell','data mapping table row field raw value unit source source-sha256 out-data out-mapping record','','Use exact source literal and JSON typed value')
        add('check-revision','before-mapping after-mapping before-svg after-svg output','allow-cell allow-element data-style edit-log','Repeat each grant. --data-style verifies pure cell edits by replay with one unchanged style.')
    a=cli.parse_args()
    if direct:return standalone(a)
    if a.op=='init-result':init(a.case,a.output,a.contract_snapshot);return 0
    if a.op=='audit-source':return emit(a,audit(read(a.mapping)))
    return run(a)
def emit(a,r):
    if a.output:write(a.output,r)
    print(r['status'],str(r.get('issues',[]))[:600]);return int(r['status']=='failed')
def main():
    try:return command()
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError,X.ParseError) as e:print('Rejected:',e,file=sys.stderr);return 2
    except Exception as e:print('Runtime:',e,file=sys.stderr);return 3

def cat(s):return s['type'] in ('band','categorical')
def axis(s,v,inverse=False):
    a,b=s['range'];d=s['domain']
    if cat(s):return a+(d.index(v)+.5)*(b-a)/len(d)
    lo,hi=d;log=s['type']=='log'
    if log:lo,hi=math.log10(lo),math.log10(hi)
    if inverse:
        z=lo+(v-a)*(hi-lo)/(b-a)
        return 10**z if log else z
    return a+((math.log10(v) if log else v)-lo)*(b-a)/(hi-lo)
def keys(j):
    a=defaultdict(list);b=defaultdict(list)
    for m in j['mappings']:
        a[cellkey(m)].append(m['mapping_id']);b[m['mark_id']].append(m['mapping_id'])
    return [{k:sorted(v) for k,v in group.items()} for group in (a,b)]
def cellkey(m):return '|'.join(m[k] for k in ['table_id','row_id','field'])
def fieldset(j):
    return {t['table_id']+'|'+r['row_id']+'|'+f:c for t in j['tables'] for r in t['rows'] for f,c in r['cells'].items()}
def loc(j,item):
    a=item['source_locators']
    need(isinstance(a,list) and a and all(x['source_id'] in j and text(x['locator']) for x in a),'source locator')
def color(c):return isinstance(c,str) and re.fullmatch('#[0-9A-Fa-f]{6}',c)
def appearance(ser):
    a=dict(color='#2166AC',symbol='circle',line_dash='solid');a.update(ser['style'])
    dash=a['line_dash']
    need(color(a['color']) and a['symbol'] in ['circle','diamond','square','triangle'] and (dash=='solid' or re.fullmatch(r'\d+(?:\.\d+)?(?: \d+(?:\.\d+)?)*',dash) and any(float(x)>0 for x in dash.split())),'series style')
    return a['color'],a['symbol'],dash
def check_sampling(z,tables,rows,mode):
    # Only the declared records define the sequence. Never infer an interval from spacing.
    spec=z['sampling'];tid=z['table_id'];x=z['x_field'];y=z['y_field']
    need(set(spec) in ({'observations'},{'observations','schedule'}),'sampling fields')
    obs=spec['observations']
    need(isinstance(obs,list) and obs and len(set(obs))==len(obs),'observation selection')
    def sequence(table,ids,field):
        need(isinstance(ids,list) and ids,'empty sequence')
        col=index(tables[table]['columns'],'name')[field]
        vals=[rows[table][rid]['cells'][field]['value'] for rid in ids]
        need(all(map(number,vals)) and all(a<b for a,b in zip(vals,vals[1:])),'expected strictly increasing numeric x')
        return col['unit'],dict(zip(vals,ids))
    unit,seen=sequence(tid,obs,x)
    plan=seen;pt=tid;px=x
    if 'schedule' in spec:
        q=spec['schedule'];pt=q['table_id'];px=q['field']
        u,plan=sequence(pt,q['row_ids'],px)
        need(u==unit and seen.keys()<=plan.keys(),'schedule unit or undeclared observation')
    gaps=[];breaks=[];prev=None;used=[]
    for value,slot in plan.items():
        rid=seen.get(value)
        if rid is None or rows[tid][rid]['cells'][y]['status']!='present':
            gaps.append(dict(x=value,unit=unit,slot='|'.join((pt,slot,px)),
                             observation=None if rid is None else '|'.join((tid,rid,y))))
            if prev is not None:breaks.append(prev)
            prev=None
        else:used.append(rid);prev=rid
    need(used==z['row_ids'],'unexpected sampled rows')
    for k,v in [('gaps',gaps),('break_after',breaks)]:
        if mode=='refresh':z[k]=v
        else:need(z.get(k)==v,'stale sampling '+k)

def refresh(j):
    validate(j,mode='refresh')
    return j
def validate(j,d=None,mode='map',hashes=False):
    if d is not None:need(pack(d)==pack({k:j[k] for k in ('case_id','sources','tables')}),'D/J mismatch')
    need(text(j['case_id']) and text(j['schema_version']),'case_id/schema')
    for name in 'sources tables scales series marks mappings legend_entries uncertainties'.split():need(isinstance(j[name],list),name)
    for u in index(j['uncertainties'],'id').values():
        need(text(u['issue']) and text(u['impact']) and isinstance(u['affected_ids'],list) and u['status'] in ('open','resolved'),'uncertainty')
    sources=index(j['sources'],'source_id');warn=[]
    for s in sources.values():
        need(text(s['kind']) and text(s['path']) and re.fullmatch('[a-f0-9]{64}',s['sha256']),'source')
        if hashes:need(not s['path'].startswith('synthetic://') and sha(s['path'])==s['sha256'],'real hash required')
    tables=index(j['tables'],'table_id');rows={}
    for tid,t in tables.items():
        need(t['source_id'] in sources and text(t['locator']),'table locator')
        cols=index(t['columns'],'name');unique((c['source_column'].upper(),c) for c in cols.values())
        for c in cols.values():need(text(c['unit']) and text(c['label']) and re.fullmatch('[A-Za-z]+',c['source_column']),'column')
        rows[tid]=index(t['rows'],'row_id');unique((ordinal(r['source_row']),r) for r in t['rows'])
        for r in t['rows']:
            need(r['cells'].keys()==cols.keys(),'row coverage')
            for f,c in r['cells'].items():
                v=c['value']
                need(isinstance(c['raw'],str) and c['unit']==cols[f]['unit'] and ((c['status']=='present' and (number(v) or text(v)) and text(c['raw'])) or (c['status'] in ('missing','not_applicable') and v is None)),f+' cell')
    axes=index(j['scales'],'scale_id');ids=[]
    for s in axes.values():
        loc(sources,s);a,b=s['range'];domain=s['domain'];ids.append(token(s['label_svg_id']))
        need(s['axis'] in ('x','y','color') and text(s['label']) and text(s['unit']) and (s['unit']=='unitless' or s['unit'] in s['label']) and number(a) and number(b) and a!=b,'scale')
        if cat(s):
            need(isinstance(domain,list) and domain and all(map(text,domain)) and len(set(domain))==len(domain),'categories')
            if s['type']=='band':
                need(set(s['tick_svg_ids'])==set(domain),'tick keys')
                ids.extend(map(token,s['tick_svg_ids'].values()))
        else:need(s['type'] in ['linear','log'] and len(domain)==2 and all(map(number,domain)) and domain[0]!=domain[1] and (s['type']!='log' or min(domain)>0),'numeric scale')
    series=index(j['series'],'series_id');leg=index(j['legend_entries'],'legend_id')
    need(Counter(l['series_id'] for l in leg.values())==Counter(series.keys()),'legend coverage')
    for l in leg.values():
        loc(sources,l);ids.append(token(l['svg_id']))
        for k in ['label','style']:need(l[k]==series[l['series_id']][k],'legend '+k)
    todo={};band=defaultdict(list);order={}
    for sid,z in series.items():
        loc(sources,z);appearance(z);rr=z['row_ids']
        need(text(z['label']) and isinstance(rr,list) and rr and len(set(rr))==len(rr) and set(rr)<=rows[z['table_id']].keys(),'series rows')
        if 'sampling' in z:check_sampling(z,tables,rows,mode)
        else:need('gaps' not in z and 'break_after' not in z,'sampling evidence required')
        fs={'x':z['x_field'],'y':z['y_field']}
        if 'error' in z:
            er=z['error'];rep=er['representation'];need(text(er['kind']) and rep in ('symmetric','magnitudes','bounds'),'error kind')
            if rep=='symmetric':fs['error']=er['field']
            else:fs.update(error_low=er['low_field'],error_high=er['high_field'])
        for n,r in enumerate(rr):todo[sid,r]=fs;order[sid,r]=n
    marks=index(j['marks'],'mark_id');maps=index(j['mappings'],'mapping_id')
    groups={k:{} for k in marks}
    for m in maps.values():
        loc(sources,m);g=marks[m['mark_id']];ch=m['channel'];z=series[g['series_id']]
        need(m['series_id']==g['series_id'] and m['row_id']==g['row_id'] and m['table_id']==z['table_id'],'broken link')
        cell=rows[m['table_id']][m['row_id']]['cells'][m['field']]
        s=axes[m['scale_id']]
        need(cell['status']=='present' and all(pack(cell[k])==pack(m[k]) for k in ('raw','unit','value')) and cell['unit']==s['unit'],'cell/unit mismatch')
        need(s['axis']==('y' if ch.startswith('error') else ch) and ch not in groups[m['mark_id']],'channel')
        groups[m['mark_id']][ch]=m
    prepared=[]
    for mid,g in marks.items():
        loc(sources,g);ids.append(token(g['svg_id']))
        typ=g['mark_type'];sid=g['series_id'];z=series[sid];ch=groups[mid]
        need(typ in 'bar point line area errorbar text heatmap_cell'.split(),'mark')
        if 'sampling' in z:need(typ in ('line','area'),'sampling mark')
        required=todo.pop((sid,g['row_id']))
        need(set(ch)==set(required)|({'color'} if typ=='heatmap_cell' else set()) and all(ch[k]['field']==f for k,f in required.items()),'binding coverage')
        x,y=(axes[ch[k]['scale_id']] for k in 'xy')
        if x['type']=='band':band[sid,x['scale_id']].append(ch['x']['value'])
        coords={};ends=None;expected={}
        for key,m in ch.items():
            v=m['value'];s=axes[m['scale_id']]
            if key=='color':need(number(v) and not cat(s),'heat value');continue
            if key not in ('x','y'):need(s is y and number(v),'error scale')
            if cat(s):need(v in s['domain'],'category')
            else:
                need(number(v) and (s['type']!='log' or v>0 or (mode!='map' and key.startswith('error') and v==0)),'numeric/log value')
                if key in ('x','y') or z['error']['representation']=='bounds':
                    if not min(s['domain'])<=v<=max(s['domain']):warn.append(m['mapping_id']+' outside domain')
                    expected[key]=('expected_coordinate',axis(s,v))
            if key in ('x','y'):coords[key]=axis(s,v)
        if 'error' in z:
            rep=z['error']['representation'];v=ch['y']['value']
            need(not cat(y),'numeric error')
            if rep=='symmetric':lo=hi=ch['error']['value']
            else:lo,hi=ch['error_low']['value'],ch['error_high']['value']
            if rep!='bounds':need(min(lo,hi)>=0,'negative error');lo,hi=v-lo,v+hi
            need(lo<=hi and number(lo) and number(hi),'interval')
            if mode=='build':need(min(y['domain'])<=lo<=hi<=max(y['domain']),'interval outside domain')
            u,w=axis(y,lo),axis(y,hi);ends=(lo,hi,u,w)
            if rep=='symmetric':expected['error']=('expected_length',abs(w-u) if y['type']=='log' else abs(axis(y,ch['error']['value'])-axis(y,0)))
            if rep=='magnitudes':
                for name,n in [('error_low',u),('error_high',w)]:expected[name]=('expected_length',abs(n-coords['y']))
        for key,m in ch.items():
            tol=m.get('tolerance',1e-6);need(number(tol) and tol>=0,'tolerance')
            for attr in ['expected_coordinate','expected_length']:
                if key in expected and expected[key][0]==attr:
                    v=expected[key][1];valid=number(m.get(attr)) and abs(m[attr]-v)<=tol
                    if mode=='refresh' and not valid:m[attr]=v
                    else:need(valid,m['mapping_id']+' '+attr)
                elif mode=='refresh':m.pop(attr,None)
                else:need(attr not in m,'unexpected geometry')
        prepared.append((series_order(series,sid),order[sid,g['row_id']],mid,g,z,ch,coords['x'],coords['y'],ends))
    need(not todo and len(ids)==len(set(ids)),'missing rows or duplicate SVG ID')
    for (sid,k),values in band.items():need(Counter(values)==Counter(axes[k]['domain']),'band coverage')
    for k,v in zip(['cell_to_marks','mark_to_cells'],keys(j)):
        if mode=='refresh':j[k]=v
        else:need(j[k]==v,'stale '+k)
    if mode=='build':need(not warn and prepared,'invalid build domain or empty')
    return sorted(prepared),warn
def series_order(s,k):return list(s).index(k)
def lookup(j,kind,key):
    maps=index(j['mappings'],'mapping_id');links=[];frozen={}
    rows={t['table_id']+'|'+r['row_id']:(t,r) for t in j['tables'] for r in t['rows']}
    if kind=='row':
        need(key in rows,'unknown row')
        ids=[k for k,m in maps.items() if cellkey(m).rsplit('|',1)[0]==key]
    else:ids=j['cell_to_marks' if kind=='cell' else 'mark_to_cells'][key]
    for i in sorted(ids):
        m=maps[i];k=cellkey(m).rsplit('|',1)[0];t,r=rows[k];frozen[k]=dict(r,table_id=t['table_id'])
        links.append(dict(m,source_row=r['source_row'],source_column=index(t['columns'],'name')[m['field']]['source_column']))
    return report(query={kind:key},case_id=j['case_id'],sources=j['sources'],reverse_links=links,frozen_rows=list(frozen.values()))


defaults=dict(schema_version='1.0',background='#FFFFFF',font_family='Arial, Helvetica, DejaVu Sans, sans-serif',font_size=12,axis_color='#263238',axis_stroke_width=1.2,grid=True,grid_color='#CFD8DC',grid_stroke_width=.7,tick_count=5,bar_width_fraction=.64,bar_baseline=0,error_stroke_width=1.2,error_cap_width=8,point_radius=5,line_stroke_width=1.8,legend_visible=True,title=None,heatmap_low='#F7FBFF',heatmap_high='#08306B')
def resolve(style):
    s={**defaults,**style}
    for k in 'width height font_size axis_stroke_width grid_stroke_width bar_width_fraction error_stroke_width error_cap_width point_radius line_stroke_width'.split():need(number(s[k]) and s[k]>0,k)
    for k in 'background grid_color axis_color heatmap_low heatmap_high'.split():need(color(s[k]),k)
    need(s['width']>=200 and s['height']>=160 and number(s['bar_baseline']) and s['bar_width_fraction']<=1 and type(s['tick_count'])==int and s['tick_count']>=2,'canvas')
    need(text(s['font_family']) and type(s['grid'])==type(s['legend_visible'])==bool and (s['title'] is None or isinstance(s['title'],str)),'style')
    return s
def fmt(v):return '0' if abs(v)<5e-13 else format(v,'.12g')
def node(parent,tag,id=None,**kw):
    if id:kw={'id':token(id),**kw}
    return X.SubElement(parent,tag,{k.replace('_','-'):fmt(v) if number(v) else str(v) for k,v in kw.items()})
def pathstr(points):return 'M '+' L '.join(fmt(x)+' '+fmt(y) for x,y in points)+' Z'
def line(p,x,y,a,b,col,width,id=None,dash='solid'):
    e=node(p,'line',id,x1=x,y1=y,x2=a,y2=b,stroke=col,stroke_width=width)
    if dash!='solid':e.set('stroke-dasharray',dash)
    return e
dark='#263238'
def glyph(p,id,x,y,r,col,shape):
    kw=dict(fill=col,stroke=dark,stroke_width=.7)
    if shape=='circle':return node(p,'circle',id,cx=x,cy=y,r=r,**kw)
    if shape=='square':return node(p,'rect',id,x=x-r,y=y-r,width=2*r,height=2*r,**kw)
    pts=[(x,y-r),(x+r,y+r),(x-r,y+r)] if shape=='triangle' else [(x,y-r),(x+r,y),(x,y+r),(x-r,y)]
    return node(p,'path',id,d=pathstr(pts),**kw)
def rgb(h):return tuple(bytes.fromhex(h[1:]))
def shade(s,v,domain):
    a,b=domain;q=max(0,min(1,(v-a)/(b-a)))
    return '#'+''.join('%02X'%round(x+(y-x)*q) for x,y in zip(rgb(s['heatmap_low']),rgb(s['heatmap_high'])))
def step(s):return abs(s['range'][1]-s['range'][0])/len(s['domain']) if cat(s) else 20
def setup(d,j,s):
    items,_=validate(j,d,'build');sc=index(j['scales'],'scale_id')
    x,y=[sc[single({t[5][k]['scale_id'] for t in items})] for k in 'xy']
    return items,sc,x,y
def single(a):need(len(a)==1,'one axis required');return next(iter(a))
def binding(g,z,m):
    y=m['y']
    return dict(data_mark_id=g['mark_id'],data_table_id=z['table_id'],data_row_id=g['row_id'],data_series_id=z['series_id'],data_mapping_ids=' '.join(sorted(e['mapping_id'] for e in m.values())),data_source_ids=' '.join(sorted({q['source_id'] for e in [g,*m.values()] for q in e['source_locators']})),data_raw=y['raw'],data_value=str(y['value']),data_unit=y['unit'])
def barfill(i,z):return 'url(#hatch-'+z['series_id']+')' if i else appearance(z)[0]
def draw(d,j,style):
    s=resolve(style);items,sc,Xs,Ys=setup(d,j,s)
    W,H,fs=s['width'],s['height'],s['font_size']
    x0,x1=Xs['range'];y0,y1=Ys['range'];xc=(x0+x1)/2;yc=(y0+y1)/2
    root=X.Element('svg',dict(xmlns='http://www.w3.org/2000/svg',width=fmt(W),height=fmt(H),viewBox='0 0 '+fmt(W)+' '+fmt(H)))
    root.attrib.update({'data-schema-version':j['schema_version'],'data-tool-version':VERSION,'data-case-id':d['case_id']})
    for k,o in zip(['data','mapping','style'],[d,j,s]):root.set('data-'+k+'-sha256',digest(pack(o)))
    node(root,'title').text=s['title'] or d['case_id'];node(root,'desc').text=Xs['label']+' / '+Ys['label']
    defs=node(root,'defs')
    for i,z in enumerate(j['series'][1:]):
        p=node(defs,'pattern','hatch-'+z['series_id'],width=6,height=6,patternUnits='userSpaceOnUse')
        node(p,'rect',width=6,height=6,fill=appearance(z)[0])
        node(p,'path',d=['M0 6L6 0','M0 0L6 6','M3 0V6M0 3H6'][i%3],stroke=dark,stroke_width=.8,opacity=.55)
    node(root,'rect','chart-background',x=0,y=0,width=W,height=H,fill=s['background'])
    axes,labels,data,legend=[node(root,'g','layer-'+k,data_layer=k) for k in ['axes','labels','data','legend']]
    def label(parent,id,x,y,t,anchor='middle',extra=0,col=None):
        e=node(parent,'text',id,x=x,y=y,text_anchor=anchor,font_size=fs+extra,font_family=s['font_family'],fill=col or s['axis_color'])
        if extra:e.set('font-weight','bold')
        e.text=t;return e
    ac=s['axis_color'];aw=s['axis_stroke_width']
    for scale,horizontal in [(Xs,True),(Ys,False)]:
        a,b=scale['range'];n=s['tick_count']
        line(axes,x0,y0,x1 if horizontal else x0,y0 if horizontal else y1,ac,aw,'axis-line-'+scale['axis'])
        ticks=[(axis(scale,v),v) for v in scale['domain']] if cat(scale) else [(a+(b-a)*i/(n-1),None) for i in range(n)]
        for i,(p,v) in enumerate(ticks):
            if v is None:
                raw=axis(scale,p,True);v='0' if abs(raw)<5e-13 else format(raw,'.4g')
            id='tick-'+scale['scale_id']+'-'+str(i)
            if horizontal:
                line(labels,p,y0,p,y0+5,ac,aw);label(labels,scale.get('tick_svg_ids',{}).get(v,id),p,y0+20,v)
            else:
                if s['grid'] and not cat(scale):line(axes,x0,p,x1,p,s['grid_color'],s['grid_stroke_width'],'grid-y-'+str(i))
                line(labels,x0,p,x0-5,p,ac,aw);label(labels,id,x0-9,p+4,v,'end')
    label(labels,Xs['label_svg_id'],xc,H-16,Xs['label'],extra=1)
    label(labels,Ys['label_svg_id'],22,yc,Ys['label'],extra=1).set('transform','rotate(-90 22 '+fmt(yc)+')')
    if s['title']:label(labels,'chart-title',W/2,24,s['title'],extra=3)
    k=len(j['series']);w=step(Xs)*s['bar_width_fraction']/k
    cuts={z['series_id']:set(z.get('break_after',())) for z in j['series']}
    for n,(i,ri,mid,g,z,m,x,y,ends) in enumerate(items):
        id=g['svg_id'];p=node(data,'g',id,**binding(g,z,m));typ=g['mark_type'];col,shape,dash=appearance(z)
        if typ in ('bar','area'):
            base=s['bar_baseline'];need(min(Ys['domain'])<=base<=max(Ys['domain']),'baseline')
            zero=axis(Ys,base)
        if typ=='bar':
            need(Ys['type']=='linear','linear bar')
            x+=(i-(k-1)/2)*w
            node(p,'rect',id+'-bar',x=x-w/2,y=min(y,zero),width=w,height=abs(y-zero),fill=barfill(i,z),stroke=dark,stroke_width=.7,data_scale_y=Ys['scale_id'])
        elif typ=='text':label(p,id+'-text',x,y,m['y']['raw'],col=col)
        elif typ=='heatmap_cell':
            need(cat(Xs) and cat(Ys),'heat axes')
            v=m['color']['value'];a,b=step(Xs),step(Ys)
            node(p,'rect',id+'-cell',x=x-a/2,y=y-b/2,width=a,height=b,stroke=dark,stroke_width=.5,fill=shade(s,v,sc[m['color']['scale_id']]['domain']),data_color_value=str(v))
        else:
            if typ in ('line','area') and g['row_id'] not in cuts[z['series_id']] and n+1<len(items) and items[n+1][:2]==(i,ri+1):
                u,v=items[n+1][6:8]
                if typ=='area':node(p,'path',id+'-area',d=pathstr([(x,y),(u,v),(u,zero),(x,zero)]),fill=col,opacity=.2,stroke='none')
                line(p,x,y,u,v,col,s['line_stroke_width'],id+'-segment',dash)
            glyph(p,id+'-symbol',x,y,s['point_radius'],col,shape)
        if ends:
            lo,hi,u,v=ends;e=z['error']
            h=node(p,'g',id+'-error',data_error_kind=e['kind'],data_error_representation=e['representation'],data_low_value=str(lo),data_high_value=str(hi))
            cap=s['error_cap_width']/2
            line(h,x,u,x,v,dark,s['error_stroke_width'])
            for b in (u,v):line(h,x-cap,b,x+cap,b,dark,s['error_stroke_width'])
    x=min(x0,x1);y=48 if s['title'] else 18
    for e in j['legend_entries'] if s['legend_visible'] else []:
        span=30+fs*sum(1 if ord(c)>0x2e80 else .6 for c in e['label'])
        if x+span>W-12:x=min(x0,x1);y+=22
        need(y<min(y0,y1)-8 and x+span<=W-12,'legend overflow')
        id=e['svg_id'];sid=e['series_id'];p=node(legend,'g',id,data_series_id=sid,data_legend_id=e['legend_id'])
        i=next(i for i,z in enumerate(j['series']) if z['series_id']==sid);z=j['series'][i]
        col,shape,dash=appearance(z);types={g['mark_type'] for g in j['marks'] if g['series_id']==sid}
        if types=={'bar'}:node(p,'rect',id+'-bar',x=x,y=y-11,width=12,height=10,fill=barfill(i,z),data_legend_role='bar')
        else:
            if types & {'line','area'}:line(p,x,y-4,x+12,y-4,col,s['line_stroke_width'],id+'-line',dash).set('data-legend-role','line')
            glyph(p,id+'-symbol',x+6,y-4,4,col,shape).set('data-legend-role','symbol')
        label(p,None,x+18,y,e['label'],'start').set('data-legend-role','label');x+=span
    byid(root)
    return X.tostring(root,encoding='utf-8',xml_declaration=True)+b'\n'
def byid(root):return unique((e.get('id'),e) for e in root.iter() if 'id' in e.attrib)
def tag(e):return e.tag.split('}')[-1]
def signature(e,numeric=False):
    if e is None:return None
    return [e.tag,sorted((k,v) for k,v in e.attrib.items() if not numeric or k in 'id x y x1 y1 x2 y2 cx cy r width height d points transform'.split() or k.startswith('data-')),(e.text or '').strip() if not numeric or tag(e)=='text' else '',(e.tail or '').strip() if not numeric else '',[signature(t,numeric) for t in e]]
def close(a,b,tol=1e-6):return abs(a-b)<=tol+6e-12*max(1,abs(b))+1e-12
def recover(d,j,s,b):
    need('background' in s,'explicit background required')
    s=resolve(s);items,sc,xs,ys=setup(d,j,s)
    actual=byid(X.fromstring(b));ref=byid(X.fromstring(draw(d,j,s)))
    issues=[];values=[];marks=[]
    def check(ok,why):
        if not ok:issues.append(dict(location=id,reason=why,code='readback',severity='error'))
    def val(e,*names):return [finite(e.attrib[n]) for n in names]
    for i,ri,mid,g,z,m,x,y,ends in items:
        id=g['svg_id'];before=len(issues);typ=g['mark_type'];got={}
        try:
            group=actual[id]
            check(group.attrib==ref[id].attrib,'bindings')
            child_ids={n.get('id') for n in group.iter()}
            check(all(n.get('id') in child_ids for n in ref[id] if n.get('id')),'detached child')
            suffix={'bar':'-bar','heatmap_cell':'-cell','text':'-text'}.get(typ,'-symbol')
            f=actual[id+suffix];expected=ref[id+suffix]
            check(f.get('fill')==expected.get('fill') and tag(f)==tag(expected),'fill or shape')
            shift=0
            if tag(f)=='rect':
                a,t,w,h=val(f,'x','y','width','height');px=a+w/2;py=t+h/2
                if typ=='bar':
                    k=len(j['series']);bw=step(xs)*s['bar_width_fraction']/k;shift=(i-(k-1)/2)*bw
                    base=axis(ys,s['bar_baseline']);py=t if y<=base else t+h
                    if abs(h)<1e-12:py=base
                    check(close(t+h if y<=base else t,base) and close(h,abs(base-y)) and close(w,bw) and f.get('data-scale-y')==ys['scale_id'],'bar baseline/length')
                elif typ=='heatmap_cell':got['color']=finite(f.get('data-color-value'))
            elif tag(f)=='circle':px,py=val(f,'cx','cy')
            elif tag(f)=='path':
                points=list(map(finite,re.findall(r'-?\d+(?:\.\d*)?(?:e[+-]?\d+)?',f.get('d'))))
                px,py=[(min(v)+max(v))/2 for v in [points[::2],points[1::2]]]
            else:px,py=val(f,'x','y');check(f.text==m['y']['raw'],'raw text')
            for ch,pos,coord,scale in [('x',px-shift,x,xs),('y',py,y,ys)]:
                check(close(pos,coord,m[ch].get('tolerance',1e-6)),ch+' position')
                got[ch]=axis(scale,pos,True) if not cat(scale) else min(scale['domain'],key=lambda a:abs(axis(scale,a)-pos))
            seg=id+'-segment'
            for suffix in ['-segment','-area']:
                key=id+suffix
                check((key in actual)==(key in ref),'continuity '+key)
                if key in actual and key in ref:check(signature(actual[key])==signature(ref[key]),'segment geometry or style '+key)
            if ends:
                e=actual[id+'-error'];check(e.attrib==ref[id+'-error'].attrib,'error identity')
                stems=[];caps=[]
                for l in e:
                    a,t,c,u=val(l,'x1','y1','x2','y2')
                    check(close((a+c)/2,px),'error center')
                    if abs(a-c)<=1e-9:stems.append((t,u))
                    elif abs(t-u)<=1e-9:caps.append(l)
                need(len(stems)==1 and len(caps)==2 and len(e)==3,'error geometry')
                ab=sorted(stems[0],reverse=ends[2]>ends[3])
                check(all(close(a,b,m.get('error',m.get(ch,{})).get('tolerance',1e-6)) for a,b,ch in zip(ab,ends[2:],['error_low','error_high'])),'error ends')
                check(sorted((q.get('x1'),q.get('x2'),q.get('y1'),q.get('y2')) for q in caps)==
                      sorted((q.get('x1'),q.get('x2'),q.get('y1'),q.get('y2')) for q in ref[id+'-error'] if q.get('x1')!=q.get('x2')),'cap position or width')
                low,high=[axis(ys,n,True) for n in ab]
                if 'error' in m:got['error']=(high-low)/2
                elif z['error']['representation']=='bounds':got.update(error_low=low,error_high=high)
                else:got.update(error_low=got['y']-low,error_high=high-got['y'])
            for ch,link in m.items():
                tol=link.get('tolerance',1e-6);v=link['value']
                ok=close(got[ch],v,tol) if number(v) else got[ch]==v
                check(ok,ch+' value')
                measured={'x':px-shift,'y':py,'color':got.get('color')}.get(ch)
                if ch.startswith('error'):
                    if ch=='error':measured=abs(ab[0]-ab[1])/(1 if ys['type']=='log' else 2)
                    else:
                        endpoint=ab[int(ch=='error_high')]
                        measured=endpoint if 'expected_coordinate' in link else abs(endpoint-py)
                values.append(dict(link,measured=measured,recovered=got[ch],tolerance=tol,status='pass' if ok else 'failed'))
        except Exception as e:check(False,str(e))
        marks.append(dict(mark_id=mid,ok=before==len(issues)))
    for l in j['legend_entries']:
        id=l['svg_id'];check(id in ref and signature(actual.get(id))==signature(ref.get(id)),'legend')
    for id in ref:
        if id.startswith('hatch-'):check(signature(actual.get(id))==signature(ref[id]),'texture')
    total=sum(number(m['value']) for m in j['mappings']);ok=sum(number(m['value']) and m['status']=='pass' for m in values)
    return report('failed' if issues or total!=ok else 'pass',issues=issues,values=values,marks=marks,sampling=[dict(series_id=z['series_id'],gaps=z['gaps'],break_after=z['break_after']) for z in j['series'] if 'sampling' in z],expected_numeric_values=total,recovered_numeric_values=ok,svg_sha256=digest(b))


def inputs(a):return read(a.data),read(a.mapping),read(a.style)
def standalone(a):
    b=draw(*inputs(a));v=Path(a.output)
    targets={k:Path(getattr(a,k)) for k in ['png','pdf'] if getattr(a,k)}
    with transaction([v,*targets.values()]):
        write(v,b)
        if targets:
            with tempfile.TemporaryDirectory(dir=v.parent) as td:
                r=export(v,','.join(targets),Path(td),a.renderer,None)
                need(not r['errors'],r['errors'])
                for k,p in targets.items():write(p,Path(r['artifacts'][k]['path']).read_bytes())
    return 0
def run(a):
    op=a.op
    if op=='reverse-lookup':
        kind=next(k for k in ['mark','cell','row'] if getattr(a,k)!=None)
        return emit(a,lookup(read(a.mapping),kind,getattr(a,kind)))
    if op=='recover-marks':
        data=inputs(a);need('background' in data[2],'explicit background required')
        svg=Path(a.svg).read_bytes()
        try:r=recover(*data,svg)
        except (ValueError,KeyError,X.ParseError) as e:
            r=report('failed',issues=[dict(location='SVG',reason=str(e),severity='error',code='readback')],svg_sha256=digest(svg),marks=[],values=[],expected_numeric_values=sum(number(m['value']) for m in data[1]['mappings']),recovered_numeric_values=0)
        return emit(a,r)
    if op=='verify-rerender':
        b=draw(*inputs(a));h=sha(a.svg);ok=digest(b)==h
        return 2*emit(a,report('pass' if ok else 'failed',expected_svg_sha256=digest(b),actual_svg_sha256=h,byte_identical=ok))
    return advanced(a)


def layers(root,j,images=False):
    ids=byid(root)
    need(tag(root)=='svg','SVG root')
    for e in root.iter():
        need(tag(e) not in ('script','foreignObject') and (images or tag(e)!='image'),'unsafe element')
        for k,v in e.attrib.items():
            need(not k.lower().startswith('on') and (not k.endswith('href') or v.startswith(('#','data:'))),'external link/event')
    need(any(tag(e)=='text' and text(e.text) for e in root.iter()),'editable text')
    v=list(map(finite,root.get('viewBox','').replace(',',' ').split()))
    need(len(v)==4 and min(v[2:])>0,'viewBox')
    box=v
    if j is None:return v
    for k in ['axes','labels','data','legend']:
        g=ids['layer-'+k];need(tag(g)=='g' and g.get('data-layer')==k,'layer '+k)
    for scale in j['scales']:
        need(ids[scale['label_svg_id']].text==scale['label'],'scale text')
        if scale['type']=='band':
            for label,key in scale['tick_svg_ids'].items():need(ids[key].text==label,'tick '+key)
    for l in j['legend_entries']:
        e=ids[l['svg_id']]
        need(e.get('data-series-id')==l['series_id'] and e.get('data-legend-id')==l['legend_id'] and any(tag(n)=='text' and n.text==l['label'] for n in e),'legend '+l['svg_id'])
    marks=index(j['marks'],'mark_id')
    need(Counter(e.get('data-mark-id') for e in root.iter() if 'data-mark-id' in e.attrib)==Counter(marks.keys()),'mark set')
    series=index(j['series'],'series_id')
    channels=defaultdict(dict)
    for m in j['mappings']:channels[m['mark_id']][m['channel']]=m
    for mid,g in marks.items():
        group=ids[g['svg_id']]
        for k,expect in binding(g,series[g['series_id']],channels[mid]).items():
            key=k.replace('_','-');v=group.attrib[key]
            need(set(re.split('[, ]+',v))==set(expect.split()) if k.endswith('_ids') else v==expect,key)
    return box
def lum(hexcode):
    a=[i/255 for i in rgb(hexcode)]
    return .05+sum(w*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4) for w,v in zip([.2126,.7152,.0722],a))
def overlap(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
def design(d,j,style,b,a):
    s=resolve(style);q=a.final_scale;need(q>0 and a.min_font_size>0 and a.min_stroke>0,'threshold')
    root=X.fromstring(b);problems=[];boxes=[];bg=lum(s['background'])
    def issue(where,why,severity='error'):problems.append(dict(location=where,code='design',reason=why,severity=severity))
    same=b==draw(d,j,s)
    if not same:issue('root','byte mismatch')
    try:layers(root,j)
    except Exception as e:issue('structure',str(e))
    try:r=recover(d,j,s,b)
    except Exception as e:r=report('failed',issues=[dict(location='root',reason=str(e),severity='error')])
    problems.extend(r['issues'])
    for n,e in enumerate(root.iter()):
        key=e.get('id',str(n));stroke=e.get('stroke');fill=e.get('fill')
        def contrast(col):return max(bg,lum(col))/min(bg,lum(col))
        if stroke and stroke!='none':
            if finite(e.get('stroke-width','1'))*q<a.min_stroke:issue(key,'thin')
            if not key.startswith('grid-') and color(stroke) and contrast(stroke)<3:issue(key,'stroke contrast','warning')
        if tag(e)!='text' or not text(e.text):continue
        if color(fill) and contrast(fill)<4.5:issue(key,'text contrast')
        size=finite(e.get('font-size','12'))
        if size*q<a.min_font_size:issue(key,'small type')
        w=size*sum(1 if ord(ch)>0x2e80 else .34 if ch.isspace() else .6 for ch in e.text)
        x=finite(e.get('x'))-w*{'start':0,'middle':.5,'end':1}[e.get('text-anchor','start')]
        y=finite(e.get('y'))-size;h=1.25*size
        if e.get('transform','').startswith('rotate(-90 '):
            u,v=map(finite,e.get('transform')[11:-1].split());x,y,w,h=u-size,v-w/2,h,w
        box=x,y,x+w,y+h
        if min(x,y,s['width']-box[2],s['height']-box[3])<-.5:issue(key,'outside canvas')
        for old,rect in boxes:
            if overlap(box,rect)>1:issue(key,'overlap '+old)
        boxes.append((key,box))
    status='failed' if any(a.strict or x['severity']=='error' for x in problems) else 'pass_with_warnings' if problems else 'pass'
    return report(status,issues=problems,numeric_mark_recovery=r,deterministic_rerender=same,final_scale=q,min_stroke=a.min_stroke,min_font_size=a.min_font_size,svg_sha256=digest(b))
def update(a):
    d,j=read(a.data),read(a.mapping);validate(j,d)
    key='|'.join([a.table,a.row,a.field]);ids=j['cell_to_marks'][key]
    t=index(j['tables'],'table_id')[a.table];r=index(t['rows'],'row_id')[a.row]
    col=index(t['columns'],'name')[a.field]['source_column'].upper()
    need(sha(a.source)==a.source_sha256,'new hash')
    h,rows,_=table_file(a.source,t)
    need(h.get(col) and rows[ordinal(r['source_row'])].get(col,'')==a.raw,'raw mismatch')
    cell=r['cells'][a.field];old=cell.copy();v=parse(a.value)
    need(cell['unit']==a.unit and (number(v) or text(v)),'unit or value')
    cell.update(raw=a.raw,value=v,status='present')
    need(not cellcheck(a.raw,cell),'typed mismatch')
    index(j['sources'],'source_id')[t['source_id']].update(path=str(Path(a.source).resolve()),sha256=a.source_sha256)
    for m in j['mappings']:
        if m['mapping_id'] in ids:m.update(raw=a.raw,value=v,unit=a.unit)
    d.update(sources=j['sources'],tables=j['tables']);refresh(j)
    paths=[Path(p).resolve() for p in [a.out_data,a.out_mapping,a.record]]
    need(len(set(paths))==3 and not set(paths)&{Path(p).resolve() for p in [a.source,a.data,a.mapping]},'output collision')
    with transaction(paths[:2]):write(a.out_data,d);write(a.out_mapping,j)
    write(a.record,report(table=a.table,row=a.row,field=a.field,before=old,after=cell,source_path=str(a.source),source_sha256=a.source_sha256,affected_mapping_ids=ids,unchanged_cell_count=len(fieldset(j))-1))
    return 0
def changes(a,b):return sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
def delta(old,new):
    aa,bb=[byid(X.parse(p).getroot()) for p in [old,new]]
    return aa,bb,changes(*[{k:signature(v) for k,v in d.items()} for d in (aa,bb)])
def replay_cells(a,j,k,allowed,cells,aa,bb,diff):
    """Rebuild from the old facts and ONLY the granted new values, never from new geometry."""
    need(not a.allow_element and cells and set(cells)<=allowed and set(cells)<=j['cell_to_marks'].keys(),'pure mapped cell edits only')
    expect=copy.deepcopy(j);before=fieldset(expect);after=fieldset(k)
    changed_sources=set()
    for key in cells:
        b=before[key];v=after[key]
        need(b['unit']==v['unit'] and v['status']==b['status']=='present','status/unit change')
        need(not cellcheck(v['raw'],v),'cell value')
        b.update(raw=v['raw'],value=v['value'])
        changed_sources.add(index(j['tables'],'table_id')[key.split('|')[0]]['source_id'])
    for src in expect['sources']:
        if src['source_id'] in changed_sources:
            new=index(k['sources'],'source_id')[src['source_id']]
            src.update(path=new['path'],sha256=new['sha256'])
    for m in expect['mappings']:
        if cellkey(m) in cells:
            v=after[cellkey(m)];m.update(raw=v['raw'],value=v['value'])
    refresh(expect)
    need(pack(expect)==pack(k),'mapping, series, scale or provenance not derived from grant')
    check=audit(k)
    need(check['tables'] and all(t['status']=='pass' for t in check['tables']),'updated physical sources required')
    style=read(a.data_style)
    def rebuild(o):
        return draw({n:o[n] for n in ('case_id','sources','tables')},o,style)
    orig=Path(a.before_svg).read_bytes();old=rebuild(j)
    need(orig in (old,old.replace(b'data-tool-version="1.1.0"',b'data-tool-version="1.0.0"',1)),'original does not replay')
    need(Path(a.after_svg).read_bytes()==rebuild(expect),'unapproved SVG content')
    direct={m['mark_id'] for m in j['mappings'] if cellkey(m) in cells}
    dependencies=[];protected=0
    for g in j['marks']:
        if g['mark_id'] in direct:continue
        name=g['svg_id']
        if name not in diff:protected+=1;continue
        # A preceding line or area may have to move its far endpoint, never its own symbol.
        pieces=[name+k for k in ('-segment','-area') if name+k in diff]
        need(pieces,'unexpected indirect change')
        for tree in [aa,bb]:
            need(all(key in tree for key in pieces),'removed dependent geometry')
        def rest(e):
            q=copy.deepcopy(e)
            for child in list(q):
                if child.get('id') in pieces:q.remove(child)
            return signature(q)
        need(rest(aa[name])==rest(bb[name]),'protected point '+name)
        dependencies.extend(pieces);protected+=1
    if getattr(a,'edit_log',None):
        target=Path(a.edit_log)
        need(not target.exists() and not target.is_symlink() and target.resolve()!=Path(a.output).resolve(),'use fresh edit-log')
        links=[dict(source_id=t['source_id'],locator=key) for key in cells for t in j['tables'] if t['table_id']==key.split('|')[0]]
        def xml(e):return X.tostring(e,encoding='unicode')
        log=dict(source_sha256=sha(a.before_svg),output_sha256=sha(a.after_svg),canvas_changed=False,
                 changed_cells=cells,dependent_geometry=dependencies,changes=[
            dict(element_id=n,operation='update',before=xml(aa[n]),after=xml(bb[n]),source_locators=links,confirmation='required')
            for n in diff])
        write(target,log)
    return report(allowed_cells=sorted(allowed),changed_cells=cells,changed_mapping_ids=changes(index(j['mappings'],'mapping_id'),index(k['mappings'],'mapping_id')),
                  affected_mark_ids=sorted(direct),dependent_geometry=dependencies,changed_svg_ids=diff,
                  unchanged_numeric_marks_checked=protected,before_svg_sha256=sha(a.before_svg),after_svg_sha256=sha(a.after_svg),
                  style_sha256=sha(a.data_style),issues=[],mode='replay_cells')

def revision(a):
    j,k=map(read,[a.before_mapping,a.after_mapping])
    allowed=set(a.allow_cell);ok=set(a.allow_element)
    cells=changes(fieldset(j),fieldset(k));issues=['unauthorized '+p for p in cells if p not in allowed]
    u,v=[index(i['mappings'],'mapping_id') for i in (j,k)]
    affected={m['mark_id'] for m in [*u.values(),*v.values()] if cellkey(m) in allowed}
    ids=changes(u,v)
    for mid in ids:
        x,y=u.get(mid,{}),v.get(mid,{})
        if all(t and cellkey(t) in allowed for t in [x,y]):continue
        if x.get('mark_id') not in affected or set(changes(x,y))-{'expected_coordinate','expected_length'}:issues.append('mapping '+mid)
    aa,bb,diff=delta(a.before_svg,a.after_svg);count=0
    if getattr(a,'data_style',None):return replay_cells(a,j,k,allowed,cells,aa,bb,diff)
    g,h=[index(i['marks'],'mark_id') for i in (j,k)]
    if affected:ok.add('layer-data')
    for obj in [*g.values(),*h.values()]:
        if obj['mark_id'] in affected:
            name=obj['svg_id'];ok.add(name);ok.update(key for key in diff if key.startswith(name+'-'))
    for mid in sorted((g.keys()&h.keys())-affected):
        count+=1
        if signature(aa[g[mid]['svg_id']],True)!=signature(bb[h[mid]['svg_id']],True):issues.append('protected '+mid)
    issues+=['element '+k for k in diff if k not in ok]
    issues=[dict(location=x.split(' ',1)[-1],reason=x,code='authorization',severity='error') for x in issues]
    return report('failed' if issues else 'pass',issues=issues,allowed_cells=sorted(allowed),changed_cells=cells,changed_mapping_ids=ids,affected_mark_ids=sorted(affected),changed_svg_ids=diff,unchanged_numeric_marks_checked=count,before_svg_sha256=sha(a.before_svg),after_svg_sha256=sha(a.after_svg))
def pnginfo(b):
    need(b.startswith(b'\x89PNG\r\n\x1a\n'),'signature')
    i=8;raw=[];dpi=None;w=0;finished=False
    while i<len(b):
        n,k=struct.unpack('>I4s',b[i:i+8]);v=b[i+8:i+8+n];i+=12+n
        need(i<=len(b) and zlib.crc32(k+v)==int.from_bytes(b[i-4:i],'big'),'chunk CRC')
        if not w:need(k==b'IHDR','first IHDR')
        if k==b'IHDR':
            need(not w and n==13,'IHDR')
            w,h,depth,colorcode,c,f,inter=struct.unpack('>IIBBBBB',v)
            need(w*h>0 and depth==8 and colorcode in (2,6) and not (c or f or inter),'RGB(A) expected')
        elif k==b'IDAT':raw.append(v)
        elif k==b'pHYs':
            x,y,m=struct.unpack('>IIB',v)
            if m==1 and min(x,y)>0:dpi=[x*.0254,y*.0254]
        elif k==b'IEND':need(n==0 and i==len(b),'end');finished=True;break
    need(finished and raw,'incomplete PNG')
    stride=1+w*(3 if colorcode==2 else 4)
    pixels=zlib.decompress(b''.join(raw));need(len(pixels)==stride*h and max(pixels[::stride])<=4,'scanlines')
    return dict(width=w,height=h,dpi=dpi,mode='RGB' if colorcode==2 else 'RGBA')
def pdfinfo(b):
    need(len(b)>=100 and re.match(rb'%PDF-\d\.\d',b) and b'%%EOF' in b[-2048:] and re.search(rb'/(Root|Pages)\b',b),'PDF container')
    offset=int(re.findall(rb'startxref\s+(\d+)',b)[-1])
    need(re.match(rb'(xref\b|\d+\s+\d+\s+obj\b)',b[offset:]),'xref')
    boxes=re.findall(rb'/MediaBox\s*\[([^\]]+)\]',b);box=None
    if boxes:
        x,y,a,c=map(finite,boxes[-1].split());need(a>x and c>y,'MediaBox')
        box=dict(x0=x,y0=y,width_pt=a-x,height_pt=c-y)
    return dict(media_box=box,font_embedding=None)
def render(v,folder,formats,engine,log):
    for name in (['cairosvg','vl-convert','rsvg-convert','inkscape'] if engine=='auto' else [engine]):
        log['attempted'].append(name)
        if name=='cairosvg':
            try:module=importlib.import_module(name)
            except Exception:continue
            version=module.__version__
        else:
            exe=shutil.which(name)
            if not exe:continue
            ver=subprocess.run([exe,'--version'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=20)
            version=ver.stdout.decode(errors='replace').splitlines()[0] if ver.stdout else 'unknown'
        break
    else:raise ValueError('renderer unavailable')
    log.update(name=name,version=version)
    root=X.parse(v).getroot();w,h=[round(finite(root.get(k))) for k in ('width','height')]
    for fmt in ['png','pdf']:
        if fmt not in formats:continue
        p=folder/(v.stem+'.'+fmt)
        if name=='cairosvg':
            kwargs=dict(url=str(v),write_to=str(p))
            if fmt=='png':kwargs.update(output_width=w,output_height=h)
            log['commands'].append(['svg2'+fmt,kwargs])
            getattr(module,'svg2'+fmt)(**kwargs)
        else:
            args={'vl-convert':['svg2'+fmt,'--input',str(v),'--output',str(p)],'inkscape':[str(v),'--export-type='+fmt,'--export-filename='+str(p)],'rsvg-convert':['-f',fmt,'-o',str(p),str(v)]}[name]
            log['commands'].append([exe,*args])
            proc=subprocess.run([exe,*args],timeout=120,capture_output=True)
            log['exit_codes'].append(proc.returncode);need(proc.returncode==0,proc.stderr.decode(errors='replace')[:500])
        info=(pnginfo if fmt=='png' else pdfinfo)(p.read_bytes())
        if fmt=='png':need((info['width'],info['height'])==(w,h),'dimensions')
        yield fmt,p,info
def export(v,formats,folder,engine,audit_path):
    v=Path(v).resolve();folder=Path(folder or v.parent).resolve();folder.mkdir(exist_ok=True,parents=True)
    kinds=formats.split(',');need(set(kinds)<={'png','pdf'} and len(set(kinds))==len(kinds),'formats')
    paths={k:folder/(v.stem+'.'+k) for k in kinds}
    log=dict(attempted=[],commands=[],exit_codes=[])
    if audit_path:need(Path(audit_path).resolve() not in [v,*paths.values()],'audit path collision')
    r=report('failed',svg=str(v),svg_sha256=sha(v),requested_formats=kinds,renderer=log,artifacts={},errors=[])
    try:
        with transaction(paths.values()),tempfile.TemporaryDirectory(dir=folder) as tmp:
            tree=X.parse(v).getroot()
            for e in tree.iter():
                need(tag(e) not in ('script','foreignObject','style'),'unsupported active or stylesheet content')
                for key,val in e.attrib.items():
                    need(not key.lower().startswith('on') and (not key.endswith('href') or val.startswith(('#','data:'))) and not re.search(r'url\(\s*(?!#|data:)',val,re.I),'external resource')
            work=list(render(v,Path(tmp),kinds,engine,log))
            need(sha(v)==r['svg_sha256'] and len(work)==len(kinds),'source changed/incomplete')
            for k,p,info in work:
                target=paths[k];os.replace(p,target)
                r['artifacts'][k]=dict(path=str(target),bytes=target.stat().st_size,sha256=sha(target),audit=info)
            need(sha(v)==r['svg_sha256'],'changed during export')
            r['status']='pass_with_unconfirmed_visual_review'
    except Exception as e:
        r.update(errors=[str(e)],artifacts={},preserved_previous_artifacts={k:dict(path=str(p),sha256=sha(p)) for k,p in paths.items() if p.exists()})
    if audit_path:write(audit_path,r)
    return r
def build(a):
    d,j,s=inputs(a);b=draw(d,j,s);need(b==draw(d,j,s),'nondeterministic SVG')
    de=design(d,j,s,b,a)
    root=Path(a.out_dir);stem=token(a.stem)
    paths=[root/name for name in (stem+'.svg','plot_chart.py','design_audit.json','export_checks.json','build_audit.json',stem+'.png',stem+'.pdf')]
    v,p,da,ec,ba,png,pdf=paths
    need(not {Path(k).resolve() for k in [a.data,a.mapping,a.style]} & {k.resolve() for k in paths},'input-output collision')
    prior=v.exists() and ba.exists();changed=not v.exists() or sha(v)!=digest(b)
    r=report('failed',case_id=d['case_id'],inputs={k:dict(path=getattr(a,k),sha256=digest(pack(o))) for k,o in zip(['data','mapping','style'],[d,j,s])},design_status=de['status'],numeric_mark_recovery=de['numeric_mark_recovery']['status'],deterministic_svg=True,export_status='not_requested',export_error=None,visual_review='pending')
    ex=None
    try:
        with transaction(paths):
            write(v,b);write(p,Path(__file__).read_bytes());write(da,de)
            need(de['status']!='failed',de['issues'][:4])
            if a.export:
                ex=export(v,a.export,root,a.renderer,ec);r['export_status']=ex['status']
                if ex['errors']:r['export_error']=ex['errors'];raise ValueError(ex['errors'])
            else:
                removed=[]
                if changed:
                    for f in (png,pdf):
                        if f.exists():removed.append(str(f));f.unlink()
                write(ec,report('not_requested',removed=removed,artifacts={}))
            r.update(status='pass',outputs={str(f):sha(f) for f in [v,p,da,ec]+[root/(stem+'.'+k) for k in (ex or {}).get('artifacts',{})]})
            write(ba,r)
    except Exception as e:
        r.update(status='failed',error=str(e))
        write(root/'build_failure.json' if prior else ba,r);write(root/'design_failure.json' if prior else da,de)
        if ex:write(root/'export_failure.json' if prior else ec,ex)
        raise ValueError(str(e))
    print(v,r['export_status']);return 0
def advanced(a):
    if a.op=='build':return build(a)
    if a.op=='update-cell':return update(a)
    if a.op=='check-revision':
        try:
            need(not a.edit_log or a.data_style,'edit-log requires data-style')
            r=revision(a)
        except (ValueError,TypeError,KeyError,OSError,X.ParseError) as e:r=report('failed',issues=[dict(location='revision',code='invalid',reason=str(e),severity='error')])
        return emit(a,r)
    if a.op=='audit-design':return emit(a,design(*inputs(a),Path(a.svg).read_bytes(),a))
    if a.op=='export':
        r=export(a.svg,a.formats,a.out_dir,a.renderer,a.audit)
        print(json.dumps(r));return 2 if r['errors'] else 0
    raise ValueError(a.op)
if __name__=='__main__':sys.exit(main())



