"""Initialize case, locate evidence and inspect native inputs in one process."""
import argparse,json
from pathlib import Path
from workflow import begin
from evidence import index,write
from slides import inspect

def start(raw,work,out,kind):
    raw=Path(raw).resolve()
    work=Path(work).resolve()
    out=Path(out).resolve()
    case=raw/'case.json'
    if begin(case,out,work):raise ValueError('Check the case contract')
    def read(p):return json.loads(p.read_text('utf-8-sig'))
    order=raw/'artifacts/slide-workorder.json'
    job=read(order) if order.exists() else {}
    assets=[p for p in raw.rglob('*') if p.is_file()]
    chosen=sorted(p for p in assets if p.name=='material.json')+sorted(p for p in assets if
        (p.suffix.lower() in ('.pdf','.csv','.tsv','.txt','.md') and p.name!='task.md') or
        (p.suffix.lower()=='.json' and p.name not in ('material.json','case.json','slide-workorder.json')))
    index(work/'index.json',chosen)
    for i,p in enumerate(sorted(t for t in assets if t.suffix.lower()=='.pptx'),1):
        name=p.stem if p.stem in ('starting-deck','target-template') else 'source-deck-'+str(i)
        inspect(p,work/(name+'.json'))
    values={}
    for record in (read(case),job):
        for node in (record,record.get('spec',{}),record.get('constraints',{}),record.get('requirements',{})):
            if isinstance(node,dict):values.update(node)
    def first(names):return next((values[k] for k in names if k in values),None)
    count=first(['total_slides','slide_count','required_slides','total_slide_count'])
    time=first(['exact_duration_seconds','duration_seconds','max_duration_seconds','total_time_seconds'])
    minutes=first(['exact_duration_minutes','duration_minutes','max_duration_minutes'])
    if not time and minutes: time=float(minutes)*60
    route=first(['mode','requested_mode','task_mode'])
    print(json.dumps(dict(mode=route,count=count,seconds=time,sources=[str(p) for p in chosen])))
    if type(count) is int and 1<=count<=200 and time and float(time)>=count:
        from reason import outline
        write(work/'outline.json',outline(read(work/'index.json')['sources'],count,int(time),kind,values.get('language'),values.get('audience')))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('input',nargs='?',default='/input')
    p.add_argument('work',nargs='?',default='/app/work')
    p.add_argument('output',nargs='?',default='/app/output')
    p.add_argument('--kind',default='experiment',choices=['experiment','theory','review'])
    a=p.parse_args()
    start(a.input,a.work,a.output,a.kind)
