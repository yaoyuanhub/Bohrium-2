"""Single-case orchestration. Only build replaces the active generation."""
from opc import *
from builder import build
from evidence import source_index
from audit import independent,object_summary
from render import export,inspect_render
from pathlib import Path
import argparse,time,traceback,shutil,uuid
def first(objs,names,default=None):
    for obj in objs:
        for n in names:
            if isinstance(obj,dict) and obj.get(n) not in (None,''):return obj[n]
    return default
def resolve(root,case,plan):
    c=case.get('constraints') or {}
    objs=[c,case,case.get('inputs'),case.get('materials'),plan.get('settings')]
    def find(keys,pattern):
        name=first(objs,keys)
        if isinstance(name,dict):name=first([name],['path','file','filename'])
        if isinstance(name,str):
            f=safe(root,name)
            if f.is_file():return f
            raise ValueError('missing '+name)
        paths=[p for p in root.rglob('*') if p.suffix.lower() in ['.pptx','.potx'] and not p.is_symlink() and not p.name.startswith('~$')]
        matches=[p for p in paths if re.search(pattern,p.stem,re.I)]
        if len(matches)==1:return matches[0]
        if len(paths)==1 and keys[0]=='target_template' and not re.search('start|original|起始|原稿',paths[0].name,re.I):return paths[0]
    t=find(['target_template','template_path','template','template_pptx'],'template|模板|母版|theme|master')
    s=find(['start_deck','starting_deck','source_deck','original_deck','start_pptx'],'start|original|draft|起始|原稿')
    settings=dict(min_font_pt=int(first(objs,['min_font_pt','min_font_size','min_pt'],14)),
                  required_slides=first(objs,['required_slides','must_keep'],[]),
                  preserve_all=first(objs,['preserve_all','preserve_all_slides'],False),
                  slide_count=first(objs,['slide_count','target_slides','num_slides','pages_required']),
                  duration_seconds=first(objs,['duration_seconds','total_seconds'],round(float(first(objs,['duration_minutes','minutes'],0))*60)),
                  audience=first(objs,['audience','target_audience']),footer=first(objs,['footer','footer_text']),
                  numbering=first(objs,['numbering','page_numbers'],False))
    if settings['min_font_pt']<6:raise ValueError('invalid font floor')
    if s and t==s and not plan.get('same_deck_as_template'):raise ValueError('confirm same_deck_as_template explicitly')
    return t,s,settings
def contract(case,base,extra):
    unknown=[]
    def fill(spec,path):
        key=path[-1] if path else ''
        full='.'.join(path)
        if isinstance(spec,dict) and spec:return {k:fill(v,path+[k]) for k,v in spec.items()}
        if full in base:return base[full]
        if full in extra and extra[full] is not None:return extra[full]
        if key in base and key not in ('status','errors'):return base[key]
        if not path:return {}
        unknown.append(full);return None
    spec=case.get('output_contract',{})
    if isinstance(spec,list):spec={k:None for k in spec if isinstance(k,str)}
    return fill(spec,[]) if isinstance(spec,dict) else {},unknown
