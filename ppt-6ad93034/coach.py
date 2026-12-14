"""Translate short decisions into complete plans, evidence and scoped native operations."""
from decimal import Decimal
import re
from pptx import Presentation
import slides
import native_edit
import transfer
import structured
import reason
from workflow import write_json, sha


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def words(x):
    return isinstance(x,str) and bool(x.strip())


def linked(root, meta, name):
    require(isinstance(name,str) and name in meta['files'],'Use the exact input-relative file name.')
    return str((root/name).resolve())


def visual(token, meta, root):
    if token in ('',None):
        return None
    if isinstance(token,list):
        require(len(token)>1 and all(isinstance(r,list) and len(r)==len(token[0]) and
                all(isinstance(t,str) for t in r) for r in token),'Use rectangular table rows with a header.')
        return dict(type='table',rows=token)
    if isinstance(token,str) and token.lower().endswith(('.jpg','.jpeg','.png')):
        return dict(type='image',path=linked(root,meta,token))
    fields = token.split() if isinstance(token,str) else []
    require(len(fields)==2 and fields[0] in ('bar','line','table') and fields[1] in meta['charts'],
            'Use bar T1, table T1 or line T1 with an ID from brief.txt.')
    return dict(type=fields[0],data=meta['charts'][fields[1]]['spec'])


def citation(ids,meta):
    require(isinstance(ids,list) and len(ids)>0,'use needs at least one matching evidence ID from brief.txt.')
    out = []
    for k in ids:
        require(isinstance(k,str) and k in meta['refs'],f'Unknown evidence {k}. Choose an E number from brief.txt.')
        if k not in [q['id'] for q in out]:
            out.append(dict(id=k,**meta['refs'][k]))
    return out


def page_plan(q,i,mode,meta,root):
    require(isinstance(q,dict),'Fill a page object, keeping the original fields.')
    use = citation(q.get('use'),meta)
    locs = [c['source']+'#'+str(next(c[k] for k in ('page','row','line') if k in c)) for c in use if 'pointer' not in c]
    require(type(q.get('seconds')) is int and q['seconds']>0,'seconds must be a positive integer.')
    p = dict(seconds=q['seconds'], citations=use, evidence=locs, title=q.get('title',''),
             notes=q.get('say',''),role='cover' if i==1 and not q.get('visual') else 'content')
    if q.get('visual'):
        p['visuals']=[visual(q['visual'],meta,root)]
    for k in ['layout_index','refit','footer','transition']:
        if k in q:
            p[k]=q[k]
    if mode=='create':
        require(words(p['notes']),'say must explain this page to its audience.')
        require(isinstance(q.get('body',[]),list) and all(words(t) for t in q.get('body',[])),
                'body must be a list of short, nonempty statements.')
        p['body']=q.get('body',[])
        require(p['body'] or p.get('visuals'),'Supply concise body text or a visual.')
        if q.get('compare'):
            v=p.get('visuals',[{}])[0]
            require('data' in v,'compare needs a named data table, e.g. bar T1.')
            c = q['compare']
            require(isinstance(c,list) and len(c)==4 and c[3] in q['use'],
                    'compare takes [operation, reference, target, basis ID]. Include the basis in use.')
            method,ref,target,basis = c
            require(method in ('percent','difference','ratio'),'Use difference, percent or ratio.')
            require(all(words(t) for t in (ref,target)),'Select actual group labels from the table.')
            zh = bool(re.search(r'中文|chinese|^zh',str(meta['job'].get('language')),re.I))
            b = meta['refs'][basis]['quote']
            require(not re.search(r'不可比|不能比较|not comparable|incomparable',b,re.I),
                    'Basis says the conditions differ. Show observations separately.')
            if method!='difference':
                u=v['data']['unit'].strip().casefold()
                require(u not in {'db','dbm','°c','°f','ph','℃','℉','celsius','fahrenheit'},
                        'Scale does not justify division. Use difference or remove compare.')
            p['compare']=dict(operation=method,reference=ref,target=target,basis=b,comparable=True,
                kind='table' if v['type']=='table' else 'chart',labels=q.get('labels',{}),
                lang='zh' if zh else 'en',context=p['body'])
        else:
            require(words(p['title']),'Supply one supported title or a verified comparison.')
            require(not re.search(r'\{(?:finding|calculation)\}',p['notes']),'Remove arithmetic placeholders without compare.')
        p['change']=q.get('change') or 'Created from '+', '.join(q['use'])
    else:
        require(not q.get('compare'),'Do not replace a retained chart with a generated comparison.')
        require(not p.get('visuals') or 'data' in p['visuals'][0],
                'On existing pages visual only verifies retained quantitative data. Use changes for image replacement.')
        require(not q.get('body'),'Use explicit add blocks in adapt, or targeted changes in edit.')
        if mode=='edit':
            require(not q.get('title') and not q.get('say'),'Use changes for original text and notes.')
            require(words(q.get('claim')),'Summarize what the final page actually supports in claim.')
            p['claim']=q['claim']
        else:
            require(words(q.get('change')),'Explain what was retained, combined or omitted in change.')
            p['change']=q['change']
    if mode!='edit':
        summary=' '.join([str(p['title']),*p.get('body',[]),p['notes']])
        test=re.sub(r"\b(?:not|no|cannot|doesn.t|can.t|won.t)\s+(?:(?:a|the|necessarily)\s+)?(?:causes?|proves?|always|guarantees?)\b|(?:不|并非|不能|无法)(?:必然|证明了|导致|一定会)",'',summary,flags=re.I)
        if re.search(r'\b(?:causes?|proves?|always|guarantees?)\b|必然|证明了|导致|一定会',test,re.I):
            require(words(q.get('justification')),'Strong assertion. Qualify it or explain the design/proof in justification.')
            p['justification']=q['justification']
    return p


