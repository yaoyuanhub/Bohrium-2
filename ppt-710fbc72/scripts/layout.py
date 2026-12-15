"""Template-relative geometry and native editable shapes."""
from opc import *
import math,struct,unicodedata,subprocess,shutil
def crop_box(a,b):
    x,y=max(a[0],b[0]),max(a[1],b[1])
    return [x,y,max(0,min(a[0]+a[2],b[0]+b[2])-x),max(0,min(a[1]+a[3],b[1]+b[3])-y)]
def lines(s):
    if isinstance(s,str):return s.splitlines()
    return [str(v.get('text','') if isinstance(v,dict) else v) for v in s or []]
def widths(line):
    return sum(1 if unicodedata.east_asian_width(c) in 'WF' else .31 if c in ' il.,:|' else .57 for c in line)
def size_for(paragraphs,b,desired,floor,issues,role):
    w,h=b[2]/PT-8,b[3]/PT-4
    for sz in range(max(int(desired),floor),floor-1,-1):
        count=sum(max(1,math.ceil(widths(t)*sz/max(w,1))) for t in paragraphs)
        if count*sz*1.24<=h+2:return sz
    issues.append('insufficient space at minimum size: '+role)
    return floor
def write_text(shape,pars,sz=None,color=None,bold=False,alignment=None):
    body=one(shape,'p:txBody')
    if body is None:body=sub(shape,'p:txBody')
    body.clear()
    pr=sub(body,'a:bodyPr',anchor='ctr' if bold else 't',wrap='square',lIns=3*PT,rIns=3*PT,tIns=PT,bIns=PT)
    sub(pr,'a:noAutofit');sub(body,'a:lstStyle')
    for line in pars or ['']:
        p=sub(body,'a:p');pp=sub(p,'a:pPr',lvl=0)
        if alignment:pp.set('algn',alignment)
        sub(pp,'a:buNone')
        r=sub(p,'a:r');rp1=sub(r,'a:rPr',lang='en-US',altLang='zh-CN')
        if re.search(r'[\u3400-\u9fff]',str(line)):
            rp1.set('lang','zh-CN');rp1.set('altLang','en-US')
        if sz:rp1.set('sz',str(round(sz*100)))
        if bold:rp1.set('b','1')
        if color:sub(sub(rp1,'a:solidFill'),'a:schemeClr',val=color)
        sub(r,'a:t').text=str(line)
def tree(root):
    g=sub(root,'p:spTree');nv=sub(g,'p:nvGrpSpPr')
    sub(nv,'p:cNvPr',id=1,name='');sub(nv,'p:cNvGrpSpPr');sub(nv,'p:nvPr')
    sub(g,'p:grpSpPr');return g
def empty():
    x=node('p:sld');g=tree(sub(x,'p:cSld'));sub(sub(x,'p:clrMapOvr'),'a:masterClrMapping')
    return x,g
def add_text(g,role,b,pars,sz,ph=None,bold=False,color=None,align=None):
    shape=sub(g,'p:sp');nv=sub(shape,'p:nvSpPr')
    sub(nv,'p:cNvPr',id=nextid(g),name='Fit '+role)
    sub(nv,'p:cNvSpPr',**({} if ph else {'txBox':1}))
    z=sub(nv,'p:nvPr')
    if ph:sub(z,'p:ph',type=ph['type'],idx=ph['idx'])
    pr=sub(shape,'p:spPr')
    if not ph or b!=ph.get('box'):move(shape,b)
    sub(sub(pr,'a:prstGeom',prst='rect'),'a:avLst')
    sub(pr,'a:noFill')
    write_text(shape,pars,sz,color,bold,align)
    return shape
def nextid(g):
    return max([int(x.get('id','0')) for x in g.iter(tag('p:cNvPr'))]+[1])+1
def picture(g,b,rid,desc,ph=None):
    x=sub(g,'p:pic');n=sub(x,'p:nvPicPr')
    sub(n,'p:cNvPr',id=nextid(g),name='Fit figure',descr=desc)
    sub(sub(n,'p:cNvPicPr'),'a:picLocks',noChangeAspect=1);sub(n,'p:nvPr')
    if ph:sub(one(n,'p:nvPr'),'p:ph',type=ph['type'],idx=ph['idx'])
    f=sub(x,'p:blipFill');sub(f,'a:blip').set(tag('r:embed'),rid);sub(sub(f,'a:stretch'),'a:fillRect')
    sp=sub(x,'p:spPr');move(x,b);sub(sub(sp,'a:prstGeom',prst='rect'),'a:avLst')
