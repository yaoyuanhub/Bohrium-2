"""Isolated renderer and disk-only validation of its artifact bundle."""
from opc import *
from evidence import flat
import shutil,subprocess,struct,zlib,time
def png_info(b):
    if b[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('PNG signature')
    k=8;pixels=zlib.decompressobj();decoded=0;done=False
    while k+12<=len(b):
        length=int.from_bytes(b[k:k+4],'big')
        label=b[k+4:k+8];raw=b[k+8:k+8+length];k+=12+length
        if k>len(b) or zlib.crc32(label+raw)!=int.from_bytes(b[k-4:k],'big'):raise ValueError('PNG CRC')
        if label==b'IHDR':w,h=struct.unpack('>II',raw[:8])
        if label==b'IDAT':decoded+=len(pixels.decompress(raw))
        if label==b'IEND':done=True;break
    if not done or not pixels.eof or decoded<=h or min(w,h)<8:raise ValueError('PNG incomplete')
    return w,h
def run(args,timeout=45,env=None):
    r=subprocess.run(args,timeout=max(1,timeout),capture_output=True,env=env)
    if r.returncode:raise RuntimeError(str(args[0])+' '+r.stderr.decode(errors='replace')[:260])
    return r.stdout.decode('utf-8','replace')
def font_inventory(doc,page):
    items=[]
    for ref,ext,kind,name,*rest in page.get_fonts():
        if not ref:continue
        item=dict(name=name,kind=kind,xref=ref)
        try:
            if kind=='Type3':
                tp,procs=doc.xref_get_key(ref,'CharProcs')
                if tp=='xref':procs=doc.xref_object(int(procs.split()[0]))
                ids=[int(v) for v in re.findall(r'(\d+)\s+\d+\s+R',procs)]
                sizes=[len(doc.xref_stream(int(n)) or b'') for n in ids]
                item.update(glyph_stream_count=len(sizes),embedded=bool(sizes and min(sizes)),bytes=sum(sizes))
            else:
                n=len(doc.extract_font(ref)[3] or b'')
                item.update(embedded=bool(n),bytes=n)
        except Exception as exc:item.update(embedded=False,error=str(exc)[:100])
        items.append(item)
    return items
def contrast_audit(page):
    # Approximate using the most recent solid vector fill at the text centre.
    fills=[x for x in page.get_drawings() if x.get('fill') and len(x['fill'])==3 and x.get('fill_opacity',1)>.97]
    spans=[]
    for block in page.get_text('dict',flags=0)['blocks']:
        for line in block.get('lines',[]):
            for s in line['spans']:
                x,y,r,b=s['bbox']
                bg=next((d['fill'] for d in reversed(fills) if d['rect'].width>=.93*(r-x) and d['rect'].height>=.95*(b-y) and ((x+r)/2,(y+b)/2) in d['rect']),None)
                if bg is None or not s['text'].strip():continue
                fg=[v/255 for v in int(s['color']).to_bytes(3,'big')]
                ratio=round(contrast(luminance(bg),luminance(fg)),2)
                spans.append(dict(text=s['text'][:85],ratio=ratio,pt=round(s['size'],2)))
    return spans
def pdf_read(pdf):
    try:
        import fitz
        with fitz.open(pdf) as d:
            return [dict(text=p.get_text(),wh=list(p.rect)[2:],fonts=sorted({f[3] for f in p.get_fonts()}),
                         font_inventory=font_inventory(d,p),contrast=contrast_audit(p),images=len(p.get_image_info()),outside=[w[4] for w in p.get_text('words') if min(w[:2])< -1 or w[2]>p.rect.width+1 or w[3]>p.rect.height+1]) for p in d]
    except ImportError:
        b=run(['pdftotext','-bbox','-enc','UTF-8',str(pdf),'-'])
        x=E.fromstring(b[b.index('<html'):])
        result=[]
        for pg in x.findall('.//{*}page'):
            w,h=float(pg.get('width')),float(pg.get('height'));words=pg.findall('.//{*}word')
            outside=[t.text for t in words if min(float(t.get('xMin')),float(t.get('yMin')))<-1 or float(t.get('xMax'))>w+1 or float(t.get('yMax'))>h+1]
            result.append(dict(text=' '.join(t.text or '' for t in words),wh=[w,h],outside=outside))
        return result
def inspect_render(folder,report,manifest):
    errors=[];review=[]
    deck=folder/'deck.pptx';pdf=folder/'deck.pdf'
    if not manifest or manifest.get('pptx_sha256')!=digest(deck) or manifest.get('pptx_sha256')!=report['sha256']:
        errors.append('missing or stale export manifest')
    if not pdf.is_file() or digest(pdf)!=manifest.get('pdf_sha256'):errors.append('missing or changed PDF')
    files=sorted((folder/'previews').glob('*.png'))
    if len(files)!=report['count'] or [p.name for p in files]!=[f'page-{i:03}.png' for i in range(1,report['count']+1)]:errors.append('PNG sequence/count')
    facts=[]
    try:
        facts=pdf_read(pdf)
        if len(facts)!=report['count']:errors.append('PDF page count')
        for i,(f,p) in enumerate(zip(facts,report['pages']),1):
            w,h=f['wh'];size=report['size']
            if max(abs(w-size[0]/PT),abs(h-size[1]/PT))>1:errors.append('PDF wrong size page '+str(i))
            missing_fonts=[item['name'] for item in f.get('font_inventory',[]) if not item['embedded']]
            if missing_fonts:review.append('page %d font embedding unconfirmed '%i+str(missing_fonts))
            weak=[s['text'] for s in f.get('contrast',[]) if s['ratio']<3 and len(s['text'])>1]
            if weak:review.append('page %d possible low contrast '%i+str(weak)[:150])
            if f['outside']:errors.append('PDF text outside page '+str(i))
            ink=flat(f['text']).replace('•','')
            missing=[]
            for shape in p['shapes']:
                if shape['name']=='Fit sldNum' or shape['kind'] not in ('sp','tbl'):continue
                for line in shape['text'].splitlines():
                    needle=flat(line).replace('•','')
                    if needle and needle not in ink:missing.append(line)
            if missing:
                f['unmatched_text']=missing
                review.append('page %s PDF text missing or reordered: '%i+str(missing)[:135])
            if not ink and any(s['text'] for s in p['shapes']):errors.append('PDF has no extractable text '+str(i))
            if any(s['kind']=='pic' for s in p['shapes']) and f.get('images')==0:review.append('page %s image not confirmed in PDF'%i)
            if i<=len(files):
                pic=files[i-1];data=pic.read_bytes()
                if manifest.get('png',{}).get(pic.name)!=sha(data):errors.append('changed PNG '+pic.name)
                a,b=png_info(data)
                if abs(a/b-w/h)>.01:errors.append('wrong PNG aspect '+pic.name)
    except Exception as exc:errors.append('unreadable render '+str(exc)[:220])
    return dict(status='fail' if errors else 'review' if review else 'pass',errors=errors,review=review,pages=facts)
def export(deck,report,deadline=None,engine=None):
    output=deck.parent
    if (output/'deck.pdf').exists() or (output/'previews').exists():raise ValueError('export requires a fresh run folder')
    engine=engine or os.getenv('SOFFICE') or shutil.which('soffice') or shutil.which('libreoffice')
    if not engine:raise RuntimeError('LibreOffice not found')
    def left(maximum):
        t=maximum if deadline is None else min(maximum,deadline-time.monotonic())
        if t<2:raise TimeoutError('render time exhausted')
        return t
    with tempfile.TemporaryDirectory(prefix='fit-render-',dir=output.parent,ignore_cleanup_errors=True) as tmp:
        t=Path(tmp).resolve();pdf=t/'deck.pdf';source=t/'deck.pptx'
        shutil.copyfile(deck,source)
        engine_log=run([str(engine),'-env:UserInstallation='+(t/'profile').as_uri(),'--headless','--nologo','--norestore','--convert-to','pdf','--outdir',str(t),str(source)],left(145),dict(os.environ,TEMP=str(t),TMP=str(t)))
        if not pdf.exists() or pdf.read_bytes()[:5]!=b'%PDF-':raise RuntimeError('renderer did not produce a PDF '+engine_log[:180])
        folder=output/'previews';folder.mkdir()
        shutil.copyfile(pdf,output/'deck.pdf')
        manifest=dict(pptx_sha256=digest(source),pdf_sha256=digest(pdf),png={},renderer=Path(engine).name)
        if shutil.which('pdffonts'):
            try:manifest['fonts']=run(['pdffonts',str(pdf)],left(20))
            except Exception as e:manifest['font_error']=str(e)
        if shutil.which('pdftoppm'):
            run(['pdftoppm','-r','112','-png',str(pdf),str(t/'sheet')],left(100))
            pics=sorted(t.glob('sheet-*.png'),key=lambda p:int(p.stem.split('-')[-1]))
            manifest['tool']='pdftoppm'
            for p in pics:shutil.copyfile(p,folder/('page-%03d.png'%int(p.stem.split('-')[-1])))
        else:
            import fitz
            with fitz.open(pdf) as d:
                for i,p in enumerate(d,1):left(10);p.get_pixmap(dpi=112).save(folder/f'page-{i:03}.png')
            manifest['tool']='PyMuPDF'
        manifest['png']={p.name:digest(p) for p in sorted(folder.glob('*.png'))}
        dump(output/'export.json',manifest)
        return inspect_render(output,report,manifest)
