"""Optional installation check with generated, non-production materials."""
import tempfile,sys,subprocess,json,hashlib,shutil
from pathlib import Path
from core import need,load,dump

def demo():
    wd=Path(tempfile.mkdtemp(prefix='schematic-'))
    cli=Path(__file__).with_name('diagram.py').resolve()
    def call(*args,exitcode=0):
        p=subprocess.run([sys.executable,'-B',str(cli),*args],cwd=wd,capture_output=True)
        with (wd/'steps.log').open('ab') as log:
            log.write((repr(p.args)+' exit='+str(p.returncode)+'\n').encode()+p.stdout+p.stderr)
        need(p.returncode==exitcode,args)
        return p.stderr
    try:
        (wd/'notes.txt').write_text('Frame feeds hue and texture in parallel. Both are needed for fusion. If rejected acquire a new frame.','utf8')
        ns=[dict(id=k,label=k.title(),source='notes.txt '+k) for k in ['frame','hue','texture','fusion']]
        es=[dict(id=a+'-'+b,type='flow',source='notes.txt sentence '+str(1 if a=='frame' else 2),**{'from':a,'to':b}) for a,b in [('frame','hue'),('frame','texture'),('texture','fusion'),('hue','fusion'),('fusion','frame')]]
        es[-1].update(feedback=True,label='Rejected',source='notes.txt sentence 3')
        dump(wd/'route.json',dict(nodes=ns,edges=es))
        dump(wd/'check.json',dict(objects=ns,edges=es))
        del es[-1]['feedback']
        dump(wd/'loop.json',dict(nodes=ns,edges=es))
        scene="""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="120" viewBox="0 0 360 120">
<style>#signal{fill:none;stroke:black;marker-end:url(#tip)}</style>
<defs><marker id="tip" orient="auto" markerWidth="5" markerHeight="4" refX="5" refY="2"><path d="M0 0L5 2L0 4Z"/></marker></defs>
<g transform="translate(30 20) scale(2)"><rect id="p" width="20" height="40"/><rect id="q" x="110" width="20" height="40"/>
<path id="signal" d="M20 20 C40 0 80 40 110 20"/></g></svg>"""
        for key in ('end','start'):(wd/(key+'.svg')).write_text(scene.replace('marker-end','marker-'+key),'utf8')
        dump(wd/'pins.json',[{'id':'signal','marker':'tip','source':'p to q','tolerance':0.01,'from':dict(id='p',anchor=[1,.5]),'to':dict(id='q',anchor=[0,.5])}])
        initial={p:p.read_bytes() for p in wd.iterdir()}
        call('layers','route.json','art')
        data=load(wd/'art/placed.json')
        a,b,c,d=data['nodes']
        need(a['xy'][0]<b['xy'][0]==c['xy'][0]<d['xy'][0] and data['edges'][-1]['return_y']>max(n['xy'][1]+n['wh'][1]/2 for n in data['nodes']),'layout')
        need(load(wd/'art/evidence.json')=={n['id']:n['source'] for n in ns+es},'sources')
        call('links','art/figure.svg','check.json','labels.json')
        from xml.etree import ElementTree as ET
        ids={e.get('id') for e in ET.parse(wd/'art/figure.svg').iter()}
        need(all(n['id']+'-label' in ids for n in ns+[es[-1]]),'label ID')
        need(b'CycleError' in call('layers','loop.json','refused',exitcode=1),'cycle')
        for name,rc in [('end',0),('start',1)]:
            call('ports',name+'.svg','pins.json',name+'.json',exitcode=rc)
            row=load(wd/(name+'.json'))[0]
            need(row['marker']=='tip' and all(abs(x-180*rc)<1e-6 for x in row['distances']) and len(row['issues'])==2*rc,name)
        need(all(p.read_bytes()==x for p,x in initial.items()),'input changed')
        print('Synthetic example OK: 9 sources, 2 branches, 1 return, reverse distances 180, 180.')
    except Exception:
        print('Inspect',wd,file=sys.stderr);raise
    shutil.rmtree(wd)

