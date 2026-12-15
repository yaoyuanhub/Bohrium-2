"""Read inputs by physical location. A number is checked against its own statement."""
from opc import *
import subprocess,shutil,unicodedata,csv
def norm(x):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(x)).replace('−','-').replace('\u00ad','')).strip()
def flat(x):return re.sub(r'\s+','',norm(x)).casefold()
def extract(p):
    ext=p.suffix.lower()
    if ext=='.pdf':
        if shutil.which('pdftotext'):
            r=subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(p),'-'],capture_output=True,timeout=55)
            if r.returncode==0:
                a=r.stdout.decode('utf8').split('\f')
                return a[:-1] if a and not a[-1].strip() else a
        import fitz
        with fitz.open(p) as d:return [x.get_text() for x in d]
    if ext in ('.pptx','.potx'):
        d=pack(p);out=[]
        for n in order(d):
            pieces=[]
            for s in shapes(xml(d[n])):
                pieces.append(text(s))
                for c in many(s,'.//c:chart'):
                    part=links(d,n)[c.get(tag('r:id'))]
                    pieces.append(' '.join(x.text or '' for x in many(xml(d[part]),'.//c:v')))
            out.append('\n'.join(pieces+[notes(d,n)]))
        return out
    if ext=='.docx':
        with zipfile.ZipFile(p) as z:
            return ['\n'.join(''.join(t.text or '' for t in a.findall('.//{*}t')) for a in xml(z.read('word/document.xml')).findall('.//{*}p'))]
    if ext in ('.csv','.tsv'):return p.read_text('utf-8-sig').splitlines()
    if ext in ('.md','.txt','.tex','.json','.jsonl','.rst'):return p.read_text('utf-8-sig').split('\f')
    return []
def source_index(folder,template=None):
    out={}
    for p in sorted(folder.rglob('*')):
        if not p.is_file() or p.is_symlink() or p.name in ['task.md','case.json'] or p==template:continue
        key=p.relative_to(folder).as_posix()
        try:
            pages=extract(p)
            out[key]=dict(sha256=digest(p),pages=pages,empty_pages=[i for i,t in enumerate(pages,1) if not t.strip()])
        except Exception as e:out[key]=dict(pages=[],error=str(e))
    return out

NUMBER=re.compile(r'(?<![A-Za-z0-9_.])([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*((?:%|‰|°C|min|μs|μm|ms|s|h|kHz|Hz|kg|mg|g|km|mm|cm|m|nm|MB|GB|mL|L|倍|秒|分钟|小时|个百分点|人|例|组|次|年|天)(?![A-Za-z]))?(?![0-9])')
def nums(t):
    return [(m[1].replace(',','').lstrip('+'),m[2] or '') for m in NUMBER.finditer(norm(t))]
def present(needle,context):
    word=norm(needle)
    if not word:return False
    if word.isascii() and word[0].isalnum():
        return bool(re.search(r'(?<![a-z0-9])'+re.escape(word)+r'(?![a-z0-9])',norm(context),re.I))
    return flat(word) in flat(context)
def supported(f,quote):
    metric=str(f.get('metric',''));group=str(f.get('group',''));unit=str(f.get('unit',''))
    value=str(f.get('value',''))
    if not metric or not group or not value or 'unit' not in f:return False
    if re.search(r'\brespectively\b|分别',quote,re.I) and len(nums(quote))>1:return False
    compare=f.get('compare','')
    for part in re.split(r'[;；。!?\n]|(?<!\d)\.\s+',norm(quote)):
        if not all(present(k,part) for k in [metric,group]+([compare] if compare else [])):continue
        for m in NUMBER.finditer(part):
            if m[1].replace(',','').lstrip('+')!=value.replace(',','').lstrip('+'):continue
            trail=part[m.end(1):].lstrip()
            if (unit and not re.match(re.escape(unit)+r'(?![A-Za-zμ/%])',trail)) or (not unit and m[2]):continue
            left=part[:m.start()]
            at=left.casefold().rfind(group.casefold())
            if at<0 or nums(left[at+len(group):]) or not present(metric,left):continue
            if compare and not present(compare,left):continue
            if re.search(r'\b(?:group|arm|cohort|condition|method|model|site)\s+\w+',left[at+len(group):],re.I):continue
            return True
    return False
def metric_match(metric,t):
    m=norm(metric)
    return present(m,t) or (len(m)>4 and m.isascii() and m.endswith('s') and present(m[:-1],t))
