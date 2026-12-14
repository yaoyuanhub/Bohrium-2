"""Plan-driven package editing. Preserve source dependencies without importing its masters."""
from opc import *
from layout import generate,tree,add_text,write_text,frame,contain,image_bytes,nextid,slots_for,size_for
from collections import Counter
from copy import deepcopy
def mime(kind):return 'application/vnd.openxmlformats-officedocument.presentationml.'+kind+'+xml'
def put_type(ct,n,t):
    item=next((x for x in ct if x.get('PartName')=='/'+n),None)
    if item is None:item=sub(ct,'ct:Override',PartName='/'+n)
    item.set('ContentType',t)
def get_type(ct,n):
    for item in ct:
        if item.get('PartName')=='/'+n:return item.get('ContentType')
    for item in ct:
        if item.get('Extension','').lower()==n.split('.')[-1].lower():return item.get('ContentType')
    raise ValueError('no content type '+n)
def prepare(d):
    pres=xml(d[PRES]); rs=rels(d,PRES);ct=xml(d[CT])
    put_type(ct,PRES,mime('presentation.main'))
    lst=one(pres,'p:sldIdLst')
    if lst is None:
        lst=node('p:sldIdLst');pres.insert(list(pres).index(one(pres,'p:sldSz')),lst)
    lst.clear()
    for a in list(rs):
        if a.get('Type').endswith('/slide'):rs.remove(a)
    for parent in list(pres.iter()):
        for child in list(parent):
            if local(child) in ('sectionLst','custShowLst'):parent.remove(child)
    for n in list(d):
        if n.startswith(('ppt/slides/','ppt/notesSlides/')) or n=='ppt/viewProps.xml.bak':d.pop(n)
    for item in list(ct):
        if item.get('PartName','').startswith(('/ppt/slides/','/ppt/notesSlides/')):ct.remove(item)
    return pres,rs,ct,lst
def prune(d,ct):
    keep=set();todo=['']
    while todo:
        n=todo.pop()
        if n in keep:continue
        keep.add(n)
        if rp(n) in d:
            keep.add(rp(n));todo.extend(links(d,n).values())
    for n in list(d):
        if n not in keep and n!=CT and not n.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/')):d.pop(n)
    for child in list(ct):
        if child.get('PartName') and child.get('PartName')[1:] not in d:ct.remove(child)
    d[CT]=enc(ct)
def note_master(d,ct,pres,rs):
    for r in rs:
        if r.get('Type').endswith('/notesMaster'):return absolute(PRES,r.get('Target'))
    path='ppt/notesMasters/notesMaster1.xml'
    master=node('p:notesMaster');g=tree(sub(master,'p:cSld'))
    add_text(g,'notes',[450000,4800000,5840000,3600000],[''],12,dict(type='body',idx=1))
    sub(master,'p:clrMap',bg1='lt1',tx1='dk1',bg2='lt2',tx2='dk2',hlink='hlink',folHlink='folHlink',**{'accent'+str(i):'accent'+str(i) for i in range(1,7)})
    sub(master,'p:notesStyle');d[path]=enc(master);put_type(ct,path,mime('notesMaster'))
    part=next((k for k in d if k.startswith('ppt/theme/') and k.endswith('.xml')),None)
    if part:
        m=node('rel:Relationships');bind(m,path,part,'theme');d[rp(path)]=enc(m)
    rid=bind(rs,PRES,path,'notesMaster')
    ls=node('p:notesMasterIdLst');sub(ls,'p:notesMasterId').set(tag('r:id'),rid)
    pres.insert(list(pres).index(one(pres,'p:sldMasterIdLst'))+1,ls)
    return path
def save_notes(d,ct,n,master,i,rs,words):
    p=f'ppt/notesSlides/notesSlide{i}.xml';nrs=node('rel:Relationships')
    bind(nrs,p,n,'slide');bind(nrs,p,master,'notesMaster');bind(rs,n,p,'notesSlide')
    root=node('p:notes');g=tree(sub(root,'p:cSld'))
    add_text(g,'notes',[450000,4800000,5840000,3600000],words.splitlines(),12,dict(type='body',idx=1))
    sub(sub(root,'p:clrMapOvr'),'a:masterClrMapping')
    d[p]=enc(root);d[rp(p)]=enc(nrs);put_type(ct,p,mime('notesSlide'))
