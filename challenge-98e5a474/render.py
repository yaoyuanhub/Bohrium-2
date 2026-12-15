from core import *
from contextlib import contextmanager

@contextmanager
def offline():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as driver:
        opts={}
        try: bundled=Path(driver.chromium.executable_path).is_file()
        except OSError:bundled=False
        if not bundled:
            for name in ('chromium','chromium-browser','google-chrome'):
                if shutil.which(name):
                    opts['executable_path']=shutil.which(name);break
            else:opts['channel']='chrome'
        browser=driver.chromium.launch(**opts)
        try:
            page=browser.new_page(java_script_enabled=False)
            page.route('**/*',lambda r:r.abort())
            yield page
        finally:browser.close()
def uri(p):return 'data:image/svg+xml;base64,'+base64.b64encode(p.read_bytes()).decode()
def dimension(root,key,pos):
    raw=root.get(key,'')
    if not raw or raw.endswith('%'):
        v=re.split(r'[,\s]+',root.get('viewBox','').strip())
        need(len(v)==4,'missing viewBox '+key)
        x=float(v[pos])
    else:
        m=re.fullmatch(r'(\d+(?:\.\d*)?|\.\d+)(px|pc|pt|in|mm|cm)?',raw)
        need(m,'invalid dimension '+raw)
        x=float(m[1])*{None:1,'px':1,'pc':16,'pt':96/72,'in':96,'mm':96/25.4,'cm':96/2.54}[m[2]]
    need(math.isfinite(x) and x>0,key);return x

def convert(svg,pdf):
    root=ET.parse(svg).getroot()
    if shutil.which('inkscape'):
        subprocess.run(['inkscape',svg,'--export-type=pdf','--export-filename='+str(pdf)],check=True)
        return 'Inkscape'
    if any(tag(e) in ('marker','pattern','mask','filter') for e in root.iter()):
        w,h=dimension(root,'width',2),dimension(root,'height',3)
        for e in root.iter():
            if tag(e)=='image':
                for k,v in e.attrib.items():
                    if k.split('}')[-1]=='href' and v:need(v.startswith(('data:','#')),'external image '+v)
        with offline() as pg:
            pg.set_content(f'<style>@page{{size:{w}px {h}px;margin:0}} *{{margin:0;padding:0}} img{{display:block;width:{w}px;height:{h}px}}</style><img src="{uri(svg)}">')
            need(pg.locator('img').evaluate('e=>e.complete && e.naturalWidth>0'),'image decode')
            pg.pdf(path=str(pdf),prefer_css_page_size=True,print_background=True)
        return 'Chromium'
    try:import cairosvg
    except ImportError:
        import fitz
        with fitz.open(svg) as doc:pdf.write_bytes(doc.convert_to_pdf())
        return 'MuPDF'
    cairosvg.svg2pdf(url=str(svg),write_to=str(pdf))
    return 'CairoSVG'

def raster(svg,out,stem,dpi):
    from PIL import Image,ImageChops
    pdf=out/(stem+'.pdf')
    engine=convert(svg,pdf)
    subprocess.run(['pdftoppm','-f','1','-l','1','-singlefile','-png','-r',str(dpi),pdf,out/stem],check=True)
    with Image.open(out/(stem+'.png')) as im:rgb=im.convert('RGB')
    box=ImageChops.difference(rgb,Image.new('RGB',rgb.size,'white')).getbbox()
    need(box,'white page '+str(svg))
    return rgb,dict(renderer=engine,ink_bounds=box,pixels=rgb.size)
def hashes(p):
    return {k:digest(ET.canonicalize(ET.tostring(v,encoding='unicode')).encode()) for k,v in index(ET.parse(p).getroot()).items()}
def proof(svg,out,before=None,dpi=200,protect=()):
    from PIL import ImageChops
    need(type(dpi)==int and dpi>0,'dpi')
    a=hashes(svg)
    rgb,r=raster(svg,directory(out),svg.stem,dpi)
    r.update(source=str(svg),sha256=digest(svg.read_bytes()),dpi=dpi,editable_ids=sorted(a))
    if before:
        b=hashes(before)
        r.update(added=sorted(a.keys()-b.keys()),removed=sorted(b.keys()-a.keys()),modified=sorted(k for k in a.keys()&b.keys() if a[k]!=b[k]),protected_changes=[k for k in protect if k not in b or b[k]!=a.get(k)])
        ref=directory(out/'reference-render')
        old,_=raster(before,ref,'before',dpi)
        if rgb.size==old.size:
            delta=ImageChops.difference(rgb,old)
            delta.save(ref/'difference.png');r['changed_pixel_bounds']=delta.getbbox()
        else:r['original_pixels']=old.size
    dump(out/'export-check.json',r)
    need(not r.get('protected_changes'),('protected changes',r.get('protected_changes')))

