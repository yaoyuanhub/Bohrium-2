"""Check supplied statements and links. Never invent content or select a narrative."""
from io_core import *
import re
from fractions import Fraction
from collections import defaultdict
CORE='problem gap method result limitation conclusion'.split()
ROLES=CORE+['context','interpretation','other']
LEVELS=['direct','supported','inferred','speculative']
COMMON='abstract|introduction|background|method|methods|materials and methods|results|experiments|discussion|conclusion|conclusions|summary|overview'.split('|')
EXTRA=['outline','literature review','related work','experiment','analysis']
GROUPS='action_titles audience_goal_fit evidence_coverage non_paper_section_order inclusion_exclusion qa_backup_answerability'.split()
RANGE=['fixed count and time','claim titles','audience and goal','evidence links','visual bindings','key numbers','bidirectional coverage','section label sequence','inclusion and exclusion','question and backup bindings']
VISUAL='evidence_id source_id locator use pointer path'.split()
SIGNAL=re.compile('not reported|not supplied|not available|not answerable|absent|cannot|unknown|未提供|无法|不确定',re.I)

def array(x):return x if isinstance(x,list) else []
def obj(x):return x if isinstance(x,dict) else {}
def txt(x):return x.strip() if isinstance(x,str) else ''
def loc(r):return (txt(r.get('source_id')),norm(r.get('locator')))
def admin(s):return s.get('kind')=='administrative'
def heading(s):
    return txt(s['action_title'] if 'action_title' in s else s.get('claim') if s.get('claim') is not None else s.get('title'))
def title(s):return norm(heading(s))
def visual(s):
    v=obj(s.get('visual'))
    return {k:v[k] for k in VISUAL if k in v} or None
def lines(s,ledger):
    vals=s.get('bullets',s.get('bullet_points',[]))
    if isinstance(vals,str):return [vals]
    if vals:return vals
    if admin(s):return [str(s.get('subtitle',s.get('audience_reason','')))]
    return [ledger[i]['proposition'] for i in s['evidence_ids']]
def hits(binding,ledger,prefer_known=False):
    b=obj(binding);i=b.get('evidence_id')
    if nonempty(i) and i in ledger and (prefer_known or loc(b)==loc(ledger[i])):return [i]
    return [k for k,e in ledger.items() if loc(e)==loc(b)]
def exact_sum(seq):
    # No Decimal context rounding even for small fractional remainders.
    if not seq:return Decimal(0)
    scale=min(x.as_tuple().exponent for x in seq)
    total=sum(int(''.join(map(str,x.as_tuple().digits)))*(-1 if x.is_signed() else 1)*10**(x.as_tuple().exponent-scale) for x in seq)
    return Decimal(str(total)+'e'+str(scale))