def migrate(src,d,ct,old,new,slide_map,log,x):
    seen={};srcct=xml(src[CT])
    def copy_part(n):
        if n in seen:return seen[n]
        if n in slide_map:return slide_map[n]
        if n.startswith(('ppt/slides/','ppt/slideLayouts/','ppt/slideMasters/','ppt/notesSlides/')):raise ValueError('unmapped linked page '+n)
        if n not in src:raise ValueError('missing dependency '+n)
        suffix=pos.splitext(n)[1]
        name=pos.join(pos.dirname(n),'fit_'+sha((old+n).encode())[:15]+suffix)
        if name in d and d[name]!=src[n]:raise ValueError('dependency collision '+name)
        seen[n]=name;d[name]=src[n];put_type(ct,name,get_type(srcct,n))
        log['payloads'][name]=dict(source=n,sha256=sha(src[n]))
        if rp(n) in src:d[rp(name)]=enc(transport(n,name))
        return name
    def transport(a,b):
        rs=rels(src,a)
        for r in list(rs):
            kind=r.get('Type').split('/')[-1]
            if kind in ('slideLayout','notesSlide'):
                rs.remove(r);continue
            if kind in ('comments','commentAuthors','tags'):
                log['review'].append('not imported: '+kind);rs.remove(r);continue
            if r.get('TargetMode')=='External':
                if kind!='hyperlink':log['errors'].append('unverified external '+kind)
                continue
            dest=absolute(a,r.get('Target'))
            if dest.startswith('ppt/slides/') and dest not in slide_map:
                log['errors'].append('removed link to omitted slide '+dest)
                for parent in x.iter():
                    for child in list(parent):
                        if child.get(tag('r:id'))==r.get('Id'):parent.remove(child)
                rs.remove(r);continue
            r.set('Target',relative(b,copy_part(dest)))
        return rs
    return transport(old,new)
