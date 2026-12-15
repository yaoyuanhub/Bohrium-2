"""Evidence-aware relations, declared membrane constraints and locator verification."""
import re
from pathlib import Path
import xml.etree.ElementTree as ET

NEUTRAL = {'association','correlation','associated','correlated','unspecified','none','plain'}
UNCERTAIN = {'hypothesis','hypothetical','inferred','proposed','predicted','tentative'}
UNRESOLVED = {'unknown','conflicting','conflict','disputed','unresolved','unsupported'}
MARKERS = {'activation':(None,'activation'), 'inhibition':(None,'inhibition'),
           'reversible':('rev-start','rev-end'), 'binding':('binding','binding'),
           'unspecified':(None,None)}


def question(edge):
    return edge['directness']=='hypothetical' or edge.get('support') in UNCERTAIN | UNRESOLVED


def relation(raw, directness, label, opts, palette, aliases):
    """Keep direction, directness and evidential support as separate claims."""
    sign = aliases.get(raw, raw)
    support = str(opts.get('support') or '').lower().strip()
    if opts.get('conflict'):
        support = 'conflict'
    unknown = sign not in palette['edges'] and raw not in NEUTRAL
    if unknown or support in UNRESOLVED or raw in NEUTRAL:
        sign = 'unspecified'
    if unknown or directness not in palette['directness']:
        support = 'unknown' if not support or support not in UNRESOLVED else support
        opts['review_reason'] = 'check original relation or directness'
    tentative = support in (UNCERTAIN | UNRESOLVED) or directness == 'hypothetical'
    dk = directness
    if tentative:
        if directness == 'indirect':
            label = (str(label or '').strip() + ' ?').strip()
        else:
            dk = 'hypothetical'
            if label or opts.get('_with_ptm'):
                label = (str(label or '').strip() + ' ?').strip()
    if raw in {'association','correlation','associated','correlated'} and sign == 'unspecified':
        # Neutral lines have no mechanistic arrow even if the stroke is solid.
        opts['noncausal'] = True
    opts.update(declared_relation=raw, declared_directness=directness,
                support=support or ('hypothesis' if tentative else 'unreported'))
    return sign, dk, label


def anchor(membranes, kind, cx, cy, orientation, opts):
    mid = opts.get('membrane_id')
    if mid is None or kind in ('peripheral', 'antibody_y'):
        return cx, cy, orientation
    records = [m for m in membranes if m['id'] == mid]
    if len(records) == 1:
        x1,y1,x2,y2 = (float(records[0][k]) for k in ('x1','y1','x2','y2'))
        opts['original_center'] = [cx, cy]
        if y1==y2 and x1!=x2 and min(x1,x2)<=cx<=max(x1,x2):
            opts['anchor_axis'] = 'h'
            return cx, y1, 'h'
        if x1==x2 and y1!=y2 and min(y1,y2)<=cy<=max(y1,y2):
            opts['anchor_axis'] = 'v'
            return x1, cy, 'v'
    opts['review_reason'] = 'check named membrane, axis and span'
    return cx, cy, orientation


def locate(ref, root, cache):
    if not isinstance(ref, str) or not ref.strip():
        return 'missing' if not ref else 'manual'
    parts = re.fullmatch(r'(.+?)#([pPLl])(\d+)(?:-[pPLl]?(\d+))?', ref.strip())
    name = parts[1] if parts else ref.strip()
    try:
        path = (root / name).resolve()
        if root != path and root not in path.parents:
            return 'outside_input' if parts else 'manual'
        if not path.is_file():
            return 'absent' if parts else 'manual'
        if not parts:
            return 'file'
        unit = parts[2].lower()
        key = (path,unit)
        if key not in cache:
            if unit=='p':
                if path.suffix.lower()!='.pdf':
                    return 'wrong_unit'
                import fitz
                with fitz.open(str(path)) as doc:
                    cache[key]=doc.page_count
            else:
                if path.suffix.lower() in {'.pdf','.xlsx','.png','.jpeg','.jpg','.docx'}:
                    return 'wrong_unit'
                with path.open('r',encoding='utf-8-sig') as stream:
                    cache[key]=sum(1 for _ in stream)
        return 'range' if 1<=int(parts[3])<=int(parts[4] or parts[3])<=cache[key] else 'out_of_range'
    except Exception:
        return 'manual'


def _shape(e):
    return (e.tag.split("}")[-1], sorted(e.attrib.items()), [_shape(c) for c in e])

