"""Build short, reversible evidence and edit choices from the actual input."""
import re
import io
import zipfile
import hashlib
from pathlib import Path

from pptx import Presentation
import native_edit
from workflow import load, sha, write_json
from reason import outline, ROLES
from structured import selection
from evidence import inventory


def signature(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob('*')) if p.is_file()}


def cards(index):
    refs, charts, by_table = {}, {}, {}
    for sid, source in index['sources'].items():
        for r in source.get('records', []):
            key = next(k for k in ('pointer', 'row', 'page', 'line') if k in r)
            text = r['text'].strip()
            if 'table' in r:
                by_table.setdefault((sid, r['table']), []).append(r)
            if not text or r.get('state') == 'image_only':
                continue
            # Preserve contiguous quotations, including PDF line breaks.
            while text:
                stop = min(320, len(text))
                if stop < len(text):
                    stop = max([m.end() for m in re.finditer(r'[。！？\n]|[.!?]\s', text[:stop])] or [stop])
                q, text = text[:stop].strip(), text[stop:].strip()
                if not q:
                    continue
                refs['E'+str(len(refs)+1)] = {'source':sid, key:r[key], 'quote':q}
    for (sid, ptr), rows in by_table.items():
        h = rows[0]['header']
        if not h or len(rows) != rows[0]['table_size'] or any(r['header'] != h for r in rows):
            continue
        for field in h:
            u = re.search(r'[\[(（]([^()\[\]（）]+)[\])）]\s*$', field)
            if not u:
                continue
            for group in h:
                if group == field or re.search(r'[\[(（]', group):
                    continue
                spec = dict(source=sid, pointer=ptr, category=group, column=field, unit=u[1].strip())
                try:
                    data = [selection(r, dict(spec, category_column=group)) for r in rows]
                except (ValueError, KeyError, TypeError):
                    continue
                if len({k.strip() for k,v in data}) == len(data):
                    charts['T'+str(len(charts)+1)] = dict(spec=spec, points=dict(data))
    return refs, charts


def original(src):
    raw = src.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        doc = native_edit.Package(archive, raw).inventory()
    deck = Presentation(src)
    actions, pages = {}, []
    def offer(op, **kw):
        actions['O'+str(len(actions)+1)] = dict(op=op, page=i, **kw)
    for i, (s, rec) in enumerate(zip(deck.slides, doc['pages']), 1):
        title = s.shapes.title
        objects = []
        for obj in rec['objects']:
            sid = obj['shape_id']
            for j, value in enumerate(obj['paragraphs']):
                if value:
                    offer('text', shape_id=sid, paragraph=j, expect=value)
            for row, cells in enumerate(obj.get('cells',[])):
                for col, paras in enumerate(cells):
                    for j, value in enumerate(paras):
                        offer('cell',shape_id=sid,row=row,column=col,paragraph=j,expect=value)
        for j, value in enumerate(rec['notes'] or ['']):
            offer('notes', paragraph=j, expect=value)
        for sh in s.shapes:
            if sh == title:
                continue
            objects.append([sh.shape_id, sh.name, getattr(sh,'text','')[:100]])
            if sh.shape_type == 13:
                offer('image', shape_id=sh.shape_id, expect_sha256=hashlib.sha256(sh.image.blob).hexdigest())
            if sh.has_chart:
                try:
                    chart = sh.chart
                    cats = [c.label for c in chart.plots[0].categories]
                    for series in chart.series:
                        for c,v in zip(cats,series.values):
                            if v is not None:
                                offer('point', shape_id=sh.shape_id, series=series.name, category=c, expect=v)
                except (AttributeError, ValueError, KeyError, TypeError, IndexError):
                    pass
        pages.append(dict(page=i, title=title.text if title is not None else '', objects=objects,
                          notes=rec['notes'],charts=[x.get('values') for x in inventory(s)['chart']]))
    return pages, actions


def find_job(root, override):
    case = load(root/'case.json')
    f = root/'artifacts/slide-workorder.json'
    job = load(f) if f.exists() else {}
    def pick(*keys):
        found = []
        for d in (job,case):
            for sub in (d,d.get('constraints'),d.get('spec'),d.get('requirements')):
                if isinstance(sub,dict):
                    found.extend(sub[k] for k in keys if sub.get(k) is not None)
        if len(set(map(str,found)))>1:
            raise ValueError('Conflicting '+str(keys)+' in the work order and case. Check originals, use advanced.md.')
        return found[0] if found else None
    count = pick('total_slides','slide_count','required_slides','total_slide_count')
    seconds = pick('exact_duration_seconds','duration_seconds','total_time_seconds')
    minutes = pick('exact_duration_minutes','duration_minutes')
    if minutes is not None:
        value = float(minutes)*60
        if seconds is not None and float(seconds)!=value:
            raise ValueError('Duration units disagree. Verify the original assignment.')
        seconds = value
    cap = pick('max_duration_seconds')
    if cap is None and pick('max_duration_minutes') is not None:
        cap = float(pick('max_duration_minutes'))*60
    mode = pick('mode','requested_mode','task_mode')
    mode = str(mode or '').strip().lower()
    if mode not in ('create','adapt','edit') and override:
        mode = override
    elif override and mode != override:
        raise ValueError('Mode disagrees with the assignment')
    if mode not in ('create','adapt','edit'):
        raise ValueError('Confirm a supported mode with --mode create, adapt or edit after reading task.md.')
    return dict(count=count,seconds=seconds,cap=cap,mode=mode,language=pick('language'),audience=pick('audience'))