def adapt(page,src,original,source_info,lay,size,log,settings):
    x=xml(src[original]);oldlay=source_info['layouts'][target(src,original,'slideLayout')]
    g=one(x,'p:cSld/p:spTree')
    bg=one(x,'p:cSld/p:bg')
    if bg is not None and not page.get('keep_background'):
        one(x,'p:cSld').remove(bg);log['changes'].append('replaced local slide background')
    for n in many(x,'p:clrMapOvr'):x.remove(n)
    x.attrib.pop('showMasterSp',None)
    title,t,b=frame(lay,size);oldtitle,ot,ob=frame(oldlay,source_info['size'])
    content=[];footers=[];taken=set();edits={str(k):v for k,v in page.get('edits',{}).items()}
    if page['action']=='keep' and edits:raise ValueError('keep does not allow edits')
    for s in shapes(x):
        ph=placeholder(s);kind=(ph or {}).get('type');sid=tid(s)
        if kind in ('dt','sldNum','ftr','hdr') and not text(s):
            g.remove(s);continue
        if sid in edits:
            if typ(s)!='sp' or one(s,'p:txBody') is None:raise ValueError('edits target text shapes only')
            write_text(s,str(edits.pop(sid)).splitlines(),max(settings['min_font_pt'],26 if family(kind)=='title' else 18),bold=family(kind)=='title')
            log['changes'].append('edited shape '+sid)
        oldbox=inherited(s,oldlay)
        if oldbox is None and not text(s) and typ(s)=='sp':g.remove(s);continue
        if not oldbox:
            log['errors'].append('cannot resolve object geometry '+str(sid));continue
        if typ(s) in ('grpSp','AlternateContent','contentPart','videoFile','audioFile'):log['review'].append('inspect complex object '+str(sid))
        if typ(s)=='sp' and text(s) and (kind=='ftr' or (oldbox[1]>.84*source_info['size'][1] and re.search(r'footer|页脚',label(s),re.I))):
            footers.append((s,oldbox))
            if ph:
                one(s,'./*/p:nvPr').remove(one(s,'./*/p:nvPr/p:ph'))
                log['fallbacks'].append('retained source footer as native text')
            continue
        if family(kind)=='title' and not any(a[2] for a in content):
            content.append((s,oldbox,True))
        else:content.append((s,oldbox,False))
    if edits:raise ValueError('unresolved edit ids '+str(list(edits)))
    data=[r for r in content if not r[2]]
    if footers:
        fh=max(round(size[1]*.05),round((settings['min_font_pt']*1.35+10)*PT))
        fy=min(b[1]+b[3]+int(size[1]*.012),size[1]-fh-int(.012*size[1]))
        b[3]=min(b[3],fy-b[1]-int(.01*size[1]))
        for shape,old in footers:
            kx=size[0]/source_info['size'][0]
            rect=[round(kx*old[0]),fy,round(kx*old[2]),fh]
            move(shape,rect)
            pt=size_for(text(shape).splitlines(),rect,settings['min_font_pt'],settings['min_font_pt'],log['errors'],label(shape))
            for r in many(shape,'.//a:r'):
                pr=one(r,'a:rPr')
                if pr is None:pr=node('a:rPr');r.insert(0,pr)
                pr.set('sz',str(pt*100))
            log['changes'].append('source footer aligned to lower band '+tid(shape))
    if data:
        x0=min(z[0] for _,z,_ in data);y0=min(z[1] for _,z,_ in data)
        ww=max(z[0]+z[2] for _,z,_ in data)-x0;hh=max(z[1]+z[3] for _,z,_ in data)-y0
        k=min(b[2]/max(ww,1),b[3]/max(hh,1),max(size[0]/source_info['size'][0],size[1]/source_info['size'][1]))
    for s,orig,head in content:
        ph=placeholder(s)
        newph=title if head else None
        if not head and ph and family(ph['type'])=='body' and typ(s)=='sp':
            newph=next((p for p in slots_for(lay,('body','obj','subTitle')) if p['idx'] not in taken),None)
        if ph:
            obj=one(s,'./*/p:nvPr/p:ph')
            if newph:
                obj.set('idx',str(newph['idx']));obj.set('type',newph['type']);taken.add(newph['idx'])
            else:
                one(s,'./*/p:nvPr').remove(obj);log['fallbacks'].append('detached source slot '+str(ph['idx']))
        if head:rect=t
        else:
            rect=[round(b[0]+(b[2]-ww*k)/2+(orig[0]-x0)*k),round(b[1]+(orig[1]-y0)*k),max(1,round(orig[2]*k)),max(1,round(orig[3]*k))]
            if newph and len(data)==1:rect=newph['box']
        if min(rect[2:])<=1:log['review'].append('zero-size geometry for '+str(tid(s)))
        move(s,rect)
        if typ(s)=='tbl':
            pal=lay.get('palette',{})
            if pal.get('bg1',1)<pal.get('tx1',0):
                for tr in many(s,'.//a:tr')[1:]:
                    for cell in many(tr,'a:tc'):
                        props=one(cell,'a:tcPr')
                        if props is None:props=sub(cell,'a:tcPr')
                        if any(local(k).endswith('Fill') for k in props):continue
                        sub(sub(props,'a:solidFill'),'a:schemeClr',val='bg1')
                        for run in many(cell,'.//a:r'):
                            pr=one(run,'a:rPr')
                            if pr is None:pr=node('a:rPr');run.insert(0,pr)
                            if one(pr,'a:solidFill') is None:sub(sub(pr,'a:solidFill'),'a:schemeClr',val='tx1')
                log['changes'].append('theme contrast for inherited table body')
            for path,key,dim in [('.//a:gridCol','w',2),('.//a:tr','h',3)]:
                fields=many(s,path)
                total=sum(int(v.get(key)) for v in fields)
                for v in fields:v.set(key,str(round(int(v.get(key))*rect[dim]/max(total,1))))
        if typ(s)=='sp' and text(s):
            floor=settings['min_font_pt']
            pts=[int(v.get('sz'))//100 for v in many(s,'.//a:rPr') if v.get('sz')]
            sz=size_for(text(s).splitlines(),rect,max(pts or [28 if head else 18]),floor,log['errors'],label(s))
            for run in many(s,'.//a:r'):
                pr=one(run,'a:rPr')
                if pr is None:pr=node('a:rPr');run.insert(0,pr)
                pr.set('sz',str(max(floor*100,min(sz*100,int(pr.get('sz',sz*100))))))
                if ph and not page.get('preserve_fonts'):
                    for a in list(pr):
                        if local(a) in ('latin','ea','cs'):pr.remove(a)
    return x
def validate_plan(plan,settings,src):
    pages=plan['slides']
    if not pages or len(set(p['id'] for p in pages))!=len(pages):raise ValueError('missing or duplicate slide ids')
    if settings.get('slide_count') and int(settings['slide_count'])!=len(pages):raise ValueError('slide count differs from case')
    duration=settings.get('duration_seconds')
    if duration and abs(sum(p.get('seconds',0) for p in pages)-duration)>1:raise ValueError('duration allocation mismatch')
    used=set();drop=plan.get('drop',[])
    for p in pages:
        a=p.get('action','new')
        if a not in ('keep','edit','new'):raise ValueError('invalid action')
        if a=='new':
            if sum(bool(p.get(key)) for key in ('columns','figure','table'))>1 or (p.get('columns') and (p.get('bullets') or p.get('subtitle'))):raise ValueError('split conflicting page contents: '+str(p['id']))
            if p.get('source_slide') or not p.get('title'):raise ValueError('new pages require a title and no source_slide')
        else:
            n=p['source_slide']
            if not src or type(n)!=int or n<1 or n>len(order(src)):raise ValueError('invalid source_slide')
            if n in used and not p.get('duplicate_reason'):raise ValueError('undeclared duplicate')
            used.add(n)
    gone={x['slide'] for x in drop if x.get('reason')}
    if len(gone)!=len(drop) or used&gone or used|gone!=set(range(1,len(order(src))+1) if src else ()):
        raise ValueError('account for each original slide, including explicit dropped slides')
    if not set(settings.get('required_slides',[])).issubset(used):raise ValueError('required source slide missing')
    if settings.get('preserve_all') and gone:raise ValueError('deletion not allowed')
def build(template,start,plan,settings,root,work,out):
    d=pack(template);info=inspect(d);src=pack(start) if start else None
    sinfo=inspect(src) if src else None
    validate_plan(plan,settings,src)
    pres,rs,ct,lst=prepare(d)
    master=note_master(d,ct,pres,rs)
    pages=plan['slides'];slides=[f'ppt/slides/slide{i}.xml' for i in range(1,len(pages)+1)]
    mapped={order(src)[p['source_slide']-1]:n for p,n in zip(pages,slides) if p.get('source_slide')}
    log=dict(template_hash=digest(template),start_hash=digest(start) if start else None,removed_samples=len(info['sample_slides']),drop=plan.get('drop',[]),pages=[])
    for i,(p,n) in enumerate(zip(pages,slides),1):
        action=p.get('action','new');layout=choose(info,p);lay=info['layouts'][layout]
        row=dict(id=p['id'],number=i,action=action,source_slide=p.get('source_slide'),layout=layout,master=lay['master'],payloads={},errors=[],fallbacks=[],changes=[],review=[])
        log['pages'].append(row)
        sr=node('rel:Relationships')
        def add_image(fig):
            b,ext,iw,ih=image_bytes(fig,root,work)
            path='ppt/media/fit-'+sha(b)[:20]+'.'+ext;d[path]=b
            put_type(ct,path,'image/png' if ext=='png' else 'image/jpeg')
            row['payloads'][path]=dict(sha256=sha(b),source=fig.get('source') or fig.get('path'),ratio=iw/ih)
            return bind(sr,n,path,'image'),iw,ih
        if action=='new':
            x=generate(p,lay,info['size'],settings,add_image,row);words=p.get('notes','')
        else:
            old=order(src)[p['source_slide']-1]
            x=adapt(p,src,old,sinfo,lay,info['size'],row,settings)
            sr=migrate(src,d,ct,old,n,mapped,row,x)
            original=notes(src,old)
            words=p.get('notes',original)
            if original and words!=original:
                if action=='keep':raise ValueError('keep page cannot overwrite original notes')
                row['changes'].append('speaker notes edited')
            for part in links(src,old,'notesSlide').values():
                if any(typ(s) not in ('sp',) for s in shapes(xml(src[part]))):row['review'].append('non-text note objects not copied')
            row['changes'].append('notes rebuilt from text, source layout rebound')
        add_furniture(x,i,lay,info['size'],settings,row)
        if any(one(x,k) is not None for k in ['p:timing','p:transition']):row['review'].append('test timing and transitions in playback')
        one(x,'p:cSld').set('name',str(p['id']))
        bind(sr,n,layout,'slideLayout')
        save_notes(d,ct,n,master,i,sr,words)
        row['notes']=words
        row['expected']=[dict(id=tid(s),kind=typ(s),text=text(s),box=inherited(s,lay),slot=placeholder(s)) for s in shapes(x)]
        d[n]=enc(x);d[rp(n)]=enc(sr)
        put_type(ct,n,mime('slide'))
        sub(lst,'p:sldId',id=255+i).set(tag('r:id'),bind(rs,PRES,n,'slide'))
    d[PRES]=enc(pres);d[rp(PRES)]=enc(rs)
    prune(d,ct);save(out,d)
    return log
def add_furniture(root,i,lay,size,cfg,row):
    w,h=size;g=one(root,'p:cSld/p:spTree')
    for k,v,box0 in [('ftr',cfg.get('footer'),[int(w*.06),int(h*.95),int(w*.7),int(h*.044)]),('sldNum',str(i) if cfg.get('numbering') else '',[int(w*.86),int(h*.95),int(w*.08),int(h*.044)])]:
        if not v:continue
        slot=next(iter(slots_for(lay,[k])),None)
        b=slot['box'] if slot else box0
        if not slot:row['fallbacks'].append('no '+k+' slot')
        fsize=size_for([str(v)],b,cfg['min_font_pt'],cfg['min_font_pt'],row['errors'],k)
        s=add_text(g,k,b,[str(v)],fsize,slot,align='r' if k=='sldNum' else 'l')
        if k=='sldNum':
            r=one(s,'.//a:r');r.tag=tag('a:fld');r.set('type','slidenum')
            r.set('id','{00000000-0000-4000-8000-%012d}'%i)