def table(g,area,rows,floor,issues,lay):
    if not rows or not max(map(len,rows)):raise ValueError('empty table')
    a=sub(g,'p:graphicFrame');nv=sub(a,'p:nvGraphicFramePr')
    sub(nv,'p:cNvPr',id=nextid(g),name='Fit table');sub(nv,'p:cNvGraphicFramePr');sub(nv,'p:nvPr')
    sub(a,'p:xfrm')
    n=max(map(len,rows)); weights=[max(5,min(42,max(widths(str(row[j])) if j<len(row) else 0 for row in rows))) for j in range(n)]
    cw=[int(area[2]*w/sum(weights)) for w in weights];cw[-1]+=area[2]-sum(cw)
    for size in range(max(18,floor),floor-1,-1):
        hs=[round((max([math.ceil(widths(str(v))*size/max(1,cw[i]/PT-12)) for i,v in enumerate(row)]+[1])*size*1.35+13)*PT) for row in rows]
        if sum(hs)<=area[3]:break
    if sum(hs)>area[3]:issues.append('table exceeds body')
    move(a,area[:3]+[sum(hs)])
    data=sub(sub(a,'a:graphic'),'a:graphicData',uri=NS['a'].rsplit('/',1)[0]+'/table')
    tb=sub(data,'a:tbl');sub(tb,'a:tblPr',firstRow=1,bandRow=1)
    grid=sub(tb,'a:tblGrid')
    for w in cw:sub(grid,'a:gridCol',w=w)
    pal=lay.get('palette',{})
    header,ink='tx1','bg1'
    if 'accent1' in pal and all(k in pal for k in ('tx1','bg1')):
        pen=max(('tx1','bg1'),key=lambda k:contrast(pal[k],pal['accent1']))
        if contrast(pal[pen],pal['accent1'])>=4.5:header,ink='accent1',pen
    for i,row in enumerate(rows):
        tr=sub(tb,'a:tr',h=hs[i])
        for j in range(n):
            tc=sub(tr,'a:tc');body=sub(tc,'a:txBody');sub(body,'a:bodyPr');sub(body,'a:lstStyle')
            p=sub(body,'a:p');r=sub(p,'a:r');pr=sub(r,'a:rPr',sz=size*100,b=int(i==0))
            sub(sub(pr,'a:solidFill'),'a:schemeClr',val=ink if not i else 'tx1')
            sub(r,'a:t').text=str(row[j]) if j<len(row) else ''
            pr=sub(tc,'a:tcPr',marL=5*PT,marR=5*PT,marT=4*PT,marB=4*PT)
            fill=sub(sub(pr,'a:solidFill'),'a:schemeClr',val=header if not i else 'bg1')
            if i%2:sub(fill,'a:shade',val=93000)
def image_bytes(fig,root,work):
    source=safe(root,fig.get('source') or fig.get('path',''))
    if source.suffix.lower()=='.pdf':
        page=int(fig['page']);bbox=fig.get('bbox',[0,0,1,1])
        x,y,x2,y2=bbox
        if not (0<=x<x2<=1 and 0<=y<y2<=1 and page>0):raise ValueError('invalid PDF crop')
        try:
            import fitz
            with fitz.open(source) as pdf:
                pg=pdf[page-1];w,h=pg.rect.width,pg.rect.height
                pix=pg.get_pixmap(matrix=fitz.Matrix(2.5,2.5),clip=fitz.Rect(x*w,y*h,x2*w,y2*h))
                return pix.tobytes('png'),'png',pix.width,pix.height
        except ImportError:
            pref=work/'crop'
            size=subprocess.check_output(['pdfinfo','-f',str(page),'-l',str(page),str(source)],timeout=10).decode(errors='replace')
            m=re.search(r'size:\s+([\d.]+) x ([\d.]+) pts',size)
            w,h=[float(v)*2 for v in m.groups()]
            params=['-x',str(int(w*x)),'-y',str(int(h*y)),'-W',str(int(w*(x2-x))),'-H',str(int(h*(y2-y)))]
            subprocess.run(['pdftoppm','-f',str(page),'-l',str(page),'-r','144','-png','-singlefile',*params,str(source),str(pref)],timeout=35,check=True)
            source=pref.with_suffix('.png')
    b=source.read_bytes()
    try:
        from PIL import Image
        im=Image.open(io.BytesIO(b));im.load()
        if im.format not in ('PNG','JPEG'):
            buf=io.BytesIO();im.save(buf,'PNG');b=buf.getvalue()
        return b,'jpg' if im.format=='JPEG' else 'png',*im.size
    except ImportError:
        if b.startswith(b'\x89PNG\r\n\x1a\n') and b'IEND' in b[-16:]:return b,'png',*struct.unpack('>II',b[16:24])
        if b[:2]==b'\xff\xd8':
            i=2
            while i+9<len(b):
                if b[i+1] in (192,193,194):
                    h,w=struct.unpack('>HH',b[i+5:i+9]);return b,'jpg',w,h
                i+=2+int.from_bytes(b[i+2:i+4],'big')
        raise ValueError('unreadable image')
