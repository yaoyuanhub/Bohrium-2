"""Five independent operations. No authorship decisions or source edits."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import measure


class Findings:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, why):
        self.errors.append(dict(at=where, reason=why))

    def warn(self, where, why):
        self.warnings.append(dict(at=where, reason=why))

    def array(self, value, where):
        if not isinstance(value,list):
            self.error(where,'expected array')
            return []
        return value

    def obj(self, value, where):
        if not isinstance(value,dict):
            self.error(where,'expected object')
            return {}
        return value

    def identifier(self, val, where, defined):
        if not filled(val):
            self.error(where,'empty identifier')
        elif val in defined:
            self.error(where,'duplicate '+val)
        else:
            defined.add(val)


def filled(s):
    return isinstance(s,str) and bool(s.strip())


def cap(case,inner):
    x = case.get('max_slides')
    if type(x) != int:
        x = inner.get('max_slides')
    return x if type(x)==int else None


def result(raw, case, log):
    d = log.obj(raw,'$')
    for key in 'case_id status status_reason result evidence uncertainty sources change_record'.split():
        if key not in d:
            log.error(key,'required key missing')
    identifier = d.get('case_id')
    has_id = filled(identifier) or type(identifier) in (int, float)
    if not has_id or ('case_id' in case and (type(identifier) != type(case['case_id'])
                                             or identifier != case['case_id'])):
        log.error('case_id','missing or different from case')
    status = d.get('status')
    if status not in ('success','partial','stuck','failed'):
        log.error('status','unknown')
    if status!='success' and not filled(d.get('status_reason')):
        log.error('status_reason','explain incomplete delivery')
    for field in ['sources','change_record']:
        log.array(d.get(field),field)
    r = log.obj(d.get('result'),'result')
    u = log.obj(d.get('uncertainty'),'uncertainty')
    for field in ['not_reported','uncertain','inferred','conflicts']:
        log.array(u.get(field),'uncertainty.'+field)
    evidence = log.array(d.get('evidence'),'evidence')
    pages = log.array(r.get('slides'),'result.slides')
    if status=='success':
        for field,data in [('evidence',evidence),('result.slides',pages)]:
            if not data:
                log.error(field,'empty on success')
    contract = case.get('output_contract',{})
    if isinstance(contract,(dict,list)):
        for k in contract:
            if isinstance(k,str) and k not in d and k not in r:
                log.error('output_contract.'+k,'required field absent in both scopes')
    maximum = cap(case,r)
    if maximum is not None and len(pages)>maximum:
        log.error('result.slides','page limit '+str(maximum))
    if r.get('task_type')!='paper_to_ppt':
        log.warn('result.task_type','expected paper_to_ppt')
    if not filled(r.get('deck_file')):
        log.warn('result.deck_file','no path')
    ids, used, page_ids = set(), set(), set()
    records = []
    for i,item in enumerate(evidence):
        loc = f'evidence[{i}]'
        e = log.obj(item,loc)
        log.identifier(e.get('evidence_id'),loc+'.evidence_id',ids)
        records.append((loc,e))

    def references(values,loc,owner=None):
        validated = set()
        for ref in log.array(values,loc):
            if not filled(ref) or ref not in ids:
                log.error(loc,'undefined reference '+str(ref))
            elif ref==owner:
                log.error(loc,'self reference '+ref)
            else:
                validated.add(ref)
        return validated

    inferred = False
    for loc,e in records:
        if e.get('kind') not in ('reported','inferred'):
            log.error(loc+'.kind','unknown evidence kind')
        if not filled(e.get('claim')):
            log.error(loc+'.claim','empty claim')
        a = log.obj(e.get('anchor'),loc+'.anchor')
        if a.get('page') is None and not filled(a.get('section')):
            log.error(loc+'.anchor','missing physical page and section')
        deps = e.get('depends_on')
        if deps is not None:
            references(deps,loc+'.depends_on',e.get('evidence_id'))
        if e.get('kind')=='inferred':
            inferred = True
            if not deps:
                log.error(loc+'.depends_on','missing premises')
            if not filled(e.get('reasoning')):
                log.error(loc+'.reasoning','missing derivation')
    if inferred and not u.get('inferred'):
        log.warn('uncertainty.inferred','no inference summary')
    out = log.obj(r.get('narrative_outline'),'result.narrative_outline')
    for k in 'research_question background_gap methods key_evidence conclusions limitations'.split():
        if not out.get(k) or (isinstance(out[k],str) and not out[k].strip()):
            log.warn('result.narrative_outline.'+k,'empty or missing')
    if isinstance(out.get('key_evidence'),list):
        for i,obj in enumerate(out['key_evidence']):
            if isinstance(obj,dict):
                references(obj.get('evidence_refs',[]),f'key_evidence[{i}].evidence_refs')
    for i,item in enumerate(pages):
        loc = f'result.slides[{i}]'
        page = log.obj(item,loc)
        log.identifier(page.get('slide_id'),loc+'.slide_id',page_ids)
        role = page.get('role')
        if role is not None and role not in ('title','background','method','result','discussion','conclusion'):
            log.error(loc+'.role','unknown role')
        for k in ('title','claim','speaker_notes'):
            if not filled(page.get(k)):
                log.error(loc+'.'+k,'empty')
        pts = log.array(page.get('key_points'),loc+'.key_points')
        refs = page.get('evidence_refs')
        used.update(references(refs,loc+'.evidence_refs'))
        if role!='title':
            if not 2<=len(pts)<=4:
                log.warn(loc+'.key_points','expected 2 to 4')
            if not refs:
                log.warn(loc+'.evidence_refs','no direct reference')
    if ids-used:
        log.warn('evidence','not directly used by slides: '+', '.join(sorted(ids-used)))
    return dict(slides=len(pages),evidence=len(ids),max_slides=maximum)


def notes(md,doc,log):
    ids = {v['evidence_id'] for v in doc['evidence']}
    refs = set(re.findall(r'\[(E[0-9]+)\]',md))
    for item in sorted(refs-ids):
        log.error('notes','undefined '+item)
    if ids-refs:
        log.warn('notes','not cited: '+', '.join(sorted(ids-refs)))
    if ids and not refs:
        log.warn('notes','no citations at all')
    seq = re.findall(r'^###[ \t]+(S[0-9]+)(?![0-9])',md,re.M)
    expected = [p['slide_id'] for p in doc['result']['slides']]
    if expected and seq!=expected:
        log.warn('notes.headings','expected '+str(expected)+', found '+str(seq))
    for m in re.finditer(r'\{\s*(research_question|background_gap|methods|conclusions|limitations|claim|role|layout_ref)\s*\}',md):
        log.error('notes line '+str(1+md.count('\n',0,m.start())),'unfilled '+m.group(1))
    return dict(citations=sorted(refs),headings=seq)


def deck(path, doc, case, log):
    data = measure.slides(path)
    count = len(data['pages'])
    if not count:
        log.error('deck','no slides')
    r = doc['result'] if doc is not None else {}
    if doc is not None and count!=len(r['slides']):
        log.error('deck','slide count differs from JSON')
    maximum = cap(case,r)
    if maximum is not None and count>maximum:
        log.error('deck','exceeds limit '+str(maximum))
    for row in data['pages']:
        loc = 'slide '+str(row['page'])
        if not any(row[k] for k in ('characters','tables','pictures')):
            log.error(loc,'blank slide')
        if row['characters']>420:
            log.warn(loc,'over 420 characters')
        if row['min_pt'] is not None and row['min_pt']<10:
            log.warn(loc,'explicit font below 10 pt')
        if not row['has_notes']:
            log.warn(loc,'speaker notes missing')
    return data


def arguments():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    group = parser.add_subparsers(dest='command',required=True)
    for name,helptext in [('env','Inspect local packages and executables'),('layout','Map masters, layouts and placeholders'),
                          ('result','Check data structure and references'),('notes','Check Markdown markers and order'),
                          ('deck','Measure presentation and check page count')]:
        cmd = group.add_parser(name,help=helptext,allow_abbrev=False)
        if name in ('layout','result','deck'):
            cmd.add_argument('file',type=Path)
        if name in ('layout','env'):
            cmd.add_argument('-o','--output',type=Path)
        if name in ('deck','result'):
            cmd.add_argument('--case',type=Path)
        if name in ('notes','deck'):
            cmd.add_argument('--result',type=Path,required=name=='notes')
        if name=='notes':
            cmd.add_argument('--notes',type=Path,required=True)
    return parser.parse_args()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    a = arguments()
    log, facts, code = Findings(), {}, 0
    out = getattr(a,'output',None)
    try:
        for key,path in vars(a).items():
            if key!='output' and isinstance(path,Path):
                if not path.is_file():
                    raise FileNotFoundError(str(path))
                if out and (out.resolve()==path.resolve() or (out.exists() and out.samefile(path))):
                    raise ValueError('output cannot overwrite input')
        case = read(a.case) if getattr(a,'case',None) else {}
        if not isinstance(case,dict):
            raise ValueError('case must be an object')
        if a.command=='env':
            facts = measure.environment()
        elif a.command=='layout':
            facts = measure.layout(a.file)
        elif a.command=='result':
            facts = result(read(a.file),case,log)
        elif a.command=='notes':
            facts = notes(a.notes.read_text(encoding='utf-8-sig'),read(a.result),log)
        else:
            facts = deck(a.file,read(a.result) if a.result else None,case,log)
    except (FileNotFoundError,json.JSONDecodeError,UnicodeDecodeError) as exc:
        code = 2
        log.error(a.command,str(exc))
    except Exception as exc:
        log.error(str(getattr(a,'file',a.command)),type(exc).__name__+': '+str(exc))
    code = code or int(bool(log.errors))
    facts.update(errors=log.errors,warnings=log.warnings,error_count=len(log.errors),
                 warning_count=len(log.warnings),exit_code=code)
    string = json.dumps(facts,ensure_ascii=False,indent=2)+'\n'
    if out and not code:
        try:
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(string,encoding='utf8')
            return 0
        except OSError as exc:
            print(str(exc),file=sys.stderr)
            return 2
    sys.stdout.buffer.write(string.encode('utf8'))
    return code


if __name__=='__main__':
    sys.exit(main())
