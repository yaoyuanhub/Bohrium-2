'''Expand JSON selections for an existing, independently edited presentation.'''
from pathlib import Path
import json,sys
from structured import resolve
from evidence import write
def prepare(source,index,out):
    if Path(out).resolve() in (Path(source).resolve(),Path(index).resolve()):
        raise ValueError('Preserve input plan and source index')
    plan=resolve(json.loads(Path(source).read_text('utf-8-sig')),index)
    from reason import apply; plan=apply(plan)
    write(Path(out),plan)
if __name__=='__main__':prepare(*sys.argv[1:])
