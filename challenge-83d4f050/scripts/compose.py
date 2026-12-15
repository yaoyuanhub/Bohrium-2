def synchronize(ns,es,base):
    groups=defaultdict(list)
    for n in ns:
        if n.get('anchor'):groups[n['anchor']].append(n)
    links=[(e['src'],e['dst']) for e in es if e['kind'] not in ('association','unspecified','binding','correlation') and not (e.get('feedback') or e.get('gate'))]
    parent={k:k for k in base}
    best=base.copy()
    for g in groups.values():
        if len(g)<2 or len({n.get('condition') for n in g})!=len(g):continue
        if len({(n.get('kind','process'),n.get('role',n.get('entity')),n.get('zone')) for n in g})!=1:continue
        test=parent.copy()
        for n in g:test[n['id']]=g[0]['id']
        v=defaultdict(int)
        for k,r in base.items():v[test[k]]=max(v[test[k]],r)
        for _ in range(len(base)):
            changed=False
            for a,b in links:
                if v[test[b]]<=v[test[a]]:v[test[b]]=v[test[a]]+1;changed=True
            if not changed:
                best={k:v[test[k]] for k in base};parent=test;break
    return best

def straighten(pos,ns,es,s):
    path=s.get('main_path')
    if not path or any(s.get(a) for a in ('conditions','zones','gates','locks')):return pos
    if any(e.get('label') or e.get('feedback') for e in es):return pos
    index={e['id']:e for e in es}
    if not set(path)<=index.keys():raise ValueError('invalid main_path')
    start=index[path[0]]['src'];prev=start;y=pos[start][1];new=pos.copy()
    for k in path:
        e=index[k];b=e['dst']
        if e['src']!=prev or e['kind'] not in ('activation','inhibition','conversion'):return pos
        x,old,w,h=pos[b];u,_,q,r=pos[prev]
        if x-w/2-u-q/2<44 or h>pos[start][3] or any(u<p[0]<=x for a,p in pos.items() if a!=b):return pos
        if any(b in (z['src'],z['dst']) and z['id'] not in path for z in es):return pos
        new[b]=(x,y,w,h);prev=b
    return new

"""Position semantic instances. The scene is never mutated."""
from collections import defaultdict
from statistics import median
from itertools import combinations
import bio_canvas as bc

def order(columns,edges,locked):
    def quality(cols):
        pos={u:(i,j) for i,c in enumerate(cols) for j,u in enumerate(c)}
        spans=[(i,a,b) for u,v in edges for i,a in [pos[u]] for j,b in [pos[v]] if j==i+1]
        return (sum(i==j and (a-c)*(b-d)<0 for (i,a,b),(j,c,d) in combinations(spans,2)),sum(abs(a-b) for i,a,b in spans))
    best=[list(c) for c in columns]
    for direction in (1,-1,1):
        for i in list(range(len(best)))[::direction]:
            if any(u in locked for u in best[i]) or len(best[i])>24:continue
            adjacent={v:j for j,v in enumerate(best[i-direction])} if 0<=i-direction<len(best) else {}
            def rank(u):
                return median([adjacent[v] for a,b in edges for w,v in [(a,b),(b,a)] if w==u and v in adjacent] or [best[i].index(u)])
            for j in range(len(best[i])):
                test=best.copy();line=best[i].copy()
                if not j:line.sort(key=rank)
                else:line[j-1],line[j]=line[j],line[j-1]
                test[i]=line
                if quality(test)<quality(best):best=test
    return best


from pathlib import Path
import math
import figure_inputs as fi

