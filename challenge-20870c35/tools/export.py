"""Render a real deck. A successful render without review is not a visual sign-off."""
from io_core import *
import argparse,sys,subprocess,shutil,platform,re
from importlib import metadata

def tools():
    info=dict(os=platform.platform(),python=platform.python_version(),python_path=sys.executable)
    for exe in ['soffice','libreoffice','pdftoppm']:info[exe]=shutil.which(exe)
    for package in ['python-pptx','PyMuPDF','fitz','Pillow','pywin32']:
        try:info[package]=metadata.version(package)
        except metadata.PackageNotFoundError:info[package]=None
    return info

def observations(path,n):
    if not path:return [dict(slide=i,status='unknown',observations='Not reviewed. Page count only.',checks={k:'pass' if k=='export_consistency' else 'unknown' for k in CHECKS}) for i in range(1,n+1)]
    rows=read(path)['slides']
    if not isinstance(rows,list) or len(rows)!=n:raise ValueError('review length')
    for i,r in enumerate(rows,1):
        state=r.get('status');checks=r.get('checks')
        if type(r.get('slide'))!=int or r['slide']!=i or state not in ['pass','fail','unknown'] or not nonempty(r.get('observations')):raise ValueError(f'review page {i}: order/status/observations')
        if not isinstance(checks,dict) or set(checks)!=set(CHECKS):raise ValueError(f'review page {i}: checks keys')
        if not all(v in ['pass','not_applicable']+([] if state=='pass' else ['fail','unknown']) for v in checks.values()):raise ValueError(f'review page {i}: invalid check or false pass')
    return rows

def external(cmd,r):
    cmd=list(map(str,cmd));log={'argv':cmd,'returncode':None,'stdout':'','stderr':''}
    r['commands'].append(log)
    def tail(s):return (s.decode('utf8','replace') if isinstance(s,bytes) else s or '')[-4000:]
    try:
        proc=subprocess.run(cmd,capture_output=True,timeout=180)
        log.update(returncode=proc.returncode,stdout=tail(proc.stdout),stderr=tail(proc.stderr))
        if proc.returncode:raise RuntimeError(f'{cmd[0]} exited {proc.returncode}: '+log['stderr'])
    except (OSError,subprocess.TimeoutExpired) as e:
        log.update(stdout=tail(getattr(e,'stdout','')),stderr=tail(getattr(e,'stderr','')) or str(e))
        raise

def powerpoint(src,pdf,r):
    if sys.platform!='win32':raise RuntimeError('PowerPoint requires Windows and pywin32')
    import pythoncom,win32com.client
    pythoncom.CoInitialize()
    app=deck=None
    try:
        app=win32com.client.DispatchEx('PowerPoint.Application')
        r['tools']['powerpoint_version']=str(app.Version)
        r['commands'].append({'api':'PowerPoint.Presentations.Open / SaveAs(32)','src':str(src),'pdf':str(pdf)})
        app.AutomationSecurity=3
        deck=app.Presentations.Open(str(src),ReadOnly=True,Untitled=False,WithWindow=False)
        deck.SaveAs(str(pdf),32)
    finally:
        try:
            if deck is not None:deck.Close()
        finally:
            try:
                if app is not None:app.Quit()
            finally:pythoncom.CoUninitialize()

def limited(src,pdf,r):
    import fitz
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE as K
    prs=Presentation(str(src));warnings=r['warnings']
    r['commands'].append({'api':'python-pptx / PyMuPDF','source':str(src)})
    r['limitations'].append('Limited projection: white background, Helvetica. Themes, groups, SmartArt, animations, CJK glyphs, font metrics, charts, cropping and wrapping require external verification.')
    with fitz.open() as doc:
        for j,sl in enumerate(prs.slides,1):
            page=doc.new_page(width=prs.slide_width/12700,height=prs.slide_height/12700)
            for i,v in enumerate(sl.shapes,1):
                tag=f'page {j} shape {i}'
                def text(rect,body,size):
                    if not body.strip():return
                    room=page.insert_textbox(rect,body,fontname='helv',fontsize=size,color=(.08,.08,.08),align=0)
                    if room<0:warnings.append(tag+': text does not fit')
                    if re.search('[\u3000-\u9fff]',body):warnings.append(tag+': CJK not guaranteed with Helvetica')
                try:
                    x,y,w,h=(a/12700 for a in [v.left,v.top,v.width,v.height])
                    if min(w,h)<=0:raise ValueError('no valid geometry')
                    rect=fitz.Rect(x,y,x+w,y+h)
                    if v.shape_type==K.PICTURE:
                        page.insert_image(rect,stream=v.image.blob,keep_proportion=True)
                        if any([v.crop_left,v.crop_right,v.crop_top,v.crop_bottom]):warnings.append(tag+': verify crop')
                    elif v.has_table:
                        table=v.table
                        dx=w/len(table.columns);dy=h/len(table.rows)
                        for row in range(len(table.rows)):
                            for col in range(len(table.columns)):
                                cell=fitz.Rect(x+col*dx,y+row*dy,x+(col+1)*dx,y+(row+1)*dy)
                                page.draw_rect(cell,color=(.4,.4,.4),width=.5)
                                text(cell,table.cell(row,col).text,12)
                    elif v.has_chart:warnings.append(tag+': chart not represented')
                    elif v.has_text_frame:
                        sizes=[elem.font.size.pt for para in v.text_frame.paragraphs for elem in (para,*para.runs) if elem.font.size is not None]
                        text(rect,v.text,max(sizes,default=18))
                    else:warnings.append(tag+': unsupported shape')
                except Exception as e:warnings.append(tag+': '+str(e))
        doc.set_metadata(dict(title=src.stem,creationDate='D:20000101000000',modDate='D:20000101000000'))
        doc.save(str(pdf),deflate=True,garbage=4)