def changes(ans,meta,root,plan):
    m=meta['count']
    order=ans.get('order',[])
    require(all(type(v) is int for v in order) and sorted(order)==list(range(1,m+1)),
            'order must include each original page exactly once.')
    ops=[]
    seen=set()
    for action in ans.get('changes',[]):
        require(isinstance(action,list) and len(action)==3,'changes entries need [O id, replacement, reason].')
        k,value,reason_text=action
        require(k in meta['ops'] and k not in seen and words(reason_text),'Choose a unique edit ID and give its reason.')
        seen.add(k)
        o=dict(meta['ops'][k],reason=reason_text)
        if o['op']=='point':
            t=meta['charts'].get(value)
            require(t and t['spec']['column']==o['series'] and o['category'] in t['points'],
                    'Choose a T id with the exact original series and group. Check units.')
            o['value']=t['points'][o['category']]
            require(Decimal(o['value'])!=Decimal(str(o['expect'])),'This measurement did not change.')
            p=plan['slides'][order.index(o['page'])]
            require(any(v.get('data')==t['spec'] for v in p.get('visuals',[])),
                    'Set visual on the final chart page to bar or line plus the selected T id.')
        elif o['op']=='image':
            o['file']=linked(root,meta,value)
        else:
            require(isinstance(value,str),'Use replacement text for this target.')
            o['text']=value
        ops.append(o)
    if order!=list(range(1,m+1)):
        ops.append(dict(op='reorder',order=order,reason='Requested presentation sequence'))
    require(ops,'Choose the requested change in changes or order.')
    for i,p in enumerate(plan['slides']):
        p['source_page']=order[i]
        p['change']=' / '.join(o['reason'] for o in ops if o.get('page',order[i])==order[i]) or 'Retained'
    return ops


def compose(ans,meta,plan):
    recipe=[]
    for p,q in zip(plan['slides'],ans['pages']):
        take=[{'page':v} if type(v) is int else v for v in q['take']]
        for v in take:
            require(isinstance(v,dict) and type(v.get('page')) is int and 1<=v['page']<=len(meta['original']),
                    'take must reference real original pages.')
        require(take or q.get('add'),'Indicate source page(s) with take, or provide explicit new objects in add.')
        require(len(take)==1 or (words(p['title']) and words(p['notes'])),'New or combined pages need title and say.')
        rec=dict(take=take,change=p['change'],add=q.get('add',[]))
        for key in ('title','notes','layout_index','footer'):
            if key in p and p[key]!='':
                rec[key]=p[key]
        p['source_page']=[v['page'] for v in take]
        recipe.append(rec)
    return recipe


def compile_deck(meta,answers,root,work,version):
    n=meta['count']
    mode=meta['job']['mode']
    require(len(answers['pages'])==n, f'Keep exactly {n} final pages.')
    pages=[]
    if mode=='extend':
        order=answers['order']
        require(len(order)==n and all(type(k) is int for k in order) and
                [k for k in order if k]==list(range(1,len(meta['original'])+1)),
                'Use positive original numbers in order and zero for each inserted page.')
    for i,q in enumerate(answers['pages'],1):
        try:
            route=mode if mode!='extend' else ('create' if order[i-1]==0 else 'edit')
            p=page_plan(q,i,route,meta,root)
            if mode=='extend' and order[i-1]:
                p.update(source_page=order[i-1],change='Retained')
            if 'compare' in p:
                from copy import deepcopy
                tmp=structured.resolve(dict(slides=[deepcopy(p)]),work/'index.json')
                reason.apply(tmp)
            pages.append(p)
        except Exception as e:
            raise ValueError(f'Page {i}: {e}') from e
    require(sum(p['seconds'] for p in pages)==meta['seconds'],f'Page seconds must total {meta["seconds"]}.')
    require(isinstance(answers.get('exceptions'),list),'exceptions should be a list of actual limitations.')
    plan=dict(required_slides=n,duration_seconds=meta['seconds'],slides=pages)
    source=root/meta['source'] if meta['source'] else None
    tpl=root/meta['template'] if meta['template'] else None
    out=version/'presentation.pptx'
    if mode=='edit':
        ops=changes(answers,meta,root,plan)
        write_json(version/'patch.json',dict(source_sha256=sha(source),ops=ops))
        native_edit.edit(source,version/'patch.json',out)
    elif mode=='adapt':
        recipe=compose(answers,meta,plan)
        write_json(version/'recipe.json',dict(source_sha256=sha(source),required_slides=n,slides=recipe))
        transfer.build(source,version/'recipe.json',tpl,out)
    elif mode=='extend':
        from insert import insert
        from copy import deepcopy
        expanded=reason.apply(structured.resolve(deepcopy(plan),work/'index.json'))
        insert(source,expanded,order,out)
    if mode!='create':
        for j,(p,s) in enumerate(zip(pages,Presentation(out).slides)):
            if mode=='extend' and not order[j]:
                continue
            if s.shapes.title is not None:
                p['title']=s.shapes.title.text
            p['notes']=s.notes_slide.notes_text_frame.text if s.has_notes_slide else ''
    plan['changes']=[p['change'] for p in pages]
    write_json(version/'plan.json',plan)
    if mode=='create':
        slides.build(version/'plan.json',out,tpl,work/'index.json')
    else:
        write_json(version/'plan.resolved.json',reason.apply(structured.resolve(plan,work/'index.json')))
    require(len(Presentation(out).slides)==n,'Reopened page count differs from the work order.')
    return out

