import argparse,ast,sys
from pathlib import Path
import chart_tool as c
from chart_tool import need,read,sha,tag,X
def edits(v,old,log):
    need(log['source_sha256']==sha(old) and log['output_sha256']==sha(v),'edit hashes')
    a,b,diff=c.delta(old,v)
    root,new=[X.parse(f).getroot() for f in [old,v]]
    need(isinstance(log['canvas_changed'],bool),'canvas flag')
    if not log['canvas_changed']:need(all(root.get(k)==new.get(k) for k in ['width','height','viewBox']),'canvas changed')
    records=c.index(log['changes'],'element_id')
    need(set(records)==set(diff),'unlogged named change '+str(set(diff)^set(records)))
    for k,item in records.items():
        need(item['operation']==('add' if k not in a else 'remove' if k not in b else 'update'),'operation')
        need(item['confirmation'] in ['required','not_required'] and item['source_locators'],'edit evidence')
        for side,tree in [('before',a),('after',b)]:
            val=item[side]
            need((val is not None)==(k in tree),'edit presence')
            if isinstance(val,str) and val.startswith('<'):need(c.signature(X.fromstring(val))==c.signature(tree[k]),'edit content')
    if not log['canvas_changed']:
        need(root.attrib==new.attrib,'root metadata')
    def envelope(e):
        return [e.tag,sorted((k,v) for k,v in e.attrib.items() if not (log['canvas_changed'] and k in ('width','height','viewBox'))),(e.text or '').strip(),(e.tail or '').strip(),[envelope(n) if not n.get('id') else n.get('id') for n in e if not n.get('id') or n.get('id') in a.keys()&b.keys()]]
    need(envelope(root)==envelope(new),'unnamed structure changed')
    if any(tag(e)=='image' for e in new.iter()):
        need([c.signature(e) for e in root.iter() if tag(e)=='image']==[c.signature(e) for e in new.iter() if tag(e)=='image'],'image changed')
    return diff
def check(a):
    v=Path(a.svg);root=X.parse(v).getroot();j=read(a.mapping)
    need(not c.validate(j)[1],'mapping warning')
    need(bool(a.original_svg)==bool(a.change_log) and (not a.allow_images or a.original_svg),'edit pair')
    if a.original_svg:edits(v,a.original_svg,read(a.change_log))
    box=c.layers(root,j,a.allow_images)
    for key,want in [('width',a.expect_width),('height',a.expect_height)]:
        if want is not None:need(root.attrib[key].strip()==want.strip(),key)
    if a.plot_script:ast.parse(Path(a.plot_script).read_text(encoding='utf8'))
    need(a.png or not (a.png_size or a.expect_dpi is not None),'PNG required')
    files={k:Path(p) for k,p in [('png',a.png),('pdf',a.pdf)] if p}
    audits={}
    for k,p in files.items():
        info=(c.pnginfo if k=='png' else c.pdfinfo)(p.read_bytes());audits[k]=info
        if k=='png':
            if a.png_size:need(a.png_size==str(info['width'])+'x'+str(info['height']),'PNG size')
            if a.expect_dpi is not None:need(a.expect_dpi>0 and info['dpi'] and all(abs(v-a.expect_dpi)<=.5 for v in info['dpi']),'DPI')
        elif info['media_box']:
            m=info['media_box'];ratio=box[2]/box[3]
            need(abs(m['width_pt']/m['height_pt']-ratio)<=1e-6*max(1,abs(ratio)),'page ratio')
    if a.export_checks:
        r=read(a.export_checks);kinds=r['requested_formats']
        need(r['status'].startswith('pass') and sha(v)==r['svg_sha256'] and Path(r['svg']).resolve()==v.resolve(),'report SVG')
        need(files and set(kinds)==files.keys()==r['artifacts'].keys() and len(kinds)==len(files),'format set')
        for k,p in files.items():
            b=r['artifacts'][k]
            need(p.resolve()==Path(b['path']).resolve() and sha(p)==b['sha256'] and b['bytes']==p.stat().st_size,'preview identity')
            for key in (['width','height'] if k=='png' else ['media_box']):
                need(b['audit'][key]==audits[k][key],'report dimensions')
                if k=='png':need(round(c.finite(root.attrib[key]))==audits[k][key],'canvas pixels')
    print('PASS structure only',audits)
def main():
    p=argparse.ArgumentParser(description='Validate vector layers, edit evidence and supplied real exports')
    p.add_argument('--version',action='version',version=c.VERSION);p.add_argument('svg')
    for name in 'mapping plot-script png pdf expect-width expect-height png-size original-svg change-log export-checks'.split():p.add_argument('--'+name,required=name=='mapping')
    p.add_argument('--expect-dpi',type=float);p.add_argument('--allow-images',action='store_true')
    try:check(p.parse_args());return 0
    except Exception as e:print('Rejected:',e,file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
