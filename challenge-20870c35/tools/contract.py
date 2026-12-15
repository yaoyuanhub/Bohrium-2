"""Contract initialization and on-disk checks."""
from io_core import *
import sys,argparse

def fields(schema,nested=False):
    if isinstance(schema,dict):
        if isinstance(schema.get('properties'),dict):return schema['properties']
        if nested:
            if 'fields' in schema:return fields(schema['fields'])
            return {}
        return schema
    if not isinstance(schema,list):raise ValueError('invalid output_contract')
    out={}
    for d in schema:
        key=d if isinstance(d,str) else (d.get('name') or d.get('field')) if isinstance(d,dict) else None
        if not nonempty(key) or key in out:raise ValueError(f'invalid field {key}')
        out[key]=d if isinstance(d,dict) else {}
    return out

def types(spec):
    t=spec.get('type') if isinstance(spec,dict) else spec
    return t if isinstance(t,list) else [t]

def empty(spec):
    nested=fields(spec,True) if isinstance(spec,dict) else {}
    if nested or (isinstance(spec,dict) and ('fields' in spec or 'properties' in spec)):
        return {k:empty(v) for k,v in nested.items()}
    t=next((i for i in types(spec) if i and i!='null'),None)
    return '' if t=='string' else [] if t=='array' else {} if t=='object' else None

def case_data(path):
    c=read(path)
    if not isinstance(c,dict) or type(c.get('case_id')) not in (int,str):
        raise ValueError('case_id must be string or integer')
    return c['case_id'],fields(c['output_contract'])

def init(args):
    key,spec=case_data(args.case)
    dest=Path(args.output)
    safe_dest(dest,[args.case])
    fresh=not dest.exists()
    result={'case_id':key} if fresh else read(dest)
    if not isinstance(result,dict) or type(result.get('case_id'))!=type(key) or result['case_id']!=key:
        raise ValueError('existing case_id mismatch')
    def merge(obj,skeleton):
        for k,v in skeleton.items():
            if k not in obj:obj[k]=v
            elif isinstance(v,dict) and isinstance(obj[k],dict):merge(obj[k],v)
    merge(result,{k:empty(d) for k,d in spec.items()})
    if 'status' in spec and result.get('status') in (None,''):result['status']='partial'
    if fresh and 'state' in spec:result['state']='partial'
    write(dest,result)
    return 0

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='op',required=True)
    for name,helptext in [('init-result','Create or resume a same-case result FILE'),('audit','Check the actual delivery DIRECTORY')]:
        q=sub.add_parser(name,help=helptext,description=helptext)
        q.add_argument('--case',required=True)
        q.add_argument('--output',required=True,metavar='FILE' if name=='init-result' else 'DIR')
        if name=='audit':
            q.add_argument('--expected-slides',required=True,type=positive)
            q.add_argument('--expected-seconds',required=True,type=positive)
            q.add_argument('--report',required=True)
    args=p.parse_args(argv)
    try:
        if args.op=='init-result':return init(args)
        from inspect_output import audit
        return audit(args)
    except Exception as e:
        print(f'{args.op}: {e}',file=sys.stderr)
        return 2
if __name__=='__main__':sys.exit(main())