def measure(labels):
    # One local batch per build. Return advance widths in SVG units.
    jobs=list(dict.fromkeys(labels))
    try:
        from playwright.sync_api import sync_playwright
        from _render_backends import find_system_browser,find_playwright_browser
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True,executable_path=find_playwright_browser() or find_system_browser())
            page=b.new_page()
            values=page.evaluate("""jobs=>{const c=document.createElement('canvas').getContext('2d');
            return jobs.map(([s,size,w])=>{c.font=w+' '+size+'px Arial,Helvetica,sans-serif';
            const m=c.measureText(s);return Math.max(m.width,m.actualBoundingBoxRight+m.actualBoundingBoxLeft)})}""",jobs)
            b.close()
        return dict(zip(jobs,values))
    except Exception:
        return {(s,f,w):bc._mpx(s,f,w>=600)*1.18 for s,f,w in jobs}

import readouts as ro
def expand(s):
    ns=[dict(n) for n in s.get('nodes',[])];es=[dict(e) for e in s.get('relations',[])]
    for ev in s.get('events',[]):
        k=ev['id']
        ns.append({**{a:v for a,v in ev.items() if a not in ('modifiers','inputs','outputs')},'kind':'process'})
        for group in ('inputs','outputs','modifiers'):
            for j,item in enumerate(ev.get(group,[])):
                o=dict(id=item) if isinstance(item,str) else item
                a,b=o['id'],k
                if group=='outputs':a,b=b,a
                if group=='modifiers' and not o.get('kind'):raise ValueError('specify modifier role')
                d={key:ev[key] for key in ('condition','ref') if key in ev}
                d.update(ev.get('defaults',{}))
                d.update({key:v for key,v in o.items() if key not in ('id','eid')})
                d.setdefault('kind','conversion')
                es.append(dict(d,id=o.get('eid',k+'-'+group+str(j)),src=a,dst=b))
    for n in ns:
        codes=n.get('ptm')
        if isinstance(codes,(list,tuple)) and len(codes)>4:
            raise ValueError('more than four modification badges: use a site label or event')
        if codes and not n.get('ref'):raise ValueError('site needs a source locator')
    for e in es:
        if e.get('ptm') and not isinstance(e['ptm'],str):
            raise ValueError('use one text label for supported sites on a reaction')
        e.setdefault('support','unreported')
        if not e.get('directness'):
            e['directness']='direct' if e['kind'] in ('association','correlation','unspecified') else 'hypothetical'
    where={n['id']:n.get('condition') for n in ns}
    for e in es:
        if not e.get('ref'):raise ValueError('missing source '+e['id'])
        if s.get('conditions'):
            a,b=where[e['src']],where[e['dst']]
            if a!=b or e.get('condition',a)!=a:raise ValueError('check condition of '+e['id'])
            e.setdefault('condition',a)
    ro.checks(s,ns,es)
    return ns,es

def levels(ids,es,initial,focus):
    # Active recursion stack identifies return edges without reversing them.
    edges=defaultdict(list)
    for e in es:
        if not e.get('feedback') and not (e.get('gate') and e['kind']=='translocation') and e['kind'] not in ('binding','association','correlation','unspecified'):
            edges[e['src']].append(e['dst'])
    seen=set();seq=[];back=set()
    def visit(k,active):
        if k in seen:return
        seen.add(k)
        for v in edges[k]:
            if v in active:back.add((k,v))
            else:visit(v,active|{v})
        seq.append(k)
    for u in list(focus)+ids:
        if u in ids:visit(u,{u})
    for u in reversed(seq):
        for v in edges[u]:
            if (u,v) not in back:initial[v]=max(initial[v],initial[u]+1)
    return initial

