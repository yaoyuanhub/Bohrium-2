"""Editable, source-linked observations below a mechanism or on their own."""
import bio_canvas as bc
from collections import defaultdict
def checks(s,ns,es):
    obs=s.get('observations',[])
    items=ns+es+obs
    index={a['id']:a for a in items}
    if len(index)!=len(items):raise ValueError('duplicate scientific ID')
    for o in obs:
        if 'datum' in o:
            import figure_inputs as fi
            d=o['datum']
            if fi.display(d,o.get('precision',2))!=o.get('result'):raise ValueError('datum and visible result disagree')
        for k in ('context','baseline','measure','result','ref','target'):
            if not o.get(k):raise ValueError(o['id']+' missing '+k)
        if o['target'] not in {a['id'] for a in ns+es}:raise ValueError('missing observation target')
    for key,spec in s.get('requirements',{}).items():
        def matches(a):
            q=a.get('req_id')
            return key in (q if isinstance(q,list) else [q]) and (not isinstance(spec,dict) or all(a.get(k)==v for k,v in spec.get('expect',{}).items()))
        if not any(matches(a) for a in items):raise ValueError('missing or mismatched evidence '+key)
def register(c,s):
    c._linked=True
    for key,spec in s.get('requirements',{}).items():c.require(key,spec)
def group(c,o,g):
    sid=bc._sid(o['id'])
    c._L['layer-annotations'].append('<g id="'+sid+'">'+g+'</g>')
    c._observations.append(dict(o,type='observation',svg_id=sid,source_ref=o['ref']))
    c.add_decision(o['id']+' / '+o['ref']+' / '+o['measure']+' / '+o['result'])
def table(c,s,width,y):
    obs=s.get('observations',[])
    if not obs:return y
    fields=['context','baseline','measure','result']
    headers=s.get('headers',['Condition','Compared with','Readout','Observed result'])
    widths=[(width-64)*f for f in (.23,.23,.27,.27)]
    def cell(x,y,w,lines,color,weight):
        return ''.join(c._tx(x+13,y+5+(j-(len(lines)-1)/2)*20,bc._esc(t),16,weight,color) for j,t in enumerate(lines))
    def wrap(ts):return [bc._wrap(str(t),w-30,16,1) for t,w in zip(ts,widths)]
    for i,o in enumerate([None]+obs):
        lines=wrap(headers if not o else [o[k] for k in fields])
        h=max(map(len,lines))*20+24
        x=32;g=bc._rc(32,y,width-64,h,1,'#234760' if not i else ('#EEF5F8' if i%2 else '#F9FBFC'))
        for j,(w,words) in enumerate(zip(widths,lines)):
            col='#FFFFFF' if not i else ('#006D64' if j==3 else '#19364B')
            g+=cell(x,y+h/2,w,words,col,'700' if not i or j in (0,3) else '400');x+=w
        if i:group(c,o,g)
        else:c._L['layer-annotations'].append(g)
        y+=h
    c._tr(y+12);return y+12
