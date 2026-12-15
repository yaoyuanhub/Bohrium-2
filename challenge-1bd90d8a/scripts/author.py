"""Optional deterministic expansion of Agent-selected data and encoding. Python 3.10+."""
from pathlib import Path
import sys,argparse
import chart_tool as c
from chart_tool import need,token,index

def freeze(plan):
    """Freeze exactly the physical columns and records requested in plan."""
    d=dict(case_id=plan['case_id'],sources=[],tables=[])
    need(c.text(d['case_id']) and plan['tables'],'case_id and tables')
    for t in plan['tables']:
        name=token(t['table_id']);src='src_'+name;p=Path(t['path']).resolve()
        need(p.is_file() and p.suffix.lower() in ('.csv','.xlsx'),'physical table required')
        if p.suffix.lower()=='.xlsx':need(c.text(t.get('sheet')),'specify sheet')
        else:need('sheet' not in t and t.get('header_row',1)==1,'CSV first header')
        need(c.text(t['locator']),'table locator')
        d['sources'].append(dict(source_id=src,kind=p.suffix.lower()[1:],path=str(p),sha256=c.sha(p)))
        h,raw,basis=c.table_file(p,t)
        cols=index(t['columns'],'name')
        need(cols and len({q['source_column'] for q in cols.values()})==len(cols),'column alias')
        for k,q in cols.items():
            col=q['source_column']
            need(q['type'] in ('number','text') and c.text(q['unit']) and c.text(q['label']),'column '+k)
            need(c.text(h.get(col)) and h[col]==q['header'],'wrong header at '+col)
        chosen=t['rows']
        if chosen=='all':chosen=sorted(raw)
        need(isinstance(chosen,list) and chosen and len(set(chosen))==len(chosen),'row selection')
        rows=[]
        for n in chosen:
            need(type(n) is int and n in raw,'absent record '+str(n))
            cells={}
            for k,q in cols.items():
                col=q['source_column'];s=raw[n].get(col,'')
                v=None if not s.strip() else s if q['type']=='text' else c.finite(s)
                cell=dict(raw=s,value=v,unit=q['unit'],status='missing' if v is None else 'present')
                err=c.cellcheck(s,cell);need(not err,f'{name}/{col}/{n} {err}')
                cells[k]=cell
            rows.append(dict(row_id='r'+str(n),source_row=n,cells=cells))
        table=dict(table_id=name,source_id=src,columns=list(cols.values()),rows=rows,locator=t['locator'],row_basis=basis)
        for field in ('sheet','header_row'):
            if field in t:table[field]=t[field]
        d['tables'].append(table)
    index(d['tables'],'table_id')
    a=c.audit(d);need(a['status']=='pass',str(a['issues'][:2]))
    return d

def bind(d,p):
    """No choice of chart type, order, domains, units, statistics or visual style."""
    tables=index(d['tables'],'table_id')
    j=dict(d,schema_version='1.1',scales=[],series=[],marks=[],mappings=[],legend_entries=[],uncertainties=p['uncertainties'])
    for axis in ['x','y']:
        ax=dict(p[axis],axis=axis,scale_id=axis,label_svg_id='axis_'+axis)
        if ax['type']=='band':ax['tick_svg_ids']={v:f'label_{axis}_{n}' for n,v in enumerate(ax['domain'])}
        j['scales'].append(ax)
    index(p['series'],'series_id')
    for i,s in enumerate(p['series']):
        z=s.copy();typ=z.pop('mark_type');sid=z['series_id'];t=tables[z['table_id']]
        need(typ in ('bar','point','line','area','errorbar','text'),'unsupported plan mark')
        rows=index(t['rows'],'row_id');cols=index(t['columns'],'name')
        rr=z.pop('row_ids')
        if rr=='all':rr=list(rows)
        need(isinstance(rr,list) and rr and all(k in rows for k in rr),'row_ids')
        fs={'x':z['x_field'],'y':z['y_field']}
        if 'error' in z:
            e=z['error']
            if e['representation']=='symmetric':fs['error']=e['field']
            else:fs.update(error_low=e['low_field'],error_high=e['high_field'])
        if 'sampling' in z:
            need(typ in ('line','area') and 'observations' not in z['sampling'],'sampling requires line/area')
            z['sampling']=dict(z['sampling'],observations=rr)
            rr=[r for r in rr if rows[r]['cells'][fs['y']]['status']=='present']
        z['row_ids']=rr
        j['series'].append(z)
        j['legend_entries'].append(dict(series_id=sid,legend_id='key_'+sid,svg_id='legend_'+sid,
            label=z['label'],style=z['style'],source_locators=z['source_locators']))
        for rid in rr:
            row=rows[rid];mid=f's{len(sid)}_{sid}_{rid}'
            j['marks'].append(dict(mark_id=mid,series_id=sid,svg_id='mark_'+mid,row_id=rid,mark_type=typ,source_locators=z['source_locators']))
            for ch,k in fs.items():
                val=row['cells'][k]
                need(val['status']=='present',f'{sid}/{rid}/{k} missing; resolve encoding before binding')
                loc=f"{t['locator']} {t.get('row_basis','row')} {row['source_row']}, {cols[k]['source_column']} ({cols[k]['label']})"
                j['mappings'].append(dict(mapping_id=mid+'_'+ch,table_id=t['table_id'],row_id=rid,
                    series_id=sid,mark_id=mid,field=k,channel=ch,scale_id='x' if ch=='x' else 'y',
                    raw=val['raw'],value=val['value'],unit=val['unit'],source_locators=[dict(source_id=t['source_id'],locator=loc)]))
    c.refresh(j);c.validate(j,d,'build');c.validate(j,d)
    return j,c.resolve(p['style'])

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest='op',required=True)
    for op in ['freeze','bind']:
        a=sub.add_parser(op)
        for k in (['plan','data'] if op=='freeze' else ['plan','data','mapping','style']):
            a.add_argument('--'+k,type=Path,required=True)
    a=cli.parse_args();plan=c.read(a.plan)
    targets=[a.data] if a.op=='freeze' else [a.mapping,a.style]
    need(len(set(p.resolve() for p in targets))==len(targets) and all(not p.exists() and not p.is_symlink() for p in targets),'use distinct new paths')
    if a.op=='freeze':
        d=freeze(plan);c.write(a.data,d)
        print([(t['table_id'],len(t['rows']),[q['name'] for q in t['columns']]) for t in d['tables']])
    else:
        j,s=bind(c.read(a.data),plan)
        with c.transaction(targets):c.write(a.mapping,j);c.write(a.style,s)
        print(len(j['marks']),'marks',len(j['mappings']),'links',sum(len(z.get('gaps',[])) for z in j['series']),'missing slots')
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit('Rejected: '+str(e))