def plan(ns,es,s,width,metrics,align):
    ids=[n['id'] for n in ns]
    if not ids or len(set(ids))!=len(ids):raise ValueError('empty or duplicate instances')
    if any(e[t] not in ids for t in ('src','dst') for e in es):raise ValueError('unknown endpoint')
    pairs=[(e['src'],e['dst']) for e in es]
    rows=s.get('conditions',[]) or [dict(id=None,label='')]
    lanes=[r['id'] for r in rows]
    if any(n.get('condition') not in lanes for n in ns):raise ValueError('assign every instance to its condition')
    ranks=levels(ids,es,{n['id']:n.get('stage',0) for n in ns},s.get('focus',[]))
    compact=not es and not any('stage' in n for n in ns)
    if compact:
        for lane in lanes:
            line=[n for n in ns if n.get('condition')==lane]
            for j,n in enumerate(line):ranks[n['id']]=j
    if align and len(rows)>1 and not compact:ranks=synchronize(ns,es,ranks)
    if compact and align and len(rows)>1:
        keys=list(dict.fromkeys(n.get('anchor') for n in ns))
        if None not in keys:
            for n in ns:ranks[n['id']]=keys.index(n['anchor'])
    stages=sorted(set(ranks.values()))
    title=max([metrics[r['label'],15,700] for r in rows]+[0])
    inset=36+(min(225,title+38) if title else 0)
    gap=max([88 if es else 18]+[metrics[e.get('label',''),13,500]+34 for e in es])
    gap=max([gap]+[metrics[e['ptm'],13,700]+62 for e in es if e.get('ptm')])
    space=width-inset-36-gap*(len(stages)-1)
    if space<108*len(stages):raise ValueError('use fewer stages or wider canvas')
    sizes={}
    for n in ns:
        w=max(metrics[n['label'],15,700],metrics[n.get('state',''),13,500])
        sizes[n['id']]=max(130,w+54)
    weights=[max(sizes[k] for k in ids if ranks[k]==i) for i in stages]
    widths=[space*w/sum(weights) for w in weights]
    if compact:widths=[space/len(stages)]*len(stages)
    pos={};bound=[];top=106
    for row in rows:
        lane=row['id']
        group=[n for n in ns if n.get('condition')==lane]
        cols=[[n['id'] for n in group if ranks[n['id']]==i] for i in stages]
        locks=set(s.get('locks',[]))|{n['id'] for n in group if n.get('anchor') or n.get('zone')}
        cols=order(cols,[(a,b) for a,b in pairs if a in sum(cols,[]) and b in sum(cols,[])],locks)
        tallest=0;dims={}
        for i,col in enumerate(cols):
            for k in col:
                n=next(a for a in group if a['id']==k)
                lines=bc._wrap(n['label'],widths[i]-50,15,1)
                extra=bc._wrap(n.get('state',''),widths[i]-50,13) if n.get('state') else []
                dims[k]=max(62,24+21*(len(lines)+len(extra)+int('datum' in n)))
                tallest=max(tallest,dims[k])
        zones=s.get('zones',[])
        tracks=max(len(zones),max(map(len,cols)))
        if zones:
            for col in cols:
                z=[next(n['zone'] for n in group if n['id']==k) for k in col]
                if len(set(z))!=len(z):raise ValueError('separate same-zone stages')
        pitch=tallest+(128 if zones else 64) if tracks>1 else tallest+36
        h=tracks*pitch
        for i,col in enumerate(cols):
            x=inset+sum(widths[:i])+i*gap+widths[i]/2
            for j,k in enumerate(col):
                y=top+h*(j+.5)/len(col)
                if zones:
                    zone=next(n['zone'] for n in group if n['id']==k)
                    y=top+pitch*([z['id'] for z in zones].index(zone)+.5)+10
                pos[k]=(x,y,widths[i],dims[k])
        bound.append((row,top,h,inset));top+=h+14
    return pos,bound,top

def route(a,b,pos,outer,feedback=False):
    x,y,w,h=pos[a];u,v,p,q=pos[b]
    if feedback or u<x:
        return dict(port_src='s',port_dst='s',via=[(x,outer),(u,outer)])
    if x==u:return {}
    blocks=[]
    for k,(xx,yy,ww,hh) in pos.items():
        if k in (a,b) or not x<xx<u:continue
        if abs(yy-y-(v-y)*(xx-x)/(u-x))<hh/2+18+abs((v-y)*ww/(2*(u-x))):blocks.append(yy+hh/2)
    if blocks:return dict(port_src='s',port_dst='s',via=[(x,outer),(u,outer)])
    return {}