def standalone(s,ns,es,w):
    import figure_inputs as fi
    if es:raise ValueError('do not replace a pathway with an independent chart')
    c=bc.Canvas(case_id=s.get('case_id',''),title=s['title'],subtitle=s.get('subtitle',''),width=w,height=150)
    register(c,s)
    draw=c._L['layer-annotations'].append
    def txt(x,y,t,size=16,color='#16364D',weight='700',a='middle'):
        return c._tx(x,y,bc._esc(t),size,weight,color,a)
    if s['view']=='dots':
        if s.get('observations'):raise ValueError('separate comparison and dots')
        sc=ns[0]['scale'];lo,hi=sc['domain']
        if hi<=lo or sc['clipped']:raise ValueError('need explicit non-clipped range')
        l=64+max(bc._mpx(n['label'],16,True) for n in ns);r=w-124
        if r-l<220:raise ValueError('wider graph required')
        y=106;end=y+len(ns)*55;u=(r-l)/(hi-lo)
        for i in range(5):
            x=l+(r-l)*i/4
            draw(bc._ln(x,y,x,end,'#CEE0E8',1)+txt(x,end+23,format(lo+(hi-lo)*i/4,'.4g'),14))
        draw(bc._ln(l,end,r,end,'#49657A',1.4,id='value-axis'))
        draw(txt((l+r)/2,end+52,sc['metric']+' ('+(sc['unit'] or 'unit not stated')+')'))
        for i,n in enumerate(ns):
            d=n['datum'];v=d['value'];sid=bc._sid(n['id']);prec=n.get('precision',2)
            if n['scale']!=sc:raise ValueError('incompatible scales')
            t=y+55*i+28;g=txt(34,t+5,n['label'],a='start')
            x=l if v is None else l+u*(v-lo)
            if v is not None:
                g+=bc._ln(l,t,x,t,'#A8C7D3',3)+f'<circle cx="{x:.2f}" cy="{t}" r="7" fill="{fi.paint(d,sc)}" stroke="#165267" stroke-width="2"/>'
            g+=txt(x+16,t+5,fi.display(d,prec),17,'#006258',a='start')
            draw('<g id="'+sid+'">'+g+'</g>')
            c._bindings.append(dict(svg_id=sid,kind='dot',scale=sc,datum=d,precision=prec,label=n['label']))
            c._ch.append(dict(id=n['id'],svg_id=sid,type='dot',bound=True,req_id=n.get('req_id'),source_ref=n['ref']))
            c.add_decision(sid+' / '+n['ref']+' / '+fi.display(d,prec))
        c._tr(end+76)
        return c
    obs=s['observations']
    cols=list(dict.fromkeys((o['measure'],o['baseline']) for o in obs))
    data={(o['target'],o['measure'],o['baseline']):o for o in obs}
    if len(data)!=len(obs) or len(data)!=len(ns)*len(cols):raise ValueError('specify every cell, distinguish missing and not measured')
    left=max(145,max(bc._mpx(n['label'],16,True) for n in ns)+40)
    cell=(w-left-64)/len(cols)
    if cell<140:raise ValueError('more room for columns needed')
    def lines(x,y,value,bold=True,color='#16364D'):
        words=bc._wrap(value,cell-26,16,1)
        if len(words)>2:raise ValueError('use a wider column for '+value)
        return ''.join(txt(x,y+5+20*(i-(len(words)-1)/2),t,16,color,'700' if bold else '400') for i,t in enumerate(words))
    draw(bc._rc(32,88,w-64,68,4,'#E8F0F6')+txt(48,127,s.get('row_title','Condition'),a='start'))
    for j,(m,b) in enumerate(cols):
        x=32+left+cell*(j+.5)
        draw(lines(x,122,m+' / '+b))
    y=156
    for n in ns:
        entries=[data[n['id'],m,b] for m,b in cols]
        ht=100 if any(o.get('partners') for o in entries) else 68
        sid=bc._sid(n['id']);draw('<g id="'+sid+'">'+txt(48,y+ht/2+5,n['label'],a='start')+'</g>')
        c._pn.append(dict(id=n['id'],svg_id=sid,req_id=n.get('req_id'),title=n['label'],source_ref=n['ref']))
        for j,o in enumerate(entries):
            if o['context']!=n['label']:raise ValueError('row context mismatch')
            x=32+left+cell*(j+.5);cy=y+ht/2;g=bc._ln(x-cell/2,y+10,x-cell/2,y+ht-10,'#D6E2E9')
            if o.get('partners'):
                a,b=o['partners'];widths=[bc._mpx(t,15,1)+28 for t in (a,b)]
                gap=18 if o['linked'] else 44
                if sum(widths)+gap>cell-8:raise ValueError('wider column for partners')
                l=x-(sum(widths)+gap)/2
                if o['linked']:g+=bc._ln(l+widths[0],cy-14,l+widths[0]+gap,cy-14,'#324E64',2)
                for t,z,fill in zip((a,b),widths,('#DDEEFE','#E9E4FA')):
                    g+=bc._rc(l,cy-32,z,36,18,fill,'#55728D')+txt(l+z/2,cy-9,t,15);l+=z+gap
                cy+=26
            g+=lines(x,cy,o['result'],color='#006B61' if j==len(cols)-1 else '#16364D')
            group(c,o,g)
        y+=ht;draw(bc._ln(32,y,w-32,y,'#C7D9E3'))
    c._tr(y+24);return c
