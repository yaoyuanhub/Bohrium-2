"""Patch an unshared chart point in XML and XLSX, or fork a shared image reference."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from decimal import Decimal
import posixpath,re
from lxml import etree as ET
from PIL import Image

CH='http://schemas.openxmlformats.org/drawingml/2006/chart'
def patch(pkg,op,folder):
    from native_edit import by_index, objects, one, relname, tag, target, sha
    part=by_index(pkg.pages,op['page'],'page',1)
    slide=pkg.xml(part)
    shape=one([s for i,n,s in objects(slide) if int(i)==op['shape_id']],'shape')
    def related(owner,kind,ident):
        return one([e for e in pkg.rels(owner,kind) if e.get('Id')==ident],kind)
    if not str(op.get('reason') or '').strip(): raise ValueError('Specify the reason')
    if op['op']=='image':
        blip=one(shape.findall('./{*}blipFill/{*}blip'),'image reference')
        before=related(part,'image',blip.get(tag('r','embed')))
        old=pkg.read(target(part,before))
        if sha(old)!=op['expect_sha256']:raise ValueError('Image parent changed')
        raw=(folder/op['file']).read_bytes()
        with Image.open(BytesIO(raw)) as pic:
            w,h=pic.size
            ext={'PNG':'png','JPEG':'jpeg'}[pic.format]
            pic.verify()
        with Image.open(BytesIO(old)) as previous:
            if abs((w/h)/(previous.width/previous.height)-1)>.015:
                raise ValueError('Preserve frame and crop with a matching image aspect ratio')
        name='ppt/media/replacement-'+sha(raw)[:24]+'.'+ext
        if name in pkg.names and sha(pkg.read(name))!=sha(raw):raise ValueError('Image part collision')
        pkg.modified[name]=raw
        ct=pkg.xml('[Content_Types].xml')
        if not any(e.get('Extension','').lower()==ext or e.get('PartName')=='/'+name for e in ct):
            ET.SubElement(ct,tag('ct','Override'),PartName='/'+name,ContentType='image/'+ext)
            pkg.put_xml('[Content_Types].xml',ct)
        rels=pkg.xml(relname(part))
        ids={e.get('Id') for e in rels}
        rid='rId'+str(len(ids)+1)
        while rid in ids:rid+='x'
        ET.SubElement(rels,before.tag,Id=rid,Type=before.get('Type'),Target=posixpath.relpath(name,posixpath.dirname(part)))
        blip.set(tag('r','embed'),rid)
        pkg.put_xml(relname(part),rels)
        pkg.put_xml(part,slide)
        return dict(op='image',page=op['page'],before=sha(old),after=sha(raw),reason=op['reason'])
    ref=one(shape.findall('.//{'+CH+'}chart'),'chart reference')
    name=target(part,related(part,'chart',ref.get(tag('r','id'))))
    refs=[e for p in pkg.pages for e in pkg.rels(p,'chart') if target(p,e)==name]
    if len(refs)!=1 or len([el for el in slide.iter() if el.get(tag('r','id'))==ref.get(tag('r','id'))])!=1:
        raise ValueError('Shared chart, first make an independent version')
    xml=pkg.xml(name)
    if xml.find('.//{*}errBars') is not None or xml.find('.//{*}trendline') is not None:
        raise ValueError('Dependent statistics require validated replacements')
    sn=op['series']
    ser=one([s for s in xml.findall('.//{*}ser') if s.findtext('./{*}tx//{*}v')==sn],'series')
    cats=ser.findall('./{*}cat//{*}pt')
    ix=one([p.get('idx') for p in cats if p.findtext('./{*}v')==op['category']],'category')
    val=one(ser.findall('./{*}val/{*}numRef'),'numeric range')
    cell=one(val.findall('./{*}numCache/{*}pt[@idx="'+ix+'"]/{*}v'),'cached value')
    old,new=Decimal(str(op['expect'])),Decimal(str(op['value']))
    if Decimal(cell.text)!=old or not new.is_finite() or Decimal(str(float(new)))!=new or len(new.normalize().as_tuple().digits)>15:
        raise ValueError('Chart value or precision conflict')
    formula=val.findtext('./{*}f')
    match=re.fullmatch(r"'?([^'!]+)'?!\$?([A-Z]+)\$?(\d+):\$?\2\$?(\d+)",formula or '')
    if not match:raise ValueError('Need an internal contiguous column range')
    sheet,col,first,last=match.groups()
    row=int(first)+int(ix)
    if row>int(last):raise ValueError('Point outside formula')
    book=target(name,one(pkg.rels(name,'package'),'workbook'))
    if sum(target(c,r)==book for c in pkg.names if re.fullmatch(r'ppt/charts/[^/]+\.xml',c) for r in pkg.rels(c,'package'))!=1:
        raise ValueError('Shared workbook')
    out=BytesIO()
    def parse(data):return ET.fromstring(data,parser=ET.XMLParser(resolve_entities=False,no_network=True))
    with ZipFile(BytesIO(pkg.read(book))) as src, ZipFile(out,'w',compression=ZIP_DEFLATED) as dest:
        wb=parse(src.read('xl/workbook.xml'))
        rid=one([s.get(tag('r','id')) for s in wb.findall('.//{*}sheet') if s.get('name')==sheet],'sheet')
        rel=one([r for r in parse(src.read('xl/_rels/workbook.xml.rels')) if r.get('Id')==rid],'worksheet')
        path=target('xl/workbook.xml',rel)
        page=parse(src.read(path))
        elem=one(page.findall('.//{*}c[@r="'+col+str(row)+'"]'),'cell')
        v=one(elem.findall('./{*}v'),'numeric value')
        if elem.get('t','n')!='n' or elem.find('./{*}f') is not None or Decimal(v.text)!=old:
            raise ValueError('Workbook is stale or contains a formula')
        cell.text=v.text=str(new)
        for f in src.namelist():dest.writestr(f,ET.tostring(page,encoding='UTF-8',xml_declaration=True) if f==path else src.read(f))
    pkg.modified[book]=out.getvalue()
    pkg.put_xml(name,xml)
    return dict(op='point',page=op['page'],series=sn,category=op['category'],before=str(old),after=str(new),
                reason=op['reason'],worksheet=sheet,cell=col+str(row))

def validate(staged,changes,order):
    from pptx import Presentation
    from evidence import workbook_check,walk_shapes
    if not any(c['op']=='point' for c in changes):return
    d=Presentation(str(staged))
    for row in changes:
        if row['op']=='point':
            for s in walk_shapes(d.slides[order.index(row['page'])].shapes):
                if s.has_chart:workbook_check(s.chart,[c.label for c in s.chart.plots[0].categories])