def fan_routes(pos,es,s):
    # Reserve a free inter-column gutter only for a simple two-way fork.
    if s.get('gates') or s.get('zones') or s.get('conditions'):return {}
    outbound=defaultdict(list); incoming=defaultdict(int)
    for e in es:
        outbound[e['src']].append(e)
        incoming[e['dst']]+=1
    routes={}
    for key,edges in outbound.items():
        x,y,w,h=pos[key]
        arms=[e for e in edges if pos[e['dst']][0]>x]
        if len(arms)!=2 or any(e.get('label') or e.get('feedback') or e.get('ptm') or
            e['kind'] not in ('inhibition','activation','conversion') or incoming[e['dst']]!=1 for e in arms):continue
        arms.sort(key=lambda e:pos[e['dst']][1])
        (u,a,wa,ha),(v,b,wb,hb)=[pos[e['dst']] for e in arms]
        if u!=v or any(x<xx<u for xx,*_ in pos.values()):continue
        if any(e['src']!=key and min(pos[e['src']][0],pos[e['dst']][0])<=x and
               max(pos[e['src']][0],pos[e['dst']][0])>=u for e in es):continue
        left=x+w/2;right=u-max(wa,wb)/2
        if right-left<78 or b-a<(ha+hb)/2+24:continue
        if min(abs(y-a),abs(y-b))>h*.25:continue
        near,far=(0,1) if abs(y-a)<=abs(y-b) else (1,0)
        # Avoid a right-angle turn on the short, already aligned arm.
        if abs(y-(a,b)[near])>1:continue
        routes[arms[near]['id']]=dict(port_src='e',port_dst='w')
        offset=.30 if far else -.30
        mid=(left+right)/2
        routes[arms[far]['id']]=dict(port_src='e:'+str(offset),port_dst='w',
            via=[(mid,y+h*offset),(mid,(a,b)[far])])
    return routes