def contain(b,w,h):
    k=min(b[2]/w,b[3]/h)
    return [round(b[0]+(b[2]-k*w)/2),round(b[1]+(b[3]-k*h)/2),round(k*w),round(k*h)]
def split(b,ratio=.5):
    x,y,w,h=b;gap=int(.038*w);left=int((w-gap)*ratio)
    return [x,y,left,h],[x+left+gap,y,w-left-gap,h]
def slots_for(lay,types):
    return [s for s in lay['slots'] if s['type'] in types and s['box'] and min(s['box'][2:])>0]
def frame(lay,size):
    u=lay['usable'];w,h=size
    title=next(iter(slots_for(lay,('title','ctrTitle'))),None)
    t=title['box'] if title else [u[0],u[1],u[2],int(.13*h)]
    start=max(t[1]+t[3]+int(.015*h),u[1])
    return title,t,[u[0],start,u[2],max(1,u[1]+u[3]-start)]
def generate(page,lay,size,settings,add_image,log):
    x,g=empty();w,h=size;style=page.get('layout','bullets')
    floor=settings['min_font_pt'];u=lay['usable'];issues=log['errors']
    title,t,b=frame(lay,size)
    if style in ('title','section','closing') and not title:t=[u[0],int(h*.32),u[2],int(.22*h)]
    def put(role,rect,words,desired,ph=None,heading=False,accent=None):
        if not words:return
        if not ph:log['fallbacks'].append(role+' uses a native text box')
        sz=size_for(words,rect,desired,floor,issues,role)
        shape=add_text(g,role,rect,words,sz,ph,heading,accent)
        if role.startswith('body') and page.get('columns') and len(words)>1:
            first=one(shape,'.//a:r');one(first,'a:rPr').set('b','1')
            one(first,'a:t').text=words[0].removeprefix('• ')
    put('title',t,lines(page.get('title')),page.get('title_size',32 if style=='title' else 28),title,True)
    slots=slots_for(lay,('body','obj','subTitle'))
    slots.sort(key=lambda s:s['box'][0])
    pars=lines(page.get('bullets'));body_size=page.get('body_size',20)
    if page.get('subtitle'):pars=lines(page['subtitle'])+pars
    if style in ('title','closing','section'):
        b=[u[0],t[1]+t[3]+int(.01*h),u[2],max(1,u[1]+u[3]-t[1]-t[3]-int(.01*h))]
    # A template may place its picture above the title. Respect that arrangement.
    pictures=slots_for(lay,['pic'])
    if pictures and page.get('figure') and not pars:
        ph=pictures[0];fig=page['figure'];cap=lines(fig.get('caption'))
        caption=next((s for s in slots if not all(crop_box(s['box'],ph['box'])[2:])),None)
        if not cap or caption:
            try:
                rid,iw,ih=add_image(fig)
                picture(g,contain(ph['box'],iw,ih),rid,fig.get('source_locator',''),ph)
                if cap:put('caption',caption['box'],cap,max(floor,15),caption)
            except Exception as exc:issues.append('template picture unavailable: '+str(exc))
            return x
    if b[3]<h*.12 and (pars or page.get('figure') or page.get('table')):issues.append('layout has no body space')
    def content(i,area,words):
        if not words:return
        s=slots[i] if i<len(slots) else None
        rect=crop_box(s['box'],area) if s else area
        if rect[2]<area[2]*.52 or rect[3]<area[3]*.36:s=None;rect=area
        if len(words)>1:words=['• '+a for a in words]
        put('body'+str(i+1),rect,words,body_size,s)
    if page.get('table'):
        if pars:
            head=[*b[:3],int(.23*b[3])]
            put('claim',head,pars,body_size)
            b=[b[0],b[1]+head[3],b[2],b[3]-head[3]]
        table(g,b,page['table']['rows'],floor,issues,lay)
    elif page.get('figure'):
        fig=page['figure'];area=b
        if pars:
            l,area=split(b,.45);content(0,l,pars)
        cap=lines(fig.get('caption'))
        if cap:
            ch=max(round(h*.09),round((floor*1.35+3)*PT))
            caption_area=[area[0],area[1]+area[3]-ch,area[2],ch]
            area=area[:3]+[max(1,area[3]-ch-int(.013*h))]
        try:
            rid,iw,ih=add_image(fig)
            rect=contain(area,iw,ih)
            picture(g,rect,rid,fig.get('source_locator',''))
            if cap:
                caption_area[1]=min(caption_area[1],rect[1]+rect[3]+int(.017*h))
                put('caption',caption_area,cap,max(floor,14))
                for para in many(g[-1],'.//a:pPr'):para.set('algn','ctr')
        except Exception as exc:issues.append('figure unavailable: '+str(exc))
    elif page.get('columns'):
        if len(page['columns'])!=2:raise ValueError('expected two columns')
        for i,a in enumerate(split(b)):content(i,a,lines(page['columns'][i]))
    else:content(0,b,pars)
    return x