def result(case,state,folder):
    report=state.get('check',{});render=state.get('render',{});log=state.get('log',{})
    pages=report.get('pages',[]);plan=state.get('plan',{})
    def file(n):return n if (folder/n).is_file() else None
    pdf=file('deck.pdf');pptx=file('deck.pptx')
    pngs=[p.relative_to(folder).as_posix() for p in sorted((folder/'previews').glob('*.png'))]
    facts=[p['science'] for p in pages];status=state['status']
    ev=file('evidence_map.jsonl')
    sources=state.get('sources',{})
    checks=dict(status=report.get('status','not_run'),report=file('checks.json'),errors=state['errors'])
    render_info=dict(pdf=pdf,pngs=pngs,status=render.get('status','not_run'),report=file('render_check.json'))
    presentation=dict(pptx=pptx,page_count=report.get('count'),notes=[p['notes'] for p in pages])
    changes=[{k:p[k] for k in ('number','id','source_slide','changes','action','fallbacks')} for p in log.get('pages',[])]
    defaults=dict(presentation=presentation,render=render_info,sources=dict(evidence_map=ev,files=sources),
                  checks=checks,case_id=case.get('case_id'),status=status,editable_source=pptx,export_artifact=pdf,slides=pages,
                  page_count=report.get('count'),slide_count=report.get('count'),notes=presentation['notes'],
                  evidence_map=ev,evidence=facts,pptx=pptx,pdf=pdf,pngs=pngs,pptx_path=pptx,pdf_path=pdf,
                  content_map=dict(slides=facts),template_spec=file('template.json'),uncertainty=state['review'],
                  changes=changes,changelog=changes,change_log=changes,limitations=state['review']+state['errors'],source_index=file('source_index.json'),errors=state['errors'],source_map=facts,verification=checks,
                  layout_log=file('build.json'),render_check=file('render_check.json'),
                  inheritance_chain=[dict(page=p['number'],master=p['master'],layout=p['layout'],slots=p['actual_slots'],fallback=p['fallbacks']) for p in pages],
                  slide_diff=[p['object_changes'] for p in pages])
    values={'checks.status':checks['status'],'checks.report':checks['report'],'render.status':render_info['status'],'render.report':render_info['report'],'sources.files':sources}
    mapped,unresolved=contract(case,{**defaults,**values},plan.get('contract_values',{}))
    data={**defaults,**mapped,'case_id':case.get('case_id'),'status':status,'run_id':state['id'],'stage':state['stage'],
          'unresolved_contract':unresolved,'elapsed_seconds':round(time.monotonic()-state['begin'],3),
          'audit_errors':state['errors'],'pending_review':state['review'],'omitted_source_pages':log.get('drop',[]),
          'source_files':sources,'settings':state.get('settings'),'artifacts':dict(deck=pptx,pdf=pdf,pngs=pngs,report=file('checks.json'),evidence=ev)}
    if unresolved and data['status']=='complete':data['status']='partial'
    return data
OWNED=['result.json','deck.pptx','deck.pdf','previews','build.json','plan.json','checks.json','template.json','evidence_map.jsonl','export.json','render_check.json','run.json','page_diff.md','source_index.json','visual_review.json']
def isolate(out,work):
    archive=work/'previous'/uuid.uuid4().hex
    for name in OWNED:
        p=out/name
        if p.exists():
            if p.is_symlink() or p.resolve().parent!=out or archive.resolve().is_relative_to(p.resolve()):raise ValueError('unsafe output location')
            archive.mkdir(parents=True,exist_ok=True)
            shutil.move(str(p),str(archive/name))
