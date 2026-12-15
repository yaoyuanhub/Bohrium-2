"""Re-open the saved file. Gate on observations, never on a build success flag."""
from opc import *
from layout import crop_box
from evidence import verify,flat,norm,table_evidence
from collections import Counter
def object_summary(x,lay):
    return [dict(id=tid(s),name=label(s),kind=typ(s),text=text(s),box=inherited(s,lay),slot=placeholder(s),
                 points=[int(a.get('sz'))/100 for a in many(s,'.//a:rPr') if a.get('sz')]) for s in shapes(x)]
def graph(d):
    errors=[]
    for n in d:
        if n.endswith('.rels'):
            p=pos.join(pos.dirname(pos.dirname(n)),pos.basename(n)[:-5])
            ids=[]
            for r in xml(d[n]):
                ids.append(r.get('Id'))
                if r.get('TargetMode')=='External':continue
                dest=absolute(p,r.get('Target').split('#')[0])
                if dest not in d:errors.append(n+' broken target '+dest)
            if len(set(ids))!=len(ids):errors.append(n+' duplicate relationship id')
        elif n.endswith('.xml'):
            x=xml(d[n])
            ids={e.get('Id') for e in rels(d,n)}
            for item in x.iter():
                for k,v in item.attrib.items():
                    if k.startswith('{'+NS['r']+'}') and v and v not in ids:errors.append(n+' dangling '+v)
    return errors
def contrast_boxes(objects,w,h):
    result=[];review=[]
    for j,a in enumerate(objects):
        box1=a['box']
        if not box1:
            if a['text'] or a['kind'] not in ('sp',):result.append('missing geometry '+a['name'])
            continue
        l,t,b,c=box1
        if min(l,t)<-PT or l+b>w+PT or t+c>h+PT or min(b,c)<0:result.append('out of bounds '+a['name'])
        if a['kind'] not in ('pic','tbl','chart') and not a['text']:continue
        for prev in objects[:j]:
            if not prev['box'] or (not prev['text'] and prev['kind'] not in ('pic','tbl','chart')):continue
            z=crop_box(box1,prev['box'])
            frac=z[2]*z[3]/max(1,min(b*c,prev['box'][2]*prev['box'][3]))
            if frac>.025:review.append('overlap %.1f%% %s / %s'%(frac*100,prev['name'],a['name']))
    return result,review
def dependency_set(d,path):
    paths=set();stack=[path]
    while stack:
        p=stack.pop()
        for r in rels(d,p):
            if r.get('TargetMode')=='External' or r.get('Type').split('/')[-1] in ('slide','slideLayout','notesSlide','slideMaster','theme','comments','tags'):continue
            dest=absolute(p,r.get('Target'))
            if dest not in paths and dest in d:paths.add(dest);stack.append(dest)
    return paths
