"""Source-led outlining, directed quantitative comparisons and read-back checks."""
from decimal import Decimal, ROUND_HALF_UP
import re
from pathlib import Path
import json

ROLES = {
 'question':r'question|problem|background|challenge|motivat|claim|objective|study|主题|背景|问题|目的',
 'method':r'protocol|procedure|sample|method|setting|approach|measure|assum|model|材料|方法|实验|条件|设定',
 'evidence':r'find|result|figure|table|result|observ|evaluation|evidence|measurement|delay|图|表|结果|数据',
 'boundary':r'discussion|limit|uncertain|future|bias|boundary|caveat|constraint|limitation|不足|限制|局限|结论|未能'
}

def outline(sources,n,seconds,style,language,audience):
    """Provide selectable, located evidence. Do not synthesize a claim from section words."""
    routes={'review':['question','study','synthesis','boundary'],
            'theory':['question','assumption','argument','boundary'],
            'experiment':['question','method','evidence','boundary']}
    roles=routes[style]
    if n==1: roles=['synthesis']
    elif n==2: roles=[roles[0],roles[2]]
    elif n==3: roles=[roles[0],roles[2],roles[-1]]
    else: roles=roles[:2]+[roles[2]]*(n-3)+roles[-1:]
    weights=[2 if r in ('evidence','argument','synthesis') else 1 for r in roles]
    allocation=[int(seconds*w/sum(weights)) for w in weights]
    for i in range(seconds-sum(allocation)): allocation[(i+1)%n]+=1
    options=[]
    for sid,s in sources.items():
        for rec in s.get('records',[]):
            key=next((k for k in ('page','pointer','line','row') if k in rec),None)
            if not key: continue
            text=rec['text']
            for j,sentence in enumerate(re.split(r'(?<=[.?!。！？])\s+|[\r\n]+',text)):
                sentence=sentence.strip()
                if len(sentence)<3:continue
                locator={key:rec[key],'source':sid}
                context=str(rec[key])+' '+sentence
                scores={r:len(re.findall(pattern,context,re.I)) for r,pattern in ROLES.items()}
                scores['evidence']+=int(bool(re.search(r'\d',sentence)))
                options.append((scores,dict(**locator,quote=sentence[:260])))
    pages=[]
    used=set()
    for i,(role,secs) in enumerate(zip(roles,allocation),1):
        bucket={'assumption':'method','study':'method','argument':'evidence','synthesis':'evidence'}.get(role,role)
        choices=sorted(range(len(options)),key=lambda k:(k in used,-options[k][0][bucket],k))
        if choices: used.add(choices[0])
        pages.append(dict(role='cover' if i==1 else role,objective=role,seconds=secs,
                          candidates=[options[j][1] for j in choices[:3]],title='',notes='',citations=[]))
    return dict(language=language,audience=audience,required_slides=n,slides=pages,
                review='Check original figures, assumptions and eligibility. Rewrite all titles and notes. Select true supporting quotations and remove candidates.')

def decimal_text(x,digits):
    d=Decimal(1).scaleb(-digits)
    text=format(x.quantize(d,rounding=ROUND_HALF_UP),'f')
    return text[1:] if text.startswith('-') and Decimal(text)==0 else text