QUESTIONS = {
    'question':'Identify the audience decision or research question. What conditions make it meaningful?',
    'method':'What stayed fixed, what changed, and what was measured? Include units and design.',
    'study':'Which populations, methods and endpoints differ? Cite the studies individually.',
    'assumption':'State the domain and hypothesis. Where will the proof use it?',
    'evidence':'Teach how to read the visual. Compare on an appropriate scale. What else might explain it?',
    'synthesis':'Give the strongest supported link across sources. Name a mismatch that rules out pooling.',
    'argument':'Justify the step with its assumption. Which step breaks at the boundary?',
    'boundary':'Name a limitation that changes how the answer can be used. Give the next check.'
}


def prepare(root, work, options):
    j = find_job(root, options.mode)
    files = signature(root)
    ppt = [p for p in files if p.lower().endswith('.pptx')]
    def choose(role, given, default, required):
        if not required:
            return None
        f = given or ('artifacts/'+default+'.pptx')
        if f not in ppt:
            if len(ppt)==1 and j['mode']=='create' and not given:
                return ppt[0]
            raise ValueError(f'Choose --{role} with the exact input-relative path from {ppt}.')
        return f
    tpl = choose('template',options.template,'target-template',j['mode']!='edit')
    src = choose('source',options.source,'starting-deck',j['mode']!='create')
    old, ops = original(root/src) if src else ([],{})
    supplied = (('pages',options.pages,j['count']),('seconds',options.seconds,j['seconds']))
    for key,v,official in supplied:
        if v and official is not None and v!=float(official):
            raise ValueError(f'--{key} disagrees with the assignment.')
    n = float(j['count'] or options.pages or (len(old) if j['mode']=='edit' else 0))
    sec = float(j['seconds'] or options.seconds or j['cap'] or 0)
    if not n.is_integer() or not 1<=n<=200 or not sec.is_integer() or sec<n or (j['cap'] and sec>float(j['cap'])):
        raise ValueError('Read the assignment. Give --pages and --seconds as positive integers within limits.')
    n, sec = int(n), int(sec)
    if j['mode']=='edit' and n<len(old):
        raise ValueError('Use explicit adaptation for removal. Confirm permissions to discard original objects.')
    if j['mode']=='edit' and n>len(old):
        j['mode']='extend'
    index = load(work/'index.json')
    refs,charts = cards(index)
    draft = outline(index['sources'], n, sec, options.kind, j['language'], j['audience'])
    modes = j['mode']
    allocation=[p['seconds'] for p in draft['slides']]
    if min(allocation)<1:
        for i,p in enumerate(draft['slides']):
            p['seconds']=sec//n+int(i<sec%n)
    a = dict(pages=[],exceptions=[])
    if modes=='edit':
        a.update(changes=[],order=list(range(1,n+1)))
    if modes=='extend':
        a.update(order=list(range(1,len(old)+1))+[0]*(n-len(old)))
    lines = [f'{modes} | {n} pages | {sec}s | {options.kind} | {j["language"]} | {j["audience"]}',
             'Read actual task, work order, papers and graphics. Match each sentence to evidence.',
             'Only choose a comparison if endpoints, conditions and denominators match.']
    for i,p in enumerate(draft['slides'],1):
        if modes=='create':
            topic = p['objective']
            bucket = {'study':'method','assumption':'method','argument':'evidence','synthesis':'evidence'}.get(topic,topic)
            def relevance(k):
                s = refs[k]
                text = s['quote']
                where = s.get('pointer','')
                score = 3*len(re.findall(ROLES[bucket],where+' '+text,re.I))
                score += int(len(text)>26) + int('page' in s)
                if bucket=='evidence' and re.search(r'\d',text):
                    score += 2
                if '/columns/' in where or where in ('/file','/description') or (len(text)<8 and ' | ' not in text):
                    score -= 6
                return -score
            best = sorted(refs,key=relevance)[:3]
            lines.append(f'Page {i}. {QUESTIONS[topic]} Inspect {", ".join(best)} or other relevant evidence.')
            page = dict(title='',body=[],say='',use=[],visual='')
        elif modes in ('edit','extend'):
            if i>len(old):
                page=dict(title='',body=[],say='',use=[],visual='')
            else:
                page = dict(use=[],claim='',visual='')
        else:
            page = dict(take=[i] if len(old)==n else [],title='',say='',use=[],visual='',change='')
        a['pages'].append(dict(seconds=p['seconds'],**page))
    if modes=='edit':
        lines.append('Changes address original pages. Fill pages in FINAL order. Use a real reason for each operation.')
    if modes=='extend':
        lines.append('Move zeros in order and their matching new page forms together. Positive page numbers stay in original order.')
    if modes=='adapt':
        lines.append('take uses original pages. Keep or explicitly replace each title and speaker note. Account for omissions.')
    lines += ['Presentation inputs']+[p for p in ppt]
    lines += ['Sources']+[f'{k} {Path(v["path"]).name} {v.get("error","")}' for k,v in index['sources'].items()]
    lines += ['Tables (id, columns, original values)'] + [f'{k} {v}' for k,v in charts.items()]
    lines += ['Original pages']+[str(p) for p in old]+['Edit choices']+[f'{k} {v}' for k,v in ops.items()]
    lines.append('Evidence IDs with original locators. Open the full source for qualifications.')
    for k,r in refs.items():
        pos = next(str(r[x]) for x in ('pointer','page','row','line') if x in r)
        lines.append(f'{k} {r["source"]}#{pos} '+r['quote'].replace('\n',' '))
    (work/'brief.txt').write_text('\n'.join(lines),'utf-8')
    write_json(work/'answers.json',a)
    return dict(job=j,refs=refs,charts=charts,ops=ops,template=tpl,source=src,original=old,
                files=files,seconds=sec,count=n,index=sha(work/'index.json'))