def independent(pptx,template,start,plan,settings,index,log):
    d=pack(pptx);td=pack(template);info=inspect(td);w,h=canvas(d)
    errors=graph(d);review=[];output=[];roles={}
    if digest(template)!=log['template_hash']:errors.append('source template changed')
    if [w,h]!=info['size']:errors.append('canvas mismatch')
    if protected(d)!=info['protected']:errors.append('master/layout/theme hash drift')
    actual=order(d);planned=plan['slides']
    if len(set(actual))!=len(actual) or len(actual)!=len(planned) or len(actual)!=int(settings.get('slide_count') or len(actual)):errors.append('count/duplicate mismatch')
    if len(log['pages'])!=len(planned):errors.append('build record length differs')
    if not actual:errors.append('empty presentation')
    if start:
        src=pack(start)
        if digest(start)!=log['start_hash']:errors.append('original deck changed')
    for i,(n,page,record) in enumerate(zip(actual,planned,log['pages']),1):
        fail=list(record['errors']);inspect_list=list(record['review']);delta=[]
        x=xml(d[n]);id_=one(x,'p:cSld').get('name')
        if id_!=str(page['id']) or id_!=str(record['id']):fail.append('wrong slide order or identity')
        if x.get('show','1')=='0':fail.append('hidden slide')
        laypath=target(d,n,'slideLayout')
        if laypath!=record['layout'] or laypath not in info['layouts']:fail.append('wrong layout relationship')
        lay=info['layouts'].get(laypath,info['layouts'][record['layout']])
        master=target(d,laypath,'slideMaster')
        if master!=lay['master'] or master!=record['master']:fail.append('wrong master')
        if master not in links(d,PRES,'slideMaster').values():fail.append('master not bound to presentation')
        items=object_summary(x,lay);facts=[];filled=[];textboxes=[]
        e,r=contrast_boxes(items,w,h);fail.extend(e);inspect_list.extend(r)
        if len({a['id'] for a in items})!=len(items):fail.append('duplicate shape id')
        for elem in many(x,'.//a:graphicData'):
            if one(elem,'a:tbl') is not None and elem.get('uri')!='http://schemas.openxmlformats.org/drawingml/2006/table':fail.append('unrecognized table schema')
        for a in items:
            ph=a['slot'];name=a['name']
            if ph and (a['text'] or a['kind'] in ('pic','chart','tbl')):
                filled.append(ph['idx'])
                if not any(p['idx']==ph['idx'] and family(p['type'])==family(ph['type']) for p in lay['slots']):fail.append('unbound placeholder '+name)
            elif a['text'] and a['kind']=='sp':textboxes.append(a['id'])
            if any(f<settings['min_font_pt'] for f in a['points']):fail.append('below required font '+name)
            if name not in ('Fit ftr','Fit sldNum'):
                lines=[line.lstrip('• ') for line in a['text'].splitlines()]
                if page.get('columns') and name.startswith('Fit body') and lines:
                    lines=[lines[0]]+[lines[0]+' '+line for line in lines[1:]]
                facts.extend(lines)
            if name in ('Fit title','Fit ftr','Fit sldNum') and a['box']:
                key=laypath+' '+name
                if roles.setdefault(key,a['box'])!=a['box']:fail.append('inconsistent '+name)
        if len(filled)!=len(set(filled)):fail.append('duplicate written slot')
        if page.get('require_slots') and not set(page['require_slots']).issubset(filled):fail.append('required slot unused')
        if len(items)!=len(record['expected']):fail.append('shape count changed')
        for a,b in zip(items,record['expected']):
            if any(a[k]!=b[k] for k in ('kind','id','box','text','slot')):fail.append('changed shape '+a['name'])
        if page.get('action','new')=='new':
            if not any(flat(page['title'])==flat(a['text']) for a in items):fail.append('title differs from plan')
            if page.get('table') and not any(a['kind']=='tbl' for a in items):fail.append('native table absent')
            if page.get('figure') and not any(a['kind']=='pic' for a in items):fail.append('picture absent')
        script=notes(d,n)
        if not script or norm(script)!=norm(record['notes']):fail.append('missing or different notes')
        if flat(script)==flat(' '.join(facts)):inspect_list.append('notes repeat displayed text')
        deps=dependency_set(d,n)
        for path,meta in record['payloads'].items():
            if path not in deps or sha(d.get(path,b''))!=meta['sha256']:fail.append('payload changed '+path)
            if meta.get('ratio'):
                for s in shapes(x):
                    blip=one(s,'.//a:blip')
                    if blip is not None and links(d,n).get(blip.get(tag('r:embed')))==path:
                        b=box(s)
                        if not b or abs(b[2]/max(1,b[3])/meta['ratio']-1)>.01:fail.append('distorted image')
        if page.get('source_slide'):
            old=order(src)[page['source_slide']-1];before=shapes(xml(src[old]))
            orig={tid(s):s for s in before}
            final={s['id']:s for s in items}
            for k,obj in orig.items():
                if not text(obj) and typ(obj)=='sp' and placeholder(obj):continue
                if k not in final or typ(obj)!=final[k]['kind']:fail.append('source object lost '+k);continue
                wanted=page.get('edits',{}).get(k,text(obj))
                if norm(final[k]['text'])!=norm(wanted):fail.append('source text changed '+k)
                if text(obj)!=final[k]['text']:delta.append(dict(id=k,before=text(obj),after=final[k]['text']))
            expected=Counter(sha(src[p]) for p in dependency_set(src,old))
            observed=Counter(sha(d[p]) for p in deps)
            if expected-observed:fail.append('source media/chart/workbook changed')
            if page['action']=='keep' and norm(script)!=norm(notes(src,old)):fail.append('original notes changed')
        ev=verify(page,index,facts+[script])
        ev['native_tables']=[];ev['assets']=[]
        for shape in shapes(x):
            if typ(shape)=='tbl':
                cells=[[text(v) for v in many(tr,'a:tc')] for tr in many(shape,'.//a:tr')]
                if page.get('action','new')=='new' and page.get('table'):
                    wanted=[[str(c) for c in row] for row in page['table']['rows']]
                    if cells!=[r+['']*(max(map(len,wanted))-len(r)) for r in wanted]:ev['errors'].append('output table differs from plan')
                er,rv,hits=table_evidence(cells,ev['evidence'],index)
                ev['native_tables'].append(dict(shape_id=tid(shape),cells=cells,matched_rows=hits))
                ev['errors'].extend(er);ev['review'].extend(rv)
            if typ(shape) in ('pic','chart'):
                for a in many(shape,'.//a:blip')+many(shape,'.//c:chart'):
                    ref=a.get(tag('r:embed')) or a.get(tag('r:id'))
                    path=links(d,n).get(ref)
                    meta=record['payloads'].get(path,{})
                    if not path or path not in d:fail.append('missing embedded image/chart '+label(shape));continue
                    ev['assets'].append(dict(kind=typ(shape),shape_id=tid(shape),part=path,sha256=sha(d[path]),original_part=meta.get('source'),
                                             source_slide=page.get('source_slide'),source_deck_sha256=log['start_hash'] if page.get('source_slide') else None,
                                             cached_values=[q.text for q in many(xml(d[path]),'.//c:v')] if typ(shape)=='chart' else None))
            tr=transform(shape)
            if tr is not None and int(tr.get('rot','0'))%21600000:inspect_list.append('inspect rotated shape '+label(shape))
        if page.get('source_slide') and not any(r['location']==page['source_slide'] and r.get('source_sha256')==log['start_hash'] for r in ev['evidence']):
            ev['review'].append('link original slide to source deck quote')
        fail.extend(ev['errors']);inspect_list.extend(ev['review'])
        row=dict(number=i,id=id_,part=n,source_slide=page.get('source_slide'),master=master,layout=laypath,theme=info['masters'][lay['master']]['theme'],
                 actual_slots=filled,free_textboxes=textboxes,fallbacks=record['fallbacks'],shapes=items,notes=script,
                 object_changes=delta,dependencies={p:sha(d[p]) for p in sorted(deps)},science=ev,
                 errors=sorted(set(fail)),review=sorted(set(inspect_list)))
        output.append(row)
        errors.extend('page %d: %s'%(i,s) for s in row['errors'])
        review.extend('page %d: %s'%(i,s) for s in row['review'])
    return dict(sha256=digest(pptx),size=[w,h],count=len(actual),pages=output,errors=errors,review=review,
                status='fail' if errors else 'review' if review else 'pass',protected_parts=len(info['protected']))