def ordered(f,quote,family):
    # Only accept an explicit ordered list with one value of the same unit per named group.
    peers=[a for a in family if a.get('metric')==f.get('metric') and a.get('unit')==f.get('unit')]
    if len(peers)<2 or any(not a.get('group') or not a.get('metric') or 'unit' not in a or a.get('compare') for a in peers):return False
    parts=re.split(r'(?<=[.!?。；])\s+|(?<=。)',norm(quote))
    for j,part in enumerate(parts):
        if not metric_match(f['metric'],part):continue
        ordered_here=re.search(r'\brespectively\b|分别',part,re.I)
        carry=j>0 and re.search(r'\bcorresponding\b|相应',part,re.I) and re.search(r'\brespectively\b|分别',parts[j-1],re.I)
        if not (ordered_here or carry):continue
        prior=parts[max(0,j-2 if carry else j-1):j+1]
        names=[a['group'] for a in peers]
        context=next((q for q in reversed(prior) if all(present(g,q) for g in names)),None)
        if not context:continue
        locs=[context.casefold().find(g.casefold()) for g in names]
        if -1 in locs or len(set(locs))!=len(peers) or any(context.casefold().count(g.casefold())!=1 for g in names):continue
        pairs=nums(part)
        if len(pairs)!=len(peers):continue
        if all([(str(a['value']).replace(',','').lstrip('+'),a['unit'])]==[pair] for (_,a),pair in zip(sorted(zip(locs,peers)),pairs)):return True
    return False
def visible(f,line):
    if supported(f,line):return True
    m=f['metric']
    return len(m)>4 and m.isascii() and m.endswith('s') and supported({**f,'metric':m[:-1]},line)
def table_evidence(rows,matched,index):
    errors=[];review=[];bindings=[]
    if not rows:return errors,['empty native table'],[]
    header=rows[0]
    for i,cells in enumerate(rows[1:],2):
        if not cells or not any(nums(v) for v in cells[1:]):continue
        line=norm(' '.join(cells))
        pattern=r'(?<![\d.\-])'+re.escape(line)+r'(?!\d|\.\d|\s*[%‰])'
        candidates=[m for m in matched if re.search(pattern,norm(m['quote']),re.I)]
        binding=None
        for m in candidates:
            raw=norm(index[m['source']]['pages'][m['location']-1])
            if all(present(head,raw) for head in header[1:] if head):
                binding=dict(row=i,group=cells[0],values=cells[1:],headers=header[1:],source=m['source'],location=m['location'])
                break
        if binding:bindings.append(binding)
        elif not candidates and any(present(cells[0],q['quote']) and all(present(col,q['quote']) for col in cells[1:] if col) for q in matched):
            review.append('check transcribed table row and units: '+line)
        else:review.append('no exact source row: '+line)
    return errors,review,bindings
def verify(page,index,content):
    errors=[];review=[];matched=[];facts=[]
    for row in page.get('evidence',[]):
        src=index.get(row.get('source'),{});loc=row.get('page',row.get('slide',row.get('row')))
        quote=norm(row.get('quote',''))
        if type(loc)!=int or not 1<=loc<=len(src.get('pages',[])):
            errors.append('invalid file or locator '+str(row.get('source'))+' '+str(loc));continue
        original=norm(src['pages'][loc-1])
        if not quote or quote not in original:
            errors.append('quote not found at locator: '+quote[:90]);continue
        if quote[0].isdigit() and not re.search(r'(?<![.\d\-])'+re.escape(quote),original):
            errors.append('quote begins inside a number');continue
        if quote[-1].isdigit() and not re.search(re.escape(quote)+r'(?!\d|\.\d|\s*[%‰])',original):
            errors.append('quote ends inside a number or drops a unit');continue
        matched.append(dict(row,source_sha256=src.get('sha256'),location=loc))
        for fact in row.get('facts',[]):
            if not supported(fact,quote) and not ordered(fact,quote,row['facts']):errors.append('metric/group/value/unit mismatch: '+str(fact))
            else:facts.append(fact)
    if not matched:errors.append('no verified evidence')
    allowed=set(pair for r in matched for pair in nums(r['quote']))
    checked=set()
    for line in content:
        for pair in nums(line):
            if pair not in allowed:errors.append('unsupported number '+''.join(pair));continue
            relevant=[r for r in matched if pair in nums(r['quote'])]
            candidates=[f for f in facts if pair in nums(str(f['value'])+str(f['unit']))]
            verbatim=any(norm(line) in norm(r['quote']) for r in relevant)
            label=re.match(r'^(?:fig(?:ure)?\.?|table|图|表)\s*(\d+)(?!\d)',norm(line),re.I)
            if label and pair==(label[1],'') and any(re.search(re.escape(label[0])+r'(?!\d)',norm(r['quote']),re.I) for r in relevant):continue
            if candidates:
                if any(visible(f,line) for f in candidates):checked.add(pair)
                elif not verbatim:
                    if any(present(f['metric'],line) for f in candidates) and re.search(r'\b(?:group|arm|cohort|condition|method|model|site)\s+\w+',line,re.I):
                        errors.append('wrong comparison context: '+line[:120])
                    else:review.append('inspect context: '+line[:120])
            elif not verbatim:review.append('check group and metric: '+line[:120])
    for f in facts:
        if not any(visible(f,line) for line in content):errors.append('declared fact not grounded in final slide: '+str(f))
    if page.get('figure'):
        fig=page['figure']
        if not fig.get('source_locator') and not fig.get('page'):errors.append('missing figure locator')
        if fig.get('page') and not any(r['source']==fig.get('source') and r['location']==fig['page'] for r in matched):
            errors.append('figure page differs from evidence')
    return dict(id=page.get('id'),figure=page.get('figure'),claim=page.get('claim',page.get('title')),evidence=matched,
                verified_facts=facts,errors=sorted(set(errors)),review=sorted(set(review)))
