"""Read-only measurements. Coordinates are in inches."""
import importlib
import importlib.metadata
import platform
import posixpath
import re
import shutil
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

NS = dict(p='http://schemas.openxmlformats.org/presentationml/2006/main',
          a='http://schemas.openxmlformats.org/drawingml/2006/main',
          r='http://schemas.openxmlformats.org/officeDocument/2006/relationships')


def environment():
    packages, tools = {}, {}
    for dist, name in [('python-pptx','pptx'), ('pymupdf','fitz'), ('pdfplumber','pdfplumber'),
                       ('pypdf','pypdf'), ('Pillow','PIL')]:
        info = packages[dist] = dict(module=name, available=False, version=None)
        try:
            info['version'] = importlib.metadata.version(dist)
        except Exception:
            pass
        try:
            mod = importlib.import_module(name)
            info['available'] = True
            info['version'] = info['version'] or getattr(mod,'__version__',None)
        except Exception as exc:
            info['error'] = str(exc)
    for tool in ('soffice','libreoffice','pdftoppm','pdftotext'):
        path = shutil.which(tool)
        info = tools[tool] = dict(path=path, available=bool(path), version=None)
        if path:
            try:
                proc = subprocess.run([path, '-v' if tool.startswith('pdf') else '--version'],
                                      capture_output=True, timeout=5, errors='replace')
                data = (proc.stdout or proc.stderr).strip().splitlines()
                if proc.returncode == 0 and data:
                    info['version'] = data[0]
            except (OSError, subprocess.TimeoutExpired) as exc:
                info['error'] = str(exc)
    return dict(python_version=platform.python_version(), platform=platform.platform(),
                python_packages=packages, cli_tools=tools)


def library():
    try:
        from pptx import Presentation
    except ImportError:
        return None
    return Presentation


def inches(value):
    return None if value is None else round(int(value) / 914400, 3)


def safe(obj, name):
    try:
        return getattr(obj, name)
    except (AttributeError, ValueError, KeyError, TypeError):
        return None


def position(ph):
    fmt = ph.placeholder_format
    return dict(idx=fmt.idx, type=str(fmt.type), name=ph.name,
                **{k: inches(safe(ph,k)) for k in ('left','top','width','height')})


def layout(path):
    load = library()
    if load is None:
        return limited(path, True)
    prs = load(str(path))
    pages, masters = [], []
    for i, slide in enumerate(prs.slides, 1):
        title = slide.shapes.title
        pages.append(dict(slide_index=i, title=title.text if title is not None else None,
                          layout_name=slide.slide_layout.name, shape_count=len(slide.shapes)))
    for mi, master in enumerate(prs.slide_masters):
        layouts = [dict(layout_index=i, name=lay.name, placeholders=[position(ph) for ph in lay.placeholders])
                   for i,lay in enumerate(master.slide_layouts)]
        masters.append(dict(master_index=mi, layouts=layouts))
    return dict(parser='python-pptx',file=str(path),slide_width_in=inches(prs.slide_width),
                slide_height_in=inches(prs.slide_height), existing_slides_count=len(pages),
                existing_slides=pages, masters=masters)


def linked_notes(z, part):
    parent, fname = posixpath.split(part)
    rels = posixpath.join(parent, '_rels', fname+'.rels')
    if rels not in z.namelist():
        return False
    for rel in ET.fromstring(z.read(rels)):
        if rel.get('Type','').endswith('/notesSlide') and rel.get('TargetMode') != 'External':
            target = posixpath.normpath(posixpath.join(parent,rel.get('Target'))).lstrip('/')
            root = ET.fromstring(z.read(target))
            for sp in root.findall('.//p:sp',NS):
                ph = sp.find('.//p:ph',NS)
                if ph is not None and ph.get('type') in ('sldNum','dt','hdr','ftr','sldImg'):
                    continue
                if any((n.text or '').strip() for n in sp.findall('.//a:t',NS)):
                    return True
    return False


def limited(path, mapping):
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read('ppt/presentation.xml'))
        names = z.namelist()
        parts = sorted((n for n in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)),
                       key=lambda p:int(re.search(r'(\d+)\.xml$',p)[1]))
        if len(pres.findall('p:sldIdLst/p:sldId', NS)) != len(parts):
            raise ValueError('slide parts disagree with presentation')
        if not mapping:
            rows = []
            for i,name in enumerate(parts,1):
                page = ET.fromstring(z.read(name))
                texts = [x.text.strip() for x in page.findall('.//a:t',NS) if (x.text or '').strip()]
                rows.append(dict(page=i,part=name,characters=len('\n'.join(texts)),
                                 pictures=len(page.findall('.//p:pic',NS)),tables=len(page.findall('.//a:tbl',NS)),
                                 has_notes=linked_notes(z,name),min_pt=None))
            return dict(parser='xml-limited', limitation='Numeric part order. Font sizes unknown.', pages=rows)
        size = pres.find('p:sldSz',NS)
        layouts = []
        for filename in sorted(n for n in names if re.fullmatch(r'ppt/slideLayouts/slideLayout\d+\.xml',n)):
            root = ET.fromstring(z.read(filename))
            cs = root.find('p:cSld',NS)
            placeholders = []
            for shape in cs.findall('p:spTree/*',NS):
                ph = shape.find('.//p:ph',NS)
                if ph is None:
                    continue
                meta = shape.find('.//p:cNvPr',NS)
                item = dict(idx=int(ph.get('idx','0')), type=ph.get('type','obj'),
                            name=meta.get('name') if meta is not None else None)
                for key,part,attr in [('left','off','x'),('top','off','y'),('width','ext','cx'),('height','ext','cy')]:
                    el = shape.find('./p:spPr/a:xfrm/a:'+part,NS)
                    item[key] = inches(el.get(attr)) if el is not None else None
                placeholders.append(item)
            layouts.append(dict(file=filename,name=cs.get('name'),placeholders=placeholders))
        return dict(parser='xml-limited',file=str(path),existing_slides_count=len(parts),masters=None,
                    existing_slides=parts,layouts=layouts,slide_width_in=inches(size.get('cx')) if size is not None else None,
                    slide_height_in=inches(size.get('cy')) if size is not None else None,
                    limitation='Only explicit geometry. No master binding or presentation order inferred.')


def slides(path):
    load = library()
    if load is None:
        return limited(path,False)
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = load(str(path))
    rows = []
    for i, page in enumerate(prs.slides,1):
        chars = pictures = tables = 0
        sizes = []
        for shape in page.shapes:
            pictures += int(shape.shape_type == MSO_SHAPE_TYPE.PICTURE or
                            shape._element.tag.endswith('}pic'))
            tables += int(shape.has_table)
            if shape.has_text_frame:
                chars += len(shape.text.strip())
                for p in shape.text_frame.paragraphs:
                    for run in p.runs:
                        size = run.font.size
                        if size is not None:
                            sizes.append(round(size.pt,1))
        frame = page.notes_slide.notes_text_frame if page.has_notes_slide else None
        rows.append(dict(page=i,characters=chars,pictures=pictures,tables=tables,
                         min_pt=min(sizes,default=None),has_notes=bool(frame is not None and frame.text.strip())))
    return dict(parser='python-pptx',pages=rows)
