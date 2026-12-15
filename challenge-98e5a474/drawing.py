from core import *
import csv

def draw(spec,out):
    import matplotlib as mpl
    mpl.use('Agg')
    from matplotlib import pyplot as plt
    from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
    from matplotlib.path import Path as Route
    d=load(spec);directory(out)
    mpl.rcParams.update({'font.family':d.get('font','DejaVu Sans'),'svg.fonttype':'none','pdf.fonttype':42})
    fig,ax=plt.subplots(figsize=d.get('size',(9,5)),layout='constrained')
    ax.set_title(d.get('title',''))
    if d.get('legend'):fig.text(.02,.01,d['legend'],fontsize=9)
    sources={}
    def register(n):
        k=n['id'];need(k and k not in sources and n.get('source'),'duplicate or unsourced '+k)
        sources[k]=n['source'];return k
    if 'series' in d:
        for s in d['series']:
            k=register(s)
            with (spec.parent/s['csv']).open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
            def column(key):
                v=[float(row[s[key]]) for row in rows]
                need(v and all(map(math.isfinite,v)),k+' '+key);return v
            x,y=column('x'),column('y')
            kw=dict(label=s['label'],gid=k)
            kind=s.get('kind','scatter')
            if kind=='scatter':ax.scatter(x,y,**kw)
            elif kind=='line':ax.plot(x,y,'-o',**kw)
            else:raise ValueError('unknown series '+kind)
            if s.get('error'):
                err=column('error');need(min(err)>=0,'negative error '+k)
                ax.errorbar(x,y,yerr=err,fmt='none',ecolor='0.3',capsize=3)
        ax.set(xlabel=d['xlabel'],ylabel=d['ylabel']);ax.legend()
    else:
        ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
        boxes={}
        for n in d['nodes']:
            k=register(n);x,y=n['xy'];w,h=n.get('wh',(.22,.13))
            need(0<w/2<=x<=1-w/2 and 0<h/2<=y<=1-h/2,'bounds '+k)
            rect=FancyBboxPatch((x-w/2,y-h/2),w,h,boxstyle='round,pad=0.006',fc=n.get('fill','#e7f1f3'),ec='#245066',zorder=3,gid=k)
            ax.add_patch(rect);boxes[k]=(x,y,h,rect)
            ax.text(x,y,n['label'],ha='center',va='center',fontsize=n.get('fontsize',11),gid=k+'-label',zorder=4)
        for e in d.get('edges',[]):
            k=register(e)
            x,y,h,a=boxes[e['from']];u,v,l,b=boxes[e['to']]
            style={'flow':'-|>','activation':'-|>','association':'-','transport':'->','inhibition':'-['}[e['type']]
            pos=((x+u)/2,(y+v)/2)
            if 'return_y' in e:
                t=e['return_y'];dx=.035 if (x,y)==(u,v) else 0
                route=dict(path=Route([(x-dx,y+h/2),(x-dx,t),(u+dx,t),(u+dx,v+l/2)]))
                pos=(pos[0],t)
            else:route=dict(posA=(x,y),posB=(u,v),patchA=a,patchB=b,connectionstyle='arc3,rad='+str(e.get('bend',0)))
            ax.add_patch(FancyArrowPatch(**route,arrowstyle=style,mutation_scale=13,color='#364952',zorder=2,linestyle='--' if e.get('uncertain') else '-',gid=k))
            if e.get('label'):ax.annotate(e['label'],e.get('label_xy',pos),xytext=(0,3),textcoords='offset points',ha='center',fontsize=8,bbox=dict(fc='white',ec='none',pad=1),gid=k+'-label')
    for ext in ('svg','pdf','png'):fig.savefig(out/('figure.'+ext),dpi=d.get('dpi',220))
    plt.close(fig);dump(out/'evidence.json',sources)