class Check:
    def __init__(self,plan,ledger,qa=None,final=False):
        self.final=final
        self.errors=set();self.warnings=set();self.groups={g:set() for g in GROUPS}
        self.ledger={};self.numbers={};self.chosen=[];self.used=set()
        self.qa=obj(qa)
        self.plan=obj(plan)
        self.index(obj(ledger))
        self.pages()
        if qa is not None or final:self.questions()
        self.decisions()
        self.rehearsal=None
        if not self.errors:
            from delivery import timing,routes
            self.rehearsal=timing(self.plan['slides'],self.warnings)
            self.routes=routes(self)

    def error(self,msg,group=None):
        self.errors.add(msg)
        if group is not None:self.groups[GROUPS[group]].add(msg)
    def required(self,item,names,where):
        for k in names.split():
            if not nonempty(item.get(k)):self.error(f'{where}.{k}: expected nonempty text')
    def ids(self,v,where,registry):
        out=[]
        if not isinstance(v,list):self.error(where+': expected list');return out
        for k in v:
            if not nonempty(k) or k not in registry:self.error(f'{where}: unknown ID {k}')
            elif k in out:self.error(f'{where}: repeated ID {k}')
            else:out.append(k)
        return out
    def index(self,ledger):
        ev=ledger.get('evidence')
        if not isinstance(ev,list):self.error('ledger.evidence: expected array')
        for n,item in enumerate(array(ev),1):
            e=obj(item);i=e.get('evidence_id');p=f'evidence[{n}] {i}'
            self.required(e,'evidence_id source_id locator excerpt proposition kind uncertainty',p)
            if not nonempty(i):continue
            if i in self.ledger:self.error(p+': duplicate evidence_id')
            self.ledger[i]=e
            nums=e.get('key_numbers',[])
            if not isinstance(nums,list):self.error(p+'.key_numbers: expected array')
            for raw in array(nums):
                num=obj(raw);k=num.get('number_id');q=p+f'.key_numbers[{k}]'
                self.required(num,'number_id display conditions',q)
                if not isinstance(num.get('unit'),str):self.error(q+'.unit: expected text')
                if decimal(num.get('value')) is None:self.error(q+'.value: finite number required')
                if not nonempty(k):continue
                if k in self.numbers:self.error(q+': duplicate number_id')
                self.numbers[k]={**num,'source_id':e.get('source_id'),'evidence_id':i,'locator':num.get('locator') or e.get('locator')}

    def binding(self,b,where,strict=True):
        self.required(b,'source_id locator',where)
        key=b.get('evidence_id')
        matched=hits(b,self.ledger)
        if not matched:self.error(f'{where}: no locator {loc(b)}')
        if strict and key is not None and (not nonempty(key) or key not in self.ledger or loc(self.ledger[key])!=loc(b)):
            self.error(f'{where}: mismatched evidence_id {key} at {loc(b)}')
        return matched

    def pages(self):
        c=obj(self.plan.get('constraints'));ss=self.plan.get('slides')
        n=c.get('slide_count');t=decimal(c.get('total_seconds'))
        if type(n)!=int or n<=0 or not isinstance(ss,list) or len(ss)!=n:self.error('constraints.slide_count: positive integer must equal length')
        for k in ['audience','goal']:
            if len(txt(c.get(k)))<(1 if self.final else 3):self.error('constraints.'+k+': missing or too short')
        chain=[];roles=defaultdict(list);durations=defaultdict(list)
        unlabelled=[];timings=[];labels=0;has_admin=False
        for j,raw in enumerate(array(ss),1):
            s=obj(raw);w=f'slide {j}';a=admin(s)
            if type(s.get('slide'))!=int or s['slide']!=j:self.error(w+': slide order')
            sec=decimal(s.get('planned_seconds'))
            if sec is None or sec<=0:self.error(w+'.planned_seconds: expected finite positive')
            else:timings.append(sec)
            if len(txt(s.get('transition')))<(1 if self.final else 8):self.error(w+'.transition: missing or short')
            if len(txt(s.get('audience_reason')))<(1 if self.final and a else 8):self.error(w+'.audience_reason: missing or short',None if a else 1)
            ids=self.ids(s.get('evidence_ids'),w+'.evidence_ids',self.ledger)
            self.used.update(ids)
            role=s.get('story_role')
            chain.append(dict(slide=s.get('slide'),story_role=role,claim=s.get('claim')))
            if a:
                has_admin=True
                if not nonempty(s.get('title')) or not title(s):self.error(w+': administrative title missing')
                if s.get('claim') is not None or ids or s.get('evidence_strength')!='not_applicable':self.error(w+': administrative content must be neutral')
            else:
                if not nonempty(s.get('claim')):self.error(w+'.claim: required')
                if not ids:self.error(w+': no valid evidence',2)
                if s.get('evidence_strength') not in LEVELS:self.error(w+': invalid evidence_strength')
                if role is None or role=='':unlabelled.append(j);self.warnings.add(w+': missing story_role')
                elif role not in ROLES:self.error(f'{w}: invalid story_role {role}')
                else:
                    roles[role].append(j)
                    if sec is not None:durations[role].append(sec)
                label=title(s).lower().strip(' :.-')
                short=len(heading(s) if self.final else title(s))<8
                generic=label in COMMON or (not self.final and label in EXTRA)
                if short or generic:self.error(w+': short or generic action title',0)
                labels+=int(generic or (short and not self.final))
            bullets=s.get('bullets',s.get('bullet_points',[]))
            if not isinstance(bullets,str) and (not isinstance(bullets,list) or not all(isinstance(b,str) for b in bullets)):
                self.error(w+'.bullets: expected text or list of text')
            required={k for k,num in self.numbers.items() if num['evidence_id'] in ids}
            selected=self.ids(s.get('number_ids',sorted(required)),w+'.number_ids',self.numbers)
            self.chosen.append(selected)
            if set(selected)!=required:self.error(f'{w}.number_ids: missing/foreign {sorted(required^set(selected))}')
            visible=[title(s),*lines(dict(s,evidence_ids=ids),self.ledger)] if all('proposition' in self.ledger[i] for i in ids) and isinstance(bullets,(list,str)) else []
            for k in selected:
                display=self.numbers[k].get('display')
                if nonempty(display) and not any(display in v for v in visible if isinstance(v,str)):
                    self.error(f'{w}: {k} display {display} not in title/body')
            v=s.get('visual')
            if v:
                if not isinstance(v,dict):self.error(w+'.visual: expected object');continue
                if any(v.get(key) is not None for key in VISUAL[:3]):
                    matches=self.binding(v,w+'.visual')
                    if not set(matches).intersection(ids):self.error(w+'.visual: not bound to this page')
                elif v.get('path') and not a:self.error(w+'.visual: image without binding')
        if t is None or t<=0 or exact_sum(timings)!=t:self.error(f'constraints.total_seconds: {t}, page sum {exact_sum(timings)}')
        if labels>=3:self.error('three or more section-style titles: check narrative order',3)
        if not has_admin and not self.final:self.warnings.add('no administrative page; check opening orientation')
        gaps=self.plan.get('story_gaps',[])
        if not isinstance(gaps,list):self.error('story_gaps: expected array')
        explained=set()
        for entry in array(gaps):
            gap=obj(entry);r=gap.get('role')
            if r not in CORE or not nonempty(gap.get('reason')):self.error(f'story_gaps: invalid {r} or reason')
            elif r in roles:self.error(f'story_gaps: role already present {r}')
            else:explained.add(r)
        missing=[x for x in CORE if x not in roles and x not in explained]
        if missing:self.warnings.add('unexplained missing roles: '+', '.join(missing))
        self.narrative=dict(chain=chain,role_slides=dict(roles),role_seconds={k:str(exact_sum(v)) for k,v in durations.items()},
                            unlabelled_substantive_slides=unlabelled,unexplained_missing_core_roles=missing,scope='Declared roles and timing only. No semantic ordering test.')

    def questions(self):
        backup={}
        for key in ['backup_slides','questions']:
            questions=key=='questions';items=self.qa.get(key);seen=set()
            if not isinstance(items,list) or not items:self.error(key+': nonempty array required')
            for j,raw in enumerate(array(items),1):
                r=obj(raw);ident=r.get('id');p=f'{key}[{j}] {ident}'
                self.required(r,'id uncertainty '+('question challenge_type backup_slide' if questions else 'claim speaker_notes'),p)
                if nonempty(ident):
                    if ident in seen:self.error(p+': duplicate ID')
                    seen.add(ident)
                refs=r.get('sources')
                if not isinstance(refs,list) or not refs:self.error(p+'.sources: required')
                locations=set()
                for b in array(refs):
                    self.used.update(self.binding(obj(b),p+'.sources',questions or self.final))
                    locations.add(loc(obj(b)))
                if not questions:
                    if nonempty(ident):backup[ident]=locations
                    continue
                answers=r.get('answer_points');ability=r.get('answerability');dest=r.get('backup_slide')
                if not isinstance(answers,list) or not answers or not all(nonempty(a) for a in answers):self.error(p+'.answer_points: nonempty text list required')
                if ability not in ['answerable','partially_answerable','not_answerable']:self.error(p+'.answerability: invalid')
                if ability=='not_answerable' and not SIGNAL.search(' '.join(map(str,array(answers)))+' '+txt(r.get('uncertainty'))):
                    self.error(p+': state what was not supplied',5)
                if not nonempty(dest) or dest not in backup:self.error(f'{p}: missing backup {dest}')
                elif not locations & backup[dest]:self.error(f'{p}: no shared locator with {dest}',5)

    def decisions(self):
        assigned={'included':set(),'excluded':set()};seen=set()
        for j,raw in enumerate(array(self.plan.get('decisions')),1):
            d=obj(raw);w=f'decision {j}';kind=d.get('decision')
            for k in ['candidate','rationale','disposition']:
                if len(txt(d.get(k)))<5:self.error(w+'.'+k+': missing or short',1 if k=='rationale' else None)
            ids=self.ids(d.get('evidence_ids',[]),w+'.evidence_ids',self.ledger)
            if kind not in list(assigned):self.error(w+': invalid decision',4);continue
            assigned[kind].update(ids);seen.add(kind)
        for k,expected in [('included',self.used),('excluded',set(self.ledger)-self.used)]:
            if k not in seen:self.error('missing decision: '+k,4)
            for i in sorted(expected^assigned[k]):self.error(f'{k} coverage mismatch: {i}',4)

    def report(self):
        return dict(status='fail' if self.errors else 'pass',errors=sorted(self.errors),warnings=sorted(self.warnings),narrative_audit=self.narrative,checks=RANGE,rehearsal=self.rehearsal)