def mismatch(edge, group, groups=None, duplicates=()):

    if group is None:
        return 'missing SVG group'
    uid=edge['svg_id']
    want=edge.get('main_path',uid+'-path')
    candidates=[p for p in group.findall('{*}path') if p.get('id')==want]
    if want!=uid+'-path' or len(candidates)!=1 or uid in duplicates or want in duplicates:
        return 'missing or duplicate main stroke '+want
    path=candidates[0]
    if edge.get('geometry') and path.get('d')!=edge['geometry']:return 'geometry or endpoints changed'
    if any(p.get(k) for p in (path,group) for k in ('transform','style')) or any(
        p.get('display')=='none' or p.get('visibility')=='hidden' or p.get('opacity')=='0' for p in (path,group)):
        return 'hidden or restyled path'
    for other in group.findall('{*}path'):
        if other is not path and (other.get('stroke')!='#FFFFFF' or other.get('marker-start') or other.get('marker-end') or other.get('d')!=path.get('d')):
            return 'ambiguous extra stroke'

    pol, dk = edge.get('polarity'), edge.get('directness')
    if path is None or not pol or group.get('data-polarity')!=pol:
        return 'relation or path mismatch'
    if group.get('data-directness', 'direct')!=dk:
        return 'incorrect directness'
    for side,kind in zip(('start','end'),MARKERS.get(pol,(None,pol))):
        value=path.get('marker-'+side)
        if kind is None:
            if value and value!='none':
                return 'unexpected '+side+' marker'
        elif not re.fullmatch(r'url\(#mk-'+re.escape(kind)+r'(?:-[a-fA-F0-9]{6})?\)', value or ''):
            return 'check '+side+' marker for '+pol
        elif groups is not None:
            from bio_canvas import _mk_xml
            mid=value[5:-1]
            marker=groups.get(mid)
            if marker is None or mid in duplicates or _shape(marker)!=_shape(ET.fromstring(_mk_xml(mid,'mk-'+kind,path.get('stroke')))):
                return 'changed marker definition '+mid
    if edge.get('ptm') and groups is not None:
        badge=groups.get(uid+'-modification')
        if badge is None or uid+'-modification' in duplicates or badge.get('data-owner')!=uid:return 'missing modification group'
        if ''.join(badge.itertext()).strip()!=str(edge['ptm']).strip():return 'changed modification or site'
        if any(t.get('display')=='none' or t.get('visibility')=='hidden' or t.get('opacity')=='0' for t in badge.iter()):return 'hidden modification'
    stroke = [float(v) for v in re.findall(r'(?:\d+\.?\d*|\.\d+)',path.get('stroke-dasharray',''))]
    if stroke != {'direct':[], 'indirect':[9,6], 'hypothetical':[2,5.5]}.get(dk):
        return 'check dash pattern'
    return ''


def audit(man, text, root, original):
    result=dict(blockers=[],warnings=[],uncertainty=[],objects=[],scope='locator ranges and SVG encoding only')
    if original or not isinstance(man,dict):
        result['scope']='original editing or no Canvas manifest, verify against primary source'
        return result
    root = Path(root).resolve()
    cache, missing, manual = {}, [], []
    try:
        svg = ET.fromstring(text)
        from collections import Counter
        duplicates={k for k,n in Counter(e.get('id') for e in svg.iter() if e.get('id')).items() if n>1}
        groups = {e.get('id'):e for e in svg.iter() if e.get('id')}
    except ET.ParseError:
        groups={};duplicates=set()
    for role, items in [('entity',man.get('entities') or man.get('nodes')),('edge',man.get('edges')),('observation',man.get('observations'))]:
        for item in (items if isinstance(items,list) else []):
            if not isinstance(item,dict):
                continue
            uid = str(item.get('id','?'))
            row = {k:item[k] for k in ('id','source_ref','evidence','condition','support','declared_relation',
                   'declared_directness','polarity','directness','membrane_id','original_center',
                   'anchor_axis','review_reason','conflict','noncausal','svg_id','src','dst','entity_id','req_id','ptm','species','aliases','target','measure','result','baseline','context') if k in item}
            refs = item.get('source_ref')
            row.update(role=role,locator_checks=[locate(x,root,cache) for x in (refs if isinstance(refs,list) and refs else [refs])])
            result['objects'].append(row)
            def flag(code, detail):
                result['blockers'].append(dict(code=code,detail=role+' '+uid+' '+detail,penalty=4))
            for state in row['locator_checks']:
                if state=='missing':
                    missing.append(uid)
                elif state=='manual':
                    manual.append(uid)
                elif state not in ('file','range'):
                    flag('SOURCE_LOCATOR',state+'; check file#Lrow or file.pdf#pN')
            if item.get('review_reason'):
                flag('REVIEW_EVIDENCE',item['review_reason'])
            status=str(item.get('support') or '').lower()
            if item.get('conflict') or status in {'conflict','conflicting','disputed'}:
                flag('CONFLICT', 'resolve from sources or disclose partial')
            if status in UNCERTAIN | UNRESOLVED or item.get('directness')=='hypothetical':
                result['uncertainty'].append(uid+' '+(status or 'hypothetical')+' '+str(item.get('condition') or ''))
            if role=='edge' and 'svg_id' in item:
                err=mismatch(item, groups.get(item['svg_id']), groups, duplicates)
                if err:
                    flag('GLYPH_MISMATCH',err)
    for code,ids in [('NO_SOURCE_REF',missing),('MANUAL_SOURCE_REF',manual)]:
        if ids:
            detail='verify source for '+', '.join(ids[:12])
            result['warnings'].append(dict(code=code,detail=detail))
            if code=='NO_SOURCE_REF':
                result['uncertainty'].append(detail)
    return result
