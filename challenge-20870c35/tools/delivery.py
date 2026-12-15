"""Derive timing cues and evidence navigation from an already validated talk."""
import re
from collections import defaultdict
from fractions import Fraction
from math import ceil
from content import admin, decimal, exact_sum, loc, txt, visual, title

HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')
WORDS = re.compile(r'\d+(?:[.,]\d+)*%?|[a-zA-ZÀ-ÖØ-öø-ÿ]+(?:[’\x27-][a-zA-ZÀ-ÖØ-öø-ÿ]+)*')

def speech(s):
    return s.get('speaker_notes',s.get('notes',''))

def count(text):
    return len(HAN.findall(text)),len(WORDS.findall(text))

def clock(value):
    whole,dot,partial=format(value,'f').partition('.')
    m,s=divmod(int(whole),60)
    return f'{m:02d}:{s:02d}'+(dot+partial.rstrip('0')).rstrip('.')

def timing(slides,warnings):
    elapsed=decimal(0)
    rows=[]
    for s in slides:
        sec=decimal(s['planned_seconds'])
        end=exact_sum([elapsed,sec])
        j=s['slide']
        row=dict(slide=j,clock=clock(elapsed)+'–'+clock(end),planned_seconds=sec)
        raw=txt(speech(s))
        if not any(count(raw)):
            row.update(signal='unknown',range_s=None)
            if not admin(s):warnings.add(f'slide {j}: no measurable script, check delivery')
        else:
            h,w=count(raw+'\n'+s['transition'])
            fast=Fraction(h*60,270)+Fraction(w*60,160)
            slow=Fraction(h*60,180)+Fraction(w*60,110)
            tight=fast>Fraction(sec)
            row.update(han=h,word_groups=w,range_s=[ceil(fast),ceil(slow)],signal='tight' if tight else 'unmeasured')
            if tight:warnings.add(f'slide {j}: rehearse script + transition, fast estimate {ceil(fast)} s vs {sec} s')
        rows.append(row)
        elapsed=end
    return dict(pages=rows,scope='Heuristic only. Script + transition once. 180–270 Han/min and 110–160 Latin words or numeric groups/min. Estimates rounded up, no pauses or visual explanation modeled.')

def routes(c):
    """Never infer a page by file alone, nor select among colliding locators."""
    locations=defaultdict(list)
    pages=defaultdict(list)
    for i,e in c.ledger.items():locations[loc(e)].append(i)
    for s in c.plan['slides']:
        for i in s['evidence_ids']:pages[i].append(s['slide'])
    def resolve(ref,where):
        ids=locations[loc(ref)]
        explicit=ref.get('evidence_id')
        i=explicit if explicit is not None else (ids[0] if len(ids)==1 else None)
        if i not in ids:
            c.warnings.add(f'{where}: check evidence_id at {loc(ref)}, no page inferred')
            return None
        return i
    def bindings(group):
        return {r['id']:[resolve(x,r['id']) for x in r['sources']] for r in c.qa.get(group,[])}
    b=bindings('backup_slides')
    q=bindings('questions')
    cues=defaultdict(list)
    for item in c.qa.get('questions',[]):
        k=item['id'];dest=item['backup_slide']
        shared=set(q[k]).intersection(b[dest])-{None}
        if not shared:
            c.warnings.add(f'{k} / {dest}: shared location only, verify the supporting claim')
        for j in sorted({pages[i][0] for i in shared if len(pages[i])==1}):
            cues[j].append(f'{k}→{dest}')
    return dict(pages=pages,questions=q,backup_slides=b,cues=cues)

def sources(refs):
    return ' | '.join(' '.join([r.get('evidence_id') or '',r['source_id'],r['locator']]).strip() for r in refs)

