import argparse,sys,importlib
from pathlib import Path

def main():
    parser=argparse.ArgumentParser()
    subs=parser.add_subparsers(dest='action',required=True)
    for module,actions in [('core','inventory verify'),('render','proof'),('drawing','draw'),('layout','layers tree'),('editing','patch simple'),('inspect_svg','links ports'),('evidence','claims'),('example','demo')]:
        for name in actions.split():
            p=subs.add_parser(name)
            p.set_defaults(module=module)
            p.add_argument('paths',type=Path,nargs={'demo':0,'claims':4,'patch':3,'simple':3,'links':3,'ports':3}.get(name,2)) if name!='demo' else p.set_defaults(paths=[])
            if name=='verify':
                p.add_argument('extra',nargs='*');p.add_argument('--draft',type=Path)
            if name=='inventory':p.add_argument('--find',action='append',default=[])
            if name=='proof':
                p.add_argument('--dpi',type=int,default=200);p.add_argument('--before',type=Path);p.add_argument('--protect',action='append',default=[])
    kw=vars(parser.parse_args())
    if kw.get('dpi',1)<=0 or any(not s.strip() for s in kw.get('find',[])):parser.error('positive dpi and nonblank terms required')
    name=kw.pop('action');paths=kw.pop('paths')
    try:getattr(importlib.import_module(kw.pop('module')),name)(*paths,**kw)
    except Exception as e:
        print(name,paths,type(e).__name__,str(e),file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())



