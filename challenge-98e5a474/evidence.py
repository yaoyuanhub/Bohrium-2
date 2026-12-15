from core import *
from functools import lru_cache
import csv,unicodedata,decimal
from decimal import Decimal

number=re.compile(r'(?:[+＋−-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?:[Ee][+−-]?[0-9]+)?|[+−-]?\.[0-9]+(?:[Ee][+-]?[0-9]+)?)')
def norm(s):return ' '.join(unicodedata.normalize('NFC',s).split())
def match(text,query):
    text=norm(text);query=norm(query)
    if not query:return False
    intervals=[m.span() for m in number.finditer(text)]
    i=text.find(query)
    while i!=-1:
        if not any(a<i<b or a<i+len(query)<b for a,b in intervals):return True
        i=text.find(query,i+1)
    return False
document=lru_cache(32)(load)
@lru_cache(32)
def table(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
@lru_cache(64)
def prose(p,page):
    if p.suffix.lower()!='.pdf':return p.read_text('utf-8-sig')
    need(isinstance(page,int) and page>=1,'page')
    return subprocess.check_output(['pdftotext','-f',str(page),'-l',str(page),p,'-']).decode('utf8')
def pointer(p,key):
    x=document(p)
    if key=='' :return x
    need(key.startswith('/'),'pointer')
    for s in key[1:].split('/'):
        s=s.replace('~1','/').replace('~0','~')
        if isinstance(x,list):
            need(re.fullmatch('0|[1-9][0-9]*',s),'array index');s=int(s)
        x=x[s]
    return x
def locate(p,s,calc=False):
    if 'pointer' in s:
        if calc and 'unit_pointer' in s:need(pointer(p,s['unit_pointer'])==s['unit'],'JSON unit')
        x=pointer(p,s['pointer'])
        return x if isinstance(x,str) else json.dumps(x,ensure_ascii=False)
    if 'record' in s:
        n=s['record'];need(type(n)==int and n>=1,'record')
        row=table(p)[n-1]
        if calc:
            for k,v in s.get('where',{}).items():need(norm(row[k])==norm(str(v)),'where '+k)
            if 'unit_column' in s:need(row[s['unit_column']]==s['unit'],'CSV unit')
        return row[s['column']]
    need(not calc,'scalar locator')
    return prose(p,s.get('page'))
def shapes(items):
    for obj in items:
        if obj.has_text_frame:yield obj.text
        if obj.has_table:
            for row in obj.table.rows:
                for c in row.cells:yield c.text
        if obj.has_chart:
            for s in obj.chart.series:
                yield str(s.name);yield from map(str,s.values)
        if hasattr(obj,'shapes'):yield from shapes(obj.shapes)
def target_reader(p):
    if p.suffix.lower()=='.svg':
        ids=index(ET.parse(p).getroot())
        return lambda t:' '.join(ids[t['id']].itertext())
    from pptx import Presentation
    deck=Presentation(str(p))
    def extract(t):
        n=t['page'];need(type(n)==int and n>=1,'slide')
        objects=[s for s in deck.slides[n-1].shapes if 'shape_id' not in t or s.shape_id==t['shape_id']]
        if 'shape_id' in t:need(objects,'shape')
        return ' '.join(shapes(objects))
    return extract
def compute(root,c,text):
    op=c['operation'];digits=c['places'];fmt=c['label_template'];unit=c['value']['unit']
    need(unit.strip() and unit==c['reference']['unit'],'incompatible units')
    need(type(digits)==int and 0<=digits<=12,'places')
    need(fmt.count('{value}')==1 and fmt.replace('{value}','').strip(),'label_template')
    def scalar(s):
        d=Decimal(norm(locate(inside(root,s['file']),s,True)).replace('−','-'))
        need(d.is_finite(),'nonfinite');return d
    x=scalar(c['value']);y=scalar(c['reference'])
    if op=='difference':need(unit!='%','use percentage_points');v=x-y
    elif op=='percentage_points':
        need(unit=='%' and re.search('pp|百分点|percentage point',fmt,re.I),'percentage points unit')
        unit='pp';v=x-y
    else:
        need(y!=0,'zero reference')
        if op=='ratio':unit='ratio';v=x/y
        else:
            need('%' in fmt,'missing %');unit='%'
            v=100*{'relative_percent':x-y,'relative_decrease_percent':y-x}[op]/y
    rounded=v.quantize(Decimal(1).scaleb(-digits),rounding=decimal.ROUND_HALF_UP)
    display=fmt.replace('{value}',format(rounded if rounded else abs(rounded),'f'))
    return dict(operation=op,value=str(x),reference=str(y),unit=unit,unrounded=str(v),display=display,display_found=match(text.replace('−','-'),display.replace('−','-')))
def claims(root,plan,artifact,out):
    rows=load(plan);read=target_reader(artifact)
    need(isinstance(rows,list) and rows and len({r['id'] for r in rows})==len(rows),'empty or duplicate claims')
    review=[]
    for r in rows:
        s=r['source'];t=r['target'];p=inside(root,s['file']);errors=[]
        def check(label,fn):
            try:return fn()
            except (KeyError,IndexError,ValueError,TypeError,OSError,AttributeError,decimal.DecimalException) as e:errors.append(label+': '+str(e))
        if not check('source',lambda:match(locate(p,s),s['quote'])):errors.append('quote not located')
        text=check('target',lambda:read(t)) or ''
        if t.get('text') and not match(text,t['text']):errors.append('display text')
        if 'calculation' in r:
            result=check('calculation',lambda:compute(root,r['calculation'],text))
            if result:
                r['recomputed']=result
                if not result['display_found']:errors.append('computed display mismatch')
        r.update(issues=errors,locator_check='review' if errors else 'located')
        if errors:review.append(r['id'])
    dump(out,dict(artifact=artifact.name,artifact_sha256=digest(artifact.read_bytes()),claims=rows,review_ids=review))
    need(not review,review)