def speaker(c,s):
    refs=[c.ledger[i] for i in s['evidence_ids']]
    spoken=str(speech(s)).strip()
    notes=[spoken] if spoken else []
    v=visual(s) or {}
    if not admin(s):notes.append('Delivery claim: '+s['claim'])
    j=s['slide']
    stamp=c.rehearsal['pages'][j-1]['clock']
    cues=c.routes['cues'].get(j,[])
    jump=' · '.join(cues)
    if len(jump)>48 or len(cues)>3:jump='qa.md'
    time=f"Timing: {s['planned_seconds']} s (transition included) [{stamp}]"
    notes.extend(['Audience purpose: '+s['audience_reason'],time+(' | '+jump if jump else '')])
    pointer=v.get('pointer',v.get('use',v.get('locator')))
    if pointer:notes.append('Point at: '+str(pointer))
    caveat=txt(s.get('uncertainty')) or ' / '.join(r['uncertainty'] for r in refs) or 'No additional limitations stated.'
    notes+=['Caveat: '+caveat,'Transition: '+s['transition']]
    return '\n'.join(notes),caveat

def page_links(pages):
    if not pages:return 'Q&A only'
    def link(j):return f'[P{j}](speaker_notes.md#p{j})'
    spans=[]
    for j in pages:
        if spans and j==spans[-1][1]+1:spans[-1][1]=j
        else:spans.append([j,j])
    return ', '.join(link(a) if a==b else link(a)+'–'+link(b) for a,b in spans)

def ref_lines(c,item,group,index=None):
    lines=[]
    for ref,i in zip(item['sources'],c.routes[group][item['id']]):
        source=sources([ref])
        if i is None:
            lines.append(f'- {source} · ? check evidence ID')
            continue
        pages=c.routes['pages'].get(i,[])
        line=f"- {source} · {page_links(pages)}"
        if index is not None and c.ledger[i].get('key_numbers'):
            anchor=index.setdefault(i,f'values-{len(index)+1}')
            line+=f' · [原值与条件](#{anchor})'
        lines.append(line)
    return '\n'.join(lines)

def values(c,index):
    if not index:return ''
    blocks=['## 证据索引 · 台账原值与条件\n\n按证据列出，答问时核对组别与指标，勿将整组数值当成某一问的答案。\n\n']
    for i,anchor in index.items():
        evidence=c.ledger[i]
        blocks.append(f'<a id="{anchor}"></a>\n\n### {sources([evidence])}\n\n')
        for entry in evidence['key_numbers']:
            num=c.numbers[entry['number_id']]
            display,unit=num['display'],txt(num['unit'])
            label=display if not unit or unit in display else f'{display} ({unit})'
            blocks.append(f"- {label} · {num['conditions']} · {num['locator']}\n")
        blocks.append('\n')
    return ''.join(blocks)

def handouts(c):
    notes=[]
    for s in c.plan['slides']:
        j=s['slide']
        notes.append(f'<a id="p{j}"></a>\n\n## {j}  {title(s)}\n\n{speaker(c,s)[0]}\n\n')
    files={'speaker_notes.md':''.join(notes)}
    if not c.qa:return files
    backs=[];questions=[];anchors={};index={}
    for j,b in enumerate(c.qa['backup_slides'],1):
        anchors[b['id']]=f'b{j}'
        refs=ref_lines(c,b,'backup_slides',index)
        backs.append(f"""<a id="b{j}"></a>

## {b['id']}  {b['claim']}

{refs}

{b['speaker_notes']}

{b['uncertainty']}

""")
    for q in c.qa['questions']:
        refs=ref_lines(c,q,'questions')
        dest=q['backup_slide']
        label=re.sub(r'([\\\[\]])',r'\\\1',dest)
        questions.append(f"""## {q['id']}  {q['question']}

{q['challenge_type']} · {q['answerability']} · → [{label}](backup_slides.md#{anchors[dest]})

{' '.join(q['answer_points'])}

{refs}

{q['uncertainty']}

""")
    files.update({'qa.md':''.join(questions),'backup_slides.md':''.join(backs)+values(c,index)})
    return files
