from core import *

def links(svg,plan,out):
    ids=index(ET.parse(svg).getroot());spec=load(plan)
    declared={x['id'] for x in spec['objects']}
    elements=[];issues=[]
    for o in spec['objects']:
        k=o['id']
        if k not in ids:issues.append(k+' missing');continue
        text=ids.get(o.get('label_id',k+'-label'),ids[k])
        s=' '.join(t.strip() for t in text.itertext() if t.strip())
        if not o.get('source'):issues.append(k+' no source')
        if o.get('label') and o['label'] not in s:issues.append(k+' label')
        elements.append(dict(o,svg_tag=tag(ids[k]),observed=s))
    for e in spec['edges']:
        k=e['id']
        if k not in ids or not e.get('source') or not e.get('type') or {e['from'],e['to']}-declared:
            issues.append(k+' check endpoints, type, source and ID');continue
        markers=[el.get(f) for el in ids[k].iter() for f in ('marker-start','marker-end','style') if 'url(' in el.get(f,'')]
        elements.append(dict(e,observed_markers=markers,check_visually='Trace geometry and direction against the original. Inspect outlines and legend.'))
    dump(out,dict(elements=elements,issues=issues));need(not issues,issues)

MEASURE=r"""row=>{
 const one=id=>{
   const list=document.querySelectorAll('#'+CSS.escape(id))
   if(list.length!==1)throw Error('missing or ambiguous '+id)
   return list[0]
 }
 const root=document.documentElement
 const point=(e,p)=>{
   const a=new DOMPoint(p.x,p.y).matrixTransform(e.getScreenCTM()).matrixTransform(root.getScreenCTM().inverse())
   if(!Number.isFinite(a.x)||!Number.isFinite(a.y))throw Error('nonfinite '+e.id)
   return [a.x,a.y]
 }
 const anchor=s=>{
   let n=one(s.id),b=n.getBBox()
   if(!(b.width*b.height>0))throw Error('zero area '+s.id)
   return point(n,{x:b.x+s.anchor[0]*b.width,y:b.y+s.anchor[1]*b.height})
 }
 let edge=one(row.id),length=edge.getTotalLength()
 if(!(length>0))throw Error('zero length '+row.id)
 let ends=[0,length].map(t=>point(edge,edge.getPointAtLength(t)))
 let css=getComputedStyle(edge),start=css.markerStart,end=css.markerEnd
 let marker=null,valid=false,reverse=false
 if((start==='none')!==(end==='none')){
    reverse=start!=='none'
    let ref=reverse?start:end,match=ref.match(/#([^"')]+)["']?\)$/)
    if(!match)throw Error('invalid reference '+row.id)
    marker=decodeURIComponent(match[1])
    valid=one(marker).localName==='marker'
    if(reverse)ends.reverse()
 }
 return {ends,marker,valid,anchors:[anchor(row.from),anchor(row.to)]}
}"""
def ports(svg,plan,out):
    from render import offline,uri
    spec=load(plan);seen=set();result=[]
    need(isinstance(spec,list) and spec,'empty ports')
    def real(x):return type(x) in (float,int) and math.isfinite(x)
    for r in spec:
        k=r['id'];t=r['tolerance']
        need(k and k not in seen and r['source'] and r['marker'] and real(t) and t>=0,'invalid connector '+k);seen.add(k)
        for s in [r['from'],r['to']]:
            a=s['anchor'];need(s['id'] and len(a)==2 and all(real(x) and 0<=x<=1 for x in a),'anchor '+k)
    with offline() as page:
        page.set_viewport_size({'width':1200,'height':720})
        page.goto(uri(svg))
        for r in spec:
            info=page.evaluate(MEASURE,r);marker=info['marker'];ends=info['ends']
            issues=[];distances=None
            if marker is None:issues.append('expected exactly one marker')
            else:
                if not info['valid'] or marker!=r['marker']:issues.append('marker mismatch')
                distances=list(map(math.dist,ends,info['anchors']))
                for key,x in zip(('from','to'),distances):
                    if x>r['tolerance']:issues.append(key+' exceeds tolerance')
            result.append({'id':r['id'],'source':r['source'],'from':info['anchors'][0],'to':info['anchors'][1],'ends':ends,'distances':distances,'marker':marker,'issues':issues})
    dump(out,result);need(not any(r['issues'] for r in result),'review '+str([r['id'] for r in result if r['issues']]))


