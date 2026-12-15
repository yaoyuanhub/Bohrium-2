from core import *
from graphlib import TopologicalSorter
from statistics import mean
import textwrap

def layers(spec,out):
    from drawing import draw
    d=load(spec);nodes=d['nodes'];parents={n['id']:set() for n in nodes}
    need(nodes and len(nodes)==len(parents) and all(parents),'empty or duplicate node')
    returns=[]
    for e in d.get('edges',[]):
        a,b=e['from'],e['to']
        need(a in parents and b in parents,'endpoint '+e['id'])
        if e.get('feedback'):returns.append(e);e.setdefault('bend',.38)
        else:parents[b].add(a)
    depth={}
    for k in TopologicalSorter(parents).static_order():
        depth[k]=1+max((depth[a] for a in parents[k]),default=-1)
    C=max(depth.values())+1
    cols=[[] for _ in range(C)]
    for n in nodes:cols[depth[n['id']]].append(n)
    M=max(map(len,cols));F=len(returns)
    margin=min(.28,.08+.04*F) if F else 0
    for i,e in enumerate(returns):e['return_y']=1-margin*(i+.5)/F
    positions={}
    def rank(n):
        ps=parents[n['id']]
        return mean(positions[k] for k in ps) if ps else .5
    for c,col in enumerate(cols):
        for i,n in enumerate(sorted(col,key=rank)):
            t=positions[n['id']]=(i+.5)/len(col)
            n.update(xy=[(c+.5)/C,(1-margin)*(1-t)],wh=[.72/C,.49*(1-margin)/M],label='\n'.join(textwrap.wrap(n['label'],21,break_on_hyphens=False)))
    d.setdefault('size',[max(6,2.6*C),max(4,1.6*M)])
    p=directory(out)/'placed.json';dump(p,d);draw(p,out)

def tree(spec,out):
    from PIL import ImageFont
    from matplotlib.font_manager import findfont,FontProperties
    from render import proof
    d=load(spec);family=d.get('font','DejaVu Sans')
    font=ImageFont.truetype(findfont(FontProperties(family=family)),15)
    seen=set();objects={}
    def measure(n,top=False):
        k=n['id']
        need(k and not re.search(r'\s',k) and k not in seen,'invalid ID '+k);seen.add(k)
        for f in ['source','label']+([] if top else ['membership_source']):need(n.get(f,'').strip(),f+' '+k)
        lines=n['label'].strip().split('\n');H=16+21*len(lines)
        T=math.ceil(max(font.getlength(t) for t in lines))+32
        kids=n.get('members',[]);count=len(kids)
        if not kids:return n,lines,max(T,108),H+16,[]
        c=n.get('columns',min(2,count))
        need(type(c)==int and 1<=c<=count,'columns '+k)
        sizes=list(map(measure,kids))
        widths=[max(s[2] for s in sizes[i::c]) for i in range(c)]
        heights=[max(s[3] for s in sizes[i:i+c]) for i in range(0,count,c)]
        children=[]
        for i,s in enumerate(sizes):
            row,col=divmod(i,c)
            children.append((s,16+sum(widths[:col])+12*col,H+12+sum(heights[:row])+12*row))
        return n,lines,max(T,32+sum(widths)+12*(c-1)),H+16+sum(heights)+12*len(heights),children
    def add(parent,name,**attrs):return ET.SubElement(parent,name,{k.replace('_','-'):str(v) for k,v in attrs.items()})
    def paint(parent,s,x,y,ax,ay,key=None,depth=0):
        n,lines,w,h,children=s;k=n['id']
        g=add(parent,'g',id=k,transform=f'translate({x} {y})')
        add(g,'title').text=n['label'];add(g,'desc').text=n['source']
        objects[k]=dict(parent=key,label=n['label'],source=n['source'],membership_source=n.get('membership_source'),box_viewbox=[ax+x,ay+y,w,h])
        bg=['#eff5f7','#e5efec'][depth%2] if children else 'white'
        add(g,'rect',width=w,height=h,rx=8,stroke='#476774',fill=n.get('fill',bg))
        t=add(g,'text',x=16,y=31,font_family=family,font_size=15,fill='#203d4b')
        for i,line in enumerate(lines):add(t,'tspan',x=16,dy=21 if i else 0).text=line
        for child,u,v in children:paint(g,child,u,v,ax+x,ay+y,k,depth+1)
    s=measure(d['root'],True);w,h=s[2]+24,s[3]+24
    root=ET.Element('svg',xmlns='http://www.w3.org/2000/svg',width=str(w),height=str(h),viewBox=f'0 0 {w} {h}')
    add(root,'title').text=d.get('title') or d['root']['label']
    add(root,'desc').text='Enclosure denotes documented membership only. Areas and distances are not to scale.'
    paint(root,s,12,12,0,0)
    svg=directory(out)/'hierarchy.svg'
    ET.ElementTree(root).write(svg,encoding='utf-8',xml_declaration=True)
    dump(out/'hierarchy-map.json',dict(figure=svg.name,objects=objects))
    proof(svg,out,dpi=d.get('dpi',180))

