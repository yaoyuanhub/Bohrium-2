"""Validate a supplied talk, or construct native slides without selecting content."""
import argparse,sys
from content import *

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest='op',required=True)
    for op in ('build','editorial-check'):
        q=subs.add_parser(op,help=op,description='Validate plan, ledger and optional questions. '+('Rebuild all slides in a copy of the template.' if op=='build' else 'Report only.'))
        for k in ('plan','ledger','qa'):q.add_argument('--'+k,required=k!='qa',metavar='FILE')
        if op=='build':
            q.add_argument('--output-dir',required=True)
            q.add_argument('--template',help='optional actual template or starter PPTX for complete rebuild')
            q.add_argument('--with-editorial',action='store_true',help='on success publish editorial_check.json from the same validation')
        else:q.add_argument('--report',required=True)
    a=p.parse_args(argv)
    build=a.op=='build'
    path=Path(a.output_dir)/'build_report.json' if build else Path(a.report)
    inputs={i:getattr(a,i,None) for i in ('plan','ledger','qa')}
    protected=[*inputs.values(),getattr(a,'template',None)]
    report={}
    try:
        safe_report(path,protected)
        docs={k:read(v) for k,v in inputs.items() if v}
        if a.qa and docs.get('qa') is None:docs['qa']={}
        c=Check(**docs)
        report=c.report()
        if build:report['inputs']={k:dict(path=v,sha256=digest(v)) if v else None for k,v in inputs.items()}
        if c.errors or not build:
            write(path,report,protected)
            return int(bool(c.errors))
        from compose import make
        make(c,a,report,protected)
        return 0
    except Exception as exc:
        print(exc,file=sys.stderr)
        try:write(safe_report(path,protected),dict(report,status='fail',errors=[str(exc)]),protected)
        except Exception as err:print(err,file=sys.stderr)
        return 2
if __name__=='__main__':sys.exit(main())
