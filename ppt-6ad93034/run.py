"""Repeat the same command to prepare, build and verify an academic presentation."""
import argparse
import contextlib
import io
import json
import shutil
import sys
import time
from pathlib import Path

import workflow
from workflow import load, sha, write_json
from coach import compile_deck, require
from brief import prepare, signature
from start import start


def say(stage,**info):
    print(json.dumps(dict(stage=stage,**info),ensure_ascii=False))


def args_for_check(opt, version, review):
    return argparse.Namespace(case=opt.root/'case.json',out=opt.out,work=opt.work,
        plan=version/'plan.resolved.json',index=opt.work/'index.json',deck=opt.out/'presentation.pptx',
        draft=version/'draft.json',review=review,seconds_left=int(max(0,opt.seconds_left-(time.monotonic()-opt.started))),
        reuse_render=review is not None)


def reading_hint(issues,charts):
    # A value match suggests a place to inspect. It never certifies a paraphrase or unit.
    import re
    values=set()
    for item in issues:
        values.update(re.findall(r"Unverified displayed number '([^']+)'",item.get("detail","")))
    if not values:
        return {}
    choices=[f"{k}  {v['spec']['column']}" for k,v in charts.items()
             if values.issubset(set(v['points'].values()))]
    return dict(readings=sorted(values),possible_columns=choices[:5],
                advice="Check units, categories and condition. If relevant, display the readings with visual='table T…' and use qualitative body text, or cite the full original sentence. Keep uncertainty. A numeric match alone is insufficient.")


def show_checks(out,work):
    audit=load(out/'delivery-audit.json')
    problems=[]
    charts=load(work/'guide.json')['charts']
    if (out/'page-evidence.json').exists():
        for i,p in enumerate(load(out/'page-evidence.json').get('pages',[]),1):
            if p.get('issues'):
                problems.append(dict(page=i,check=p['issues'][:2],**reading_hint(p['issues'],charts)))
    say(audit.get('status','partial'),blockers=audit.get('blockers',[])[:8],
        inspect=problems[:6],report=str(out/'delivery-audit.json'))
    return audit


def expire(opt):
    import delivery
    with contextlib.redirect_stdout(io.StringIO()):
        status=delivery.run(argparse.Namespace(mode='init',case=opt.root/'case.json',out=opt.out,refresh=True))
    require(status==0,'Review case.json output_contract and the partial result.')


def publish(opt, version, deck):
    # Keep each independent version including the last reviewed output and change records.
    out=opt.out
    if (out/'presentation.pptx').is_file():
        require((opt.work/'published.json').exists() or (opt.work/'pending.json').exists(),
                'Use an empty dedicated output directory.')
        saved=version/'previous'
        shutil.copytree(out,saved)
    expire(opt)
    write_json(opt.work/'pending.json',dict(version=version.name,deck=sha(deck)))
    for suffix in ('','.report.json','.diff.json'):
        src=Path(str(deck)+suffix)
        dst=out/src.name
        if src.is_file():
            tmp=dst.with_name(dst.name+'.incoming')
            shutil.copyfile(src,tmp)
            tmp.replace(dst)
        elif dst.is_file():
            dst.unlink()


def finalize(opt, state):
    out,work=opt.out,opt.work
    version=work/state['version']
    r=work/'review.json'
    deck=out/'presentation.pptx'
    try:
        require(sha(deck)==state['deck'] and sha(version/'plan.resolved.json')==state['plan']
                and sha(version/'draft.json')==state['draft'],'Deck or plan changed.')
        for path,digest in state['render'].items():
            require(sha(out/'previews'/path)==digest,'Preview changed: '+path)
        require(sha(out/'previews/render-report.json')==state['report'],'Render record changed.')
    except (OSError,ValueError):
        expire(opt)
        raise ValueError('Stale review. Rebuild with --rebuild and review the new previews.')
    doc=load(r)
    require(doc.get('version')==state['version'],'Use the latest review file.')
    pending=[i for i,t in enumerate(doc['pages'],1) if not str(t.get('observation') or '').strip()]
    require(not pending,'Open the actual previews, then describe what you saw in review.json on pages '+str(pending))
    require(len(doc['pages'])==len(state['pngs']),'Keep exactly one review entry per page.')
    entries=[]
    for i,(t,name) in enumerate(zip(doc['pages'],state['pngs']),1):
        require(t['page']==i and t['image']==name and isinstance(t['issues'],list),'Keep the original page and image order.')
        entries.append(dict(page=i,checked=True,observation=t['observation'],issues=t['issues'],
                            png_sha256=state['render'][name]))
    write_json(version/'review.json',dict(deck_sha256=state['deck'],pages=entries))
    with contextlib.redirect_stdout(io.StringIO()):
        code=workflow.check(args_for_check(opt,version,version/'review.json'))
    show_checks(out,work)
    return code