def comparison(spec,bindings):
    """One comparison between two named rows of the same selected measurement."""
    from evidence import decimal, norm
    if spec.get('comparable') is not True or not str(spec.get('basis') or '').strip():
        raise ValueError('Confirm comparability and state the experimental basis')
    def get(label):
        matches=[b for b in bindings if b['kind']==spec.get('kind','chart') and b['object']==spec.get('object',1)
                 and norm(b['category'])==norm(label) and ('metric' not in spec or b['metric']==spec['metric'])]
        if len(matches)!=1: raise ValueError('Specify a unique series, object and group')
        return matches[0]
    a,b=get(spec['reference']),get(spec['target'])
    if a is b or any(a.get(k)!=b.get(k) for k in ('unit','metric','column','table_pointer')):
        raise ValueError('Require distinct, comparable groups with the same measurement and unit')
    raw_a,raw_b=map(str,(a['value'],b['value']))
    x,y=decimal(raw_a),decimal(raw_b)
    if x is None or y is None: raise ValueError('Non-finite operand')
    unit=str(a['unit'])
    aliases=spec.get('labels',{})
    names=[str(aliases.get(k,k)).strip() for k in (a['category'],b['category'])]
    if len(set(names))!=2 or not all(names):raise ValueError('Distinct group labels needed')
    ref,tgt=names
    if any(n.casefold() in {norm(v['category']).casefold() for v in bindings if v.get('object')==a['object']
            and norm(v['category'])!=norm(label)} for n,label in zip(names,(a['category'],b['category']))):
        raise ValueError('Do not alias a measurement to another group')
    if any(c in n for n in names for c in ('\n','\r')): raise ValueError('Keep labels on one line')
    zh=spec.get('lang','en').lower().startswith('zh')
    op=spec.get('operation','difference')
    digits=spec.get('digits',1 if op=='percent' else 2)
    if type(digits)!=int or not 0<=digits<=8:raise ValueError('Choose 0..8 decimal places')
    if op in ('percent','ratio') and (x<=0 or y<0 or unit.casefold() in {'db','dbm','°c','°f','ph'}):
        raise ValueError('Need a positive reference and ratio-scale quantities')
    higher=y>x
    sign=('高' if higher else '低') if zh else ('higher' if higher else 'lower')
    if op=='difference':
        places=max(0,min(-x.as_tuple().exponent,-y.as_tuple().exponent))
        num=decimal_text(abs(y-x),min(places,8))
        difference_unit = ('个百分点' if zh else 'percentage points') if unit in ('%', '％') else unit
        val=num+' '+difference_unit
        expr=f'{raw_b} − {raw_a} = {decimal_text(y-x,min(places,8))} {difference_unit}'
    elif op=='ratio':
        num=decimal_text(y/x,digits)
        val=num+'×'
        expr=f'{raw_b} ÷ {raw_a} ≈ {num}×'
    elif op=='percent':
        num=decimal_text(abs(y-x)*100/x,digits)
        val=num+'%'
        expr=f'({raw_b}−{raw_a})/{raw_a} ≈ '+decimal_text((y-x)*100/x,digits).replace('-', '−')+'%'
    else: raise ValueError('Use difference, percent or ratio')
    if x!=y and (Decimal(num)==(1 if op=='ratio' else 0)): raise ValueError('Rounding hides the contrast')
    if x==y:
        title=f'本次观测中，{tgt}与{ref}读数相同' if zh else f'{tgt} and {ref} had the same observed value'
    elif op=='ratio':
        title=f'本次观测中，{tgt} 的读数约为 {ref} 的 {num} 倍' if zh else f'{tgt} measured about {num} times the value for {ref}'
    else:
        approx=('约' if zh else 'about ') if op=='percent' else ''
        title=f'本次观测中，{tgt}比{ref}{sign}{approx} {val}' if zh else f'{a["metric"]} was {approx}{val} {sign} for {tgt} than for {ref}'
    lines=[f'{ref} {raw_a} {unit}',f'{tgt} {raw_b} {unit}',expr]
    return dict(title=title,lines=lines,basis=spec['basis'],operation=op,operands=[a['citation'],b['citation']],
                signed_difference=str(y-x),unit=unit)

def apply(plan):
    for page in plan['slides']:
        if 'compare' not in page: continue
        spec=page['compare']
        info=comparison(spec,page['bindings'])
        page.update(title=info['title'],claim=info['title'],derivation=info)
        if spec.get('show_math',True):
            page['body']=info['lines']+list(spec.get('context',[]))
        page['notes']=str(page.get('notes','')).replace('{calculation}',info['lines'][-1]).replace('{finding}',info['title'])
    return plan

def audit(plan,objects,citations,verified,issues):
    """Only authorize displayed strings that can be reconstructed from verified cells."""
    from evidence import issue,norm,decimal
    allowed=set()
    title=norm(plan.get('title',''))
    if 'compare' in plan:
        try:
            good={b['citation'] for b in verified}
            bs=[b for b in plan.get('bindings',[]) if b['citation'] in good]
            info=comparison(plan['compare'],bs)
            a,b=[citations[k] for k in info['operands']]
            if a[0]['sha256']!=b[0]['sha256'] or a[1].get('table')!=b[1].get('table'):
                raise ValueError('mixed measurement origins')
            if info!=plan.get('derivation') or title!=norm(info['title']):
                raise ValueError('title or calculation changed')
            actual={norm(line) for line in objects['narrative']}
            expected={title}
            if plan['compare'].get('show_math',True):expected.update(map(norm,info['lines']))
            if not expected.issubset(actual): raise ValueError('actual formula or title is missing')
            allowed=expected
        except (ValueError,TypeError,KeyError,ArithmeticError) as exc:
            issue(issues,'failed',f'Comparison: {exc}')
    else:
        # Flag recognized directed comparisons. Do not infer a link from an unknown translation.
        pairs=[(norm(b['category']),decimal(b['literal'])) for b in verified]
        for sentence in {title,*[norm(x) for x in objects['narrative']]}:
            if not re.search(r'较[高低]|高于|低于|比.+[高低]|\b(?:lower|higher|greater|smaller) than\b',sentence,re.I): continue
            selected=[(sentence.casefold().find(name.casefold()),v) for name,v in pairs if name.casefold() in sentence.casefold()]
            if len(selected)!=2 or len(verified)!=2 or re.search(r'未|不|\bnot\b|without',sentence,re.I):
                if pairs: issue(issues,'partial','Bind the comparison and its translated labels explicitly')
                continue
            (_,v1),(_,v2)=sorted(selected)
            up=bool(re.search(r'高|higher|greater',sentence,re.I))
            if v1==v2 or (v1>v2)!=up: issue(issues,'failed','Comparison direction contradicts observed values')
    return allowed