def previews(pdf,folder,n,dpi,r):
    exe=r['tools']['pdftoppm']
    if exe:
        external([exe,'-png','-r',dpi,pdf,folder/'page'],r)
        pages=sorted(folder.glob('page-*.png'),key=lambda p:int(p.stem.split('-')[-1]))
        if [int(p.stem.split('-')[-1]) for p in pages]!=list(range(1,n+1)):raise ValueError(f'preview sequence/count {len(pages)} expected {n}')
    else:
        import fitz
        r['commands'].append(dict(api='PyMuPDF get_pixmap',dpi=dpi))
        pages=[]
        with fitz.open(pdf) as doc:
            for i,p in enumerate(doc,1):
                target=folder/f'page-{i}.png'
                p.get_pixmap(dpi=dpi,alpha=False).save(str(target))
                pages.append(target)
    if len(pages)!=n:raise ValueError(f'got {len(pages)} previews, expected {n}')
    return {f'previews/slide-{i:03d}.png':p.read_bytes() for i,p in enumerate(pages,1)}

def export(a):
    out=Path(a.output_dir).resolve();src=Path(a.pptx).resolve()
    report=Path(a.report or out/'render_report.json').resolve()
    protect=[src,a.review,out/'presentation.pdf',out/'presentation.pptx']
    r=dict(status='fail',exporter=a.exporter,tools=tools(),commands=[],warnings=[],errors=[],pptx_sha256=None,pdf_sha256=None,pdf='presentation.pdf',previews=[],slides=[],limitations=['Count checks do not verify visual or scientific accuracy.'],dpi=a.dpi)
    try:
        if not src.is_file():raise FileNotFoundError(src)
        rows=observations(a.review,a.expected_slides)
        if a.dpi<72:raise ValueError('DPI must be >= 72')
        if report.parent==out/'previews' or report.suffix.lower() in ['.pdf','.pptx','.png']:raise ValueError('unsafe report location')
        safe_report(report,protect)
        r['pptx_sha256']=digest(src)
        exe=a.soffice or r['tools']['soffice'] or r['tools']['libreoffice']
        engine=('libreoffice' if exe else 'python') if a.exporter=='auto' else a.exporter
        r['exporter']=engine
        with tempfile.TemporaryDirectory(prefix='render-') as work:
            d=Path(work).resolve();pdf=d/'presentation.pdf'
            if engine=='libreoffice':
                if not exe:raise RuntimeError('no LibreOffice executable')
                external([exe,'-env:UserInstallation='+(d/'profile').as_uri(),'--headless','--convert-to','pdf','--outdir',d,src],r)
                produced=d/(src.stem+'.pdf')
                if produced!=pdf:os.replace(produced,pdf)
            elif engine=='powerpoint':powerpoint(src,pdf,r)
            else:limited(src,pdf,r)
            if not pdf.is_file() or not pdf.read_bytes().startswith(b'%PDF-'):raise ValueError('invalid PDF')
            png=previews(pdf,d,a.expected_slides,a.dpi,r)
            if any(not b.startswith(b'\x89PNG\r\n\x1a\n') for b in png.values()):raise ValueError('invalid PNG output')
            status='pass' if all(x['status']=='pass' for x in rows) else 'review_required'
            r.update(pdf_sha256=digest(pdf),previews=list(png),slides=rows,status=status,warnings=sorted(set(r['warnings'])))
            if digest(src)!=r['pptx_sha256']:raise ValueError('source changed during export')
            targets={out/k:v for k,v in png.items()}
            old=[p for p in (out/'previews').glob('*') if p.is_file() and p.suffix.lower()=='.png' and p not in targets]
            targets[out/'presentation.pdf']=pdf.read_bytes()
            targets[report]=dump(r)
            publish(targets,old,[src,a.review])
            return int(a.require_reviewed and status!='pass')
    except Exception as exc:
        r.update(status='fail',errors=[str(exc)],slides=[])
        print(exc,file=sys.stderr)
        try:
            if report.parent!=out/'previews':write(safe_report(report,protect),r,protect)
        except Exception as err:print(err,file=sys.stderr)
        return 2

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for key in ['pptx','output-dir']:p.add_argument('--'+key,required=True)
    p.add_argument('--expected-slides',type=positive,required=True)
    p.add_argument('--exporter',choices=['auto','libreoffice','powerpoint','python'],default='auto')
    p.add_argument('--dpi',type=int,default=144)
    p.add_argument('--soffice',help='Explicit LibreOffice executable')
    p.add_argument('--review',help='Ordered observations from actual inspection')
    p.add_argument('--report',help='Defaults to OUTPUT/render_report.json')
    p.add_argument('--require-reviewed',action='store_true',help='Publish pending renders, then return 1 if not reviewed')
    return export(p.parse_args(argv))
if __name__=='__main__':sys.exit(main())