def execute(args):
    begin=time.monotonic()
    root=Path(args.input).resolve();work=Path(args.work).resolve();out=Path(args.output).resolve()
    if any(x.is_relative_to(y) for x,y in [(out,root),(work,root),(out,work),(work,out),(root,out),(root,work)]):
        raise ValueError('use separate input, work and output directories')
    for p in [work,out]:p.mkdir(parents=True,exist_ok=True)
    audit=args.command=='audit';prepare=args.command=='prepare'
    planfile=Path(args.plan).resolve() if args.plan else out/'plan.json' if audit else work/'plan.json'
    if prepare and (out/'deck.pptx').exists():raise ValueError('existing deck: resume with build or choose new output directory')
    if not audit:isolate(out,work)
    case={};history=[];runid=uuid.uuid4().hex
    if audit and (out/'run.json').exists():runid=load(out/'run.json')['id']
    run=work/'runs'/uuid.uuid4().hex;run.mkdir(parents=True)
    st=dict(id=runid,begin=begin,stage='init',errors=[],review=[],status='in_progress')
    def checkpoint(step):
        st['stage']=step;history.append([step,round(time.monotonic()-begin,3)])
        data=result(case,st,out)
        dump(out/'result.json',data);dump(run/(step+'.json'),data)
        dump(out/'run.json',dict(id=runid,history=history,command=args.command,script_model_requests=0))
        return data
    try:
        case=load(root/'case.json')
        checkpoint('case')
        if 'case_id' not in case:raise ValueError('case_id required')
        plan=load(planfile) if not prepare else (load(planfile) if args.plan else {})
        st['plan']=plan
        t,s,cfg=resolve(root,case,plan);st['settings']=cfg
        index=source_index(root,t if t!=s else None)
        st['sources']={k:{a:b for a,b in v.items() if a!='pages'} for k,v in index.items()}
        dump(run/'sources.json',index);dump(work/'sources.json',index);dump(out/'source_index.json',st['sources'])
        checkpoint('sources')
        if not t:raise ValueError('identify actual template in settings.target_template')
        info=inspect(pack(t));dump(out/'template.json',info)
        brief=dict(case=case,task=(root/'task.md').read_text('utf-8-sig') if (root/'task.md').is_file() else '',
                   template=str(t.relative_to(root)),starting=str(s.relative_to(root)) if s else None,
                   settings=cfg,files=[p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()],original=[])
        if s:
            src=pack(s);si=inspect(src)
            for i,n in enumerate(order(src),1):
                layout=target(src,n,'slideLayout')
                brief['original'].append(dict(slide=i,part=n,layout=layout,shapes=object_summary(xml(src[n]),si['layouts'][layout]),notes=notes(src,n)))
        dump(work/'brief.json',brief)
        checkpoint('prepared')
        if prepare:
            st['status']='partial'
            return checkpoint('ready_for_plan')
        if case.get('mode') in ('adapt','edit','revise') and not s:raise ValueError('starting deck required')
        if plan.get('case_id')!=case['case_id']:raise ValueError('plan/contract case_id mismatch')
        if not audit:
            dump(out/'plan.json',plan)
            log=build(t,s,plan,cfg,root,run,out/'deck.pptx')
            log['plan_sha256']=digest(out/'plan.json')
            log['task_sha256']=digest(root/'task.md') if (root/'task.md').exists() else None
            log['case_sha256']=digest(root/'case.json')
            log['source_hashes']={k:v.get('sha256') for k,v in index.items()}
            dump(out/'build.json',log)
        else:
            log=load(out/'build.json')
            if log['plan_sha256']!=digest(out/'plan.json') or load(out/'plan.json')!=plan:st['errors'].append('plan changed since build')
            if log.get('task_sha256')!=(digest(root/'task.md') if (root/'task.md').exists() else None):st['errors'].append('task changed')
            if log['case_sha256']!=digest(root/'case.json'):st['errors'].append('case changed')
            if log['source_hashes']!={k:v.get('sha256') for k,v in index.items()}:st['errors'].append('source identity changed')
        st['log']=log;checkpoint('assembled')
        check=independent(out/'deck.pptx',t,s,plan,cfg,index,log)
        st['check']=check;st['errors']+=check['errors'];st['review']+=check['review']
        dump(out/'checks.json',check)
        rows=[dict(slide_no=p['number'],**p['science']) for p in check['pages']]
        atomic(out/'evidence_map.jsonl',''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows).encode())
        lines=['# Page changes','']
        for p in check['pages']:
            lines.append(f"## {p['number']} · {p['id']}\n\nSource slide {p['source_slide']} → {p['layout']} · filled {p['actual_slots']}\n")
            lines.extend('- '+str(k) for k in log['pages'][p['number']-1]['changes']+p['object_changes']+p['fallbacks']+p['errors']+p['review'])
        atomic(out/'page_diff.md',('\n'.join(lines)+'\n').encode())
        checkpoint('checked')
        try:
            if audit:
                render=inspect_render(out,check,load(out/'export.json') if (out/'export.json').exists() else {})
            else:render=export(out/'deck.pptx',check,begin+min(args.seconds,850))
        except Exception as exc:render=dict(status='fail',errors=[str(exc)],review=[])
        st['render']=render;st['errors']+=render['errors'];st['review']+=render['review']
        dump(out/'render_check.json',render)
        st['status']='partial' if st['errors'] or st['review'] else 'complete'
        return checkpoint('audited' if audit else 'delivered')
    except Exception as e:
        st['errors'].append(type(e).__name__+': '+str(e))
        st['status']='partial' if (out/'deck.pptx').is_file() else 'blocked' if st['stage'] in ('init','case','sources') else 'failed'
        atomic(run/'exception.txt',traceback.format_exc().encode())
        return checkpoint('stopped_'+st['stage'])
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('command',choices=['prepare','build','audit'])
    a.add_argument('--input',default='/input');a.add_argument('--work',default='/app/work');a.add_argument('--output',default='/app/output')
    a.add_argument('--plan');a.add_argument('--seconds',type=int,default=240)
    args=a.parse_args();data=execute(args)
    print(json.dumps({k:data[k] for k in ('case_id','stage','status','elapsed_seconds','unresolved_contract','audit_errors','pending_review')},ensure_ascii=False))
    raise SystemExit(0 if data['status']=='complete' or data['stage']=='ready_for_plan' else 2)
