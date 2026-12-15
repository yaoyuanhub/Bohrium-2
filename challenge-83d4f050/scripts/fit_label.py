"""Conservative single-run fitting. A move needs a separate explicit authorization."""
from pathlib import Path
import _patches as pa
from _render_backends import find_system_browser,find_playwright_browser

def fit(path,p,limits):
    from playwright.sync_api import sync_playwright
    raw=Path(path).read_bytes()
    root=pa.se._pb(raw)[1]
    target=pa._svg_target(root,p)
    if len(target) or not target.get('x'):raise ValueError('need explicit single run x')
    old=target.get('x')
    target.set('data-local-probe','1')
    target.text=pa._after(p)
    svg=pa.se._ET.tostring(root,encoding='unicode')
    with sync_playwright() as pw:
        br=pw.chromium.launch(headless=True,executable_path=find_playwright_browser() or find_system_browser())
        page=br.new_page(java_script_enabled=False)
        page.route('**/*',lambda r:r.abort())
        page.set_content('<style>body{margin:0}</style>'+svg)
        fn="""x=>{
        let e=document.querySelector('[data-local-probe]'),s=e.ownerSVGElement;
        if(x!==null)e.setAttribute('x',x);
        for(let a=e;a&&a!==s;a=a.parentElement)
           if(getComputedStyle(a).clipPath!='none'||a.localName=='svg')throw Error('nested clipping');
        let m=s.getScreenCTM().inverse().multiply(e.getScreenCTM());
        if(Math.abs(m.b)+Math.abs(m.c)>1e-6||m.a<=0)throw Error('non-horizontal transform');
        let q=e.getBBox(),v=s.viewBox.baseVal;
        return [q.x*m.a+m.e,(q.x+q.width)*m.a+m.e,m.a,v.x,v.x+v.width,getComputedStyle(e).fontFamily]
        }"""
        l,r,a,left,right,font=page.evaluate(fn,None)
        info=dict(bounds=[l,r],scale=a,font=font)
        options=[]
        for L,R in limits:
            lo,hi=max(L,left)-l,min(R,right)-r
            if lo<=hi:options.append(max(lo,min(0,hi)))
        if not options:return None,dict(info,conflict='no authorized interval')
        dx=min(options,key=abs)
        if abs(dx)<.01:return None,dict(info,shift=0)
        after=str(float(old)+dx/a)
        ll,rr,*_=page.evaluate(fn,after)
        if not any(ll>=max(L,left)-.05 and rr<=min(R,right)+.05 for L,R in limits):
            raise ValueError('post-fit mismatch')
        return dict(id=p['id'],attr='x',before=old,after=after,ref=p['ref']),dict(info,shift=dx,final=[ll,rr])

def edit(scene,context):
    original=Path(context['original']);patches=[];info=[]
    for p in scene['patches']:
        patches.append(p)
        if p.get('fit_x') and p['attr']=='text' and p.get('id') and original.suffix.lower()=='.svg':
            try:
                move,record=fit(original,p,p['fit_x'])
                if move:patches.append(move)
                info.append(record)
            except Exception as ex:info.append(dict(conflict=str(ex)))
    result=pa.apply_patches(original,patches,context['output'],context['log'])
    result['fit']=info
    pa.write(Path(context['log']),result)
    return result