def compose(s,context=None):
    if s.get('action')=='edit':
        from fit_label import edit
        return edit(s,context)
    ns,es=expand(s)
    width=s.get('width',1020)
    labels=[(n['label'],15,700) for n in ns]+[(n.get('state',''),13,500) for n in ns]
    labels+=[(r['label'],15,700) for r in s.get('conditions',[])]+[('',15,700)]
    labels+=[(e.get('label',''),13,500) for e in es]
    if s.get('view') in ('dots','matrix'):return ro.standalone(s,ns,es,width)
    labels+=[(e['ptm'],13,700) for e in es if e.get('ptm')]
    metrics=measure(labels)
    pos,bounds,bottom=plan(ns,es,s,width,metrics,(context or {}).get('align',True))
    if (context or {}).get("straighten",True):pos=straighten(pos,ns,es,s)
    c=bc.Canvas(width=width,height=bottom+22,title=s['title'],subtitle=s.get('subtitle',''),case_id=s.get('case_id',''))
    ro.register(c,s)
    c._sf=1.18
    # Do not split protected tokens to satisfy the width.
    for n in ns:
        x,y,w,h=pos[n['id']]
        if any(bc._mpx(line,14.4,1)>w-28 for line in bc._wrap(n['label'],w-32,14.4,1)):
            raise ValueError('unbreakable label needs a wider stage: '+n['id'])
    for row,y,h,inset in bounds:
        if row.get('label'):
            c._L['layer-panels'].append(bc._rc(21,y,width-42,h,10,'#F2F6FA'))
            c.add_text_note(row['label'],35,y+h/2-11,w=inset-43,fs=15,bold=True,color='#174767')
        for j,z in enumerate(s.get('zones',[])):
            y0=y+j*h/len(s['zones'])
            c._L['layer-panels'].append(bc._rc(inset-10,y0,width-inset-15,h/len(s['zones'])-4,6,'#EDF5F5' if j%2==0 else '#F4F3F9'))
            c.add_text_note(z['label'],inset,y0+22,fs=13,bold=True)
    focus=set(s.get('focus',[]))
    for n in ns:
        k=n['id'];x,y,w,h=pos[k]
        if n.get('membrane'):raise ValueError('use gates for membrane anchors')
        opts=dict(nid=k,label=n['label'],cx=x,cy=y,w=w,h=h,auto_size=False,kind=n.get('kind','process'),shape=n.get('shape'),members=n.get('members'),species=n.get('species','unknown'),aliases=n.get('aliases'),ptm=n.get('ptm'),req_id=n.get('req_id'),entity_id=n.get('entity',k),condition=n.get('condition'),compartment=n.get('zone'),stroke='#18796D' if k in focus else '#8396AB')
        if 'datum' in n:fi.add_bound_node(c,opts,n['datum'],n['scale'],n.get('precision',2))
        else:c.add_node(**opts,sublabel=n.get('state'),source_ref=n['ref'])
    gates={}
    for gate in s.get('gates',[]):
        if len(bounds)!=1 or len(s.get('zones',[]))!=2:raise ValueError('gate requires two zones in a single view')
        row,y,h,inset=bounds[0]
        gx=pos[gate['instance']][0];gy=y+h/2
        # Leave an actual aperture. No receptor silhouette or asserted stoichiometry.
        for j,(start,end) in enumerate(((inset,gx-20),(gx+20,width-30))):
            c.add_membrane(gate['id']+str(j),start,gy,end,gy,thickness=12)
        side=1 if gx<width/2 else -1
        parts=[bc._rc(gx+offset,gy-18,12,36,5,'#C0E7E4','#136965',1.4) for offset in (-22,10)]
        parts.append(c._tx(gx+side*32,gy-14,bc._esc(gate['label']),13,'700','#136965','start' if side==1 else 'end'))
        c._L['layer-nodes'].append('<g id="'+bc._sid(gate['id'])+'">'+''.join(parts)+'</g>')
        c.add_decision(gate['label']+' '+gate['ref'])
        gates[gate['id']]=(gx,gy)
    count=0
    forks=fan_routes(pos,es,s) if (context or {}).get('fan',True) else {}
    for e in sorted(es,key=lambda e:e['id'] not in focus):
        a,b=e['src'],e['dst']
        r=route(a,b,pos,bottom+count*22,e.get('feedback'))
        if r:count+=1
        elif pos[a][0]<pos[b][0]:
            for option,k,side,key,other in [('port_src',a,'e','src','dst'),('port_dst',b,'w','dst','src')]:
                peers=sorted([q for q in es if q[key]==k and pos[q['src']][0]<pos[q['dst']][0]],key=lambda q:pos[q[other]][1])
                if len(peers)>1:r[option]=side+':'+str(.58*(peers.index(e)/(len(peers)-1)-.5))
        if gates and (pos[a][1]-gy)*(pos[b][1]-gy)<0:
            xmid,ymid=gates[e['gate']]
            if max(abs(pos[k][0]-xmid) for k in [a,b])>1:raise ValueError('align transport with channel')
            r=dict(via=[(xmid,ymid)])
        if e['id'] in forks:r=forks[e['id']]
        c.add_edge(a,b,eid=e['id'],ptm=e.get('ptm'),req_id=e.get('req_id'),polarity=e['kind'],directness=e.get('directness','direct'),label=e.get('label'),source_ref=e['ref'],condition=e.get('condition'),support=e.get('support') or 'unreported',style='straight',stroke_w=2.7 if e['id'] in focus else 2.1,**r)
    bottom+=count*22
    for note in s.get('notes',[]):
        c.add_text_note(note['text'],36,bottom,w=width-72,fs=15,bold=True)
        c.add_decision(note['ref']+' '+note['text']);bottom=c._bot+14
    c._tr(bottom)
    ro.table(c,s,width,bottom+4)
    if len(c._uk)==1 and not es:c._uk.clear()
    if c._bindings:c._uk[:]=[k for k in c._uk if any(n.get('kind','process')==k and 'datum' not in n for n in ns)]
    if es or c._up:c.add_auto_legend()
    elif c._bindings:fi.scale_legend(c)
    return c