def run(opt):
    root,out,work=opt.root,opt.out,opt.work
    require(root.is_dir() and (root/'case.json').is_file(),'Choose the original input with case.json.')
    require(all(a!=b and a not in b.parents for a,b in [(root,work),(root,out),(out,work),(work,out),(work,root),(out,root)]),
            'Keep input, output and work in separate directories.')
    meta,ans,state,review=[work/name for name in ('guide.json','answers.json','published.json','review.json')]
    if not meta.exists():
        require(not (out/'presentation.pptx').exists() and not ans.exists(),'Choose fresh working and output directories.')
        with contextlib.redirect_stdout(io.StringIO()):
            start(root,work,out,opt.kind)
        data=prepare(root,work,opt)
        data.update(root=str(root),output=str(out),kind=opt.kind)
        write_json(meta,data)
        say('write',mode=data['job']['mode'],read=str(work/'brief.txt'),fill=str(ans),
            next='Read the originals. Fill the short page decisions. Run this same command again.')
        return 0
    data=load(meta)
    require(data['root']==str(root) and data['output']==str(out),'Resume with the original directories.')
    if signature(root)!=data['files'] or sha(work/'index.json')!=data['index']:
        if sha(root/'case.json')==data['files']['case.json']:
            expire(opt)
        raise ValueError('Sources changed. Keep old decisions separate and restart in fresh work and output directories.')
    remaining=min(opt.seconds_left,900-(time.time()-load(work/'case-clock.json')['started_epoch']))
    if remaining<=0:
        raise ValueError('Time exhausted. Keep current deliverables and report limits.')
    prior=load(state) if state.is_file() else {}
    if prior and not opt.rebuild and prior['answers']==sha(ans) and not (work/'pending.json').exists():
        expire(opt)
        return finalize(opt,prior)
    if prior:
        expire(opt)
    answers=load(ans)
    version=work/('revision-'+str(time.time_ns()))
    version.mkdir()
    shutil.copyfile(ans,version/'answers.json')
    draft=answers.get('extra_fields',{})
    require(isinstance(draft,dict),'extra_fields must be an object.')
    contract=load(root/'case.json')['output_contract']
    if isinstance(contract,list) and all(isinstance(k,str) for k in contract):
        require(not (set(draft)-set(contract)),'extra_fields must use only declared contract keys.')
    if not isinstance(contract,dict) or 'exceptions' in contract.get('properties',contract):
        if not isinstance(contract,list) or 'exceptions' in contract:
            draft=dict(draft,exceptions=answers['exceptions'])
    write_json(version/'draft.json',draft)
    with contextlib.redirect_stdout(io.StringIO()):
        deck=compile_deck(data,answers,root,work,version)
    require(signature(root)==data['files'] and sha(ans)==sha(version/'answers.json'),'Inputs changed while building.')
    if review.exists():
        shutil.copyfile(review,version/'previous-review.json')
    publish(opt,version,deck)
    if state.exists():
        state.replace(version/'previous-publication.json')
    with contextlib.redirect_stdout(io.StringIO()):
        workflow.check(args_for_check(opt,version,None))
    show_checks(out,work)
    file=out/'previews/render-report.json'
    render=load(file) if file.exists() else {}
    files=render.get('artifact_sha256',{})
    names=[Path(i).name for i in render.get('pngs',[])]
    if len(names)!=data['count'] or not render.get('pdf') or render.get('presentation_sha256')!=sha(deck):
        say('partial',reason=render.get('error','No verified PDF and PNGs. See workflow-run.json.'),
            next='Keep editable file. Check renderer and time. Retry only if feasible.')
        return 1
    key=dict(version=version.name,answers=sha(ans),deck=sha(deck),plan=sha(version/'plan.resolved.json'),
             draft=sha(version/'draft.json'),render=files,pngs=names,report=sha(file))
    write_json(review,dict(version=version.name,pages=[dict(page=i,image=name,observation='',issues=[])
                      for i,name in enumerate(names,1)]))
    write_json(state,key)
    (work/'pending.json').unlink(missing_ok=True)
    risks=[]
    try:
        from composition import fit_feedback
        printed=io.StringIO()
        with contextlib.redirect_stdout(printed):
            fit_feedback(Path(render['pdf']),version/'plan.resolved.json',version/'refit.json')
        risks=json.loads(printed.getvalue().strip())['pages']
    except Exception as e:
        risks=['Check visually. PDF geometry unavailable: '+str(e)]
    say('inspect',previews=str(file.parent),risks=risks,review=str(review),
        next='Inspect every image and original. Fix answers.json and rerun, or record actual observations and rerun.')
    return 0


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key,default in [('root','/input'),('work','/app/work'),('out','/app/output')]:
        p.add_argument(key,type=Path,nargs='?',default=Path(default))
    p.add_argument('--kind',choices=['experiment','theory','review'],default='experiment')
    p.add_argument('--mode',choices=['create','adapt','edit'])
    p.add_argument('--template')
    p.add_argument('--source')
    p.add_argument('--seconds',type=int)
    p.add_argument('--pages',type=int)
    p.add_argument('--seconds-left',type=int,default=900)
    p.add_argument('--rebuild',action='store_true')
    opt=p.parse_args()
    opt.started=time.monotonic()
    opt.root,opt.work,opt.out=[path.resolve() for path in (opt.root,opt.work,opt.out)]
    try:
        return run(opt)
    except Exception as exc:
        help_text='Correct the indicated field or use advanced.md for unsupported tasks. Never guess a source.'
        if 'positive reference' in str(exc):
            help_text='Reference must be positive on a ratio scale. Use difference and explain why division is invalid.'
        if 'unique series' in str(exc):
            help_text='Use original group names and spellings in compare. Use labels for translation only.'
        say('repair',reason=str(exc),error=type(exc).__name__,next=help_text)
        return 2


if __name__=='__main__':
    sys.exit(main())

