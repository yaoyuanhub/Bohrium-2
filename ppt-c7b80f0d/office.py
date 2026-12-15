"""Read OPC relationships in presentation order. All geometry is in inches."""
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import posixpath as pp
from urllib.parse import unquote

P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def rect(shape):
    xf = shape.find(P+'spPr/'+A+'xfrm')
    if xf is None:
        xf = shape.find(P+'xfrm')
    off = xf.find(A+'off') if xf is not None else None
    ext = xf.find(A+'ext') if xf is not None else None
    return [round(int(n.get(k))/914400,3) if n is not None and n.get(k) is not None else None
            for n,k in [(off,'x'),(off,'y'),(ext,'cx'),(ext,'cy')]]

def shapes(xml):
    tree = xml.find(P+'cSld/'+P+'spTree')
    if tree is None:
        raise ValueError('missing shape tree')
    return [s for s in tree if s.tag in {P+n for n in ('sp','pic','graphicFrame','grpSp','cxnSp','contentPart')}]

def value(sh):
    return '\n'.join(''.join(t.text or '' for t in p.iter(A+'t')) for p in sh.iter(A+'p')).strip()

def props(sh):
    name = sh.find('./*/'+P+'cNvPr')
    ph = sh.find('./*/'+P+'nvPr/'+P+'ph')
    return dict(id=int(name.get('id')) if name is not None else None,
                name=name.get('name') if name is not None else '',
                idx=int(ph.get('idx','0')) if ph is not None else None,
                kind=ph.get('type','obj') if ph is not None else None,
                box=rect(sh))

def layer(xml, index, fallback=()):
    c=xml.find(P+'cSld')
    info=dict(index=index,name=c.get('name',''),placeholders=[],fixed=[])
    for sh in shapes(xml):
        item=props(sh)
        if item['idx'] is None:
            item['text']=value(sh)
            info['fixed'].append(item)
        else:
            bases={'ctrTitle':'title','subTitle':'body','obj':'body','pic':'body','tbl':'body','chart':'body'}
            like=[x for x in fallback if x['kind']==bases.get(item['kind'],item['kind'])]
            if len(like)==1 and None in item['box']:
                item['box']=[x if x is not None else y for x,y in zip(item['box'],like[0]['box'])]
                item['inherits_from_master']=like[0]['id']
            info['placeholders'].append(item)
    return info

class Parts:
    def __init__(self,z):
        self.z=z
        self.rels={}
    def get(self,path):
        return ET.fromstring(self.z.read(path))
    def links(self,path):
        if path not in self.rels:
            d,n=pp.split(path)
            relpath=pp.join(d,'_rels',n+'.rels')
            children=self.get(relpath) if relpath in self.z.namelist() else []
            self.rels[path]={e.get('Id'):(e.get('Type').rsplit('/',1)[-1],
                pp.normpath(pp.join(d,unquote(e.get('Target')))).lstrip('/'))
                for e in children if e.get('TargetMode')!='External'}
        return self.rels[path]
    def one(self,path,kind):
        return next((p for k,p in self.links(path).values() if k==kind),None)
    def ordered(self,path,tag):
        for e in self.get(path).iter(P+tag):
            yield self.links(path)[e.get(R+'id')][1]

def inspect(path, basic=False):
    with ZipFile(path) as z:
        bad=z.testzip()
        if bad:
            raise ValueError('CRC '+bad)
        book=Parts(z)
        root='ppt/presentation.xml'
        size=book.get(root).find(P+'sldSz')
        report={'width':round(int(size.get('cx'))/914400,3),
                'height':round(int(size.get('cy'))/914400,3),'masters':[],'slides':[],
                'units':'inch','box_order':'x,y,w,h','reader':'OOXML','font_known':False}
        mapping={}
        for mi,mp in enumerate(book.ordered(root,'sldMasterId')):
            m=layer(book.get(mp),mi)
            m['layouts']=[]
            for li,lp in enumerate(book.ordered(mp,'sldLayoutId')):
                layout=layer(book.get(lp),li,m['placeholders'])
                m['layouts'].append(layout)
                mapping[lp]=(mi,li,layout['name'])
            report['masters'].append(m)
        if not mapping:
            raise ValueError('missing master/layout')
        extended=False
        if not basic:
            try:
                from pptx import Presentation
            except ImportError:
                pass
            else:
                try:
                    pres=Presentation(str(path))
                    if len(pres.slide_masters)!=len(report['masters']):
                        raise ValueError('inconsistent masters')
                    for mi,master in enumerate(pres.slide_masters):
                        for li,layout in enumerate(master.slide_layouts):
                            items=report['masters'][mi]['layouts'][li]
                            items['name']=layout.name
                            for ph in layout.placeholders:
                                row=next((a for a in items['placeholders'] if a['id']==ph.shape_id),None)
                                if row:
                                    wh=[ph.left,ph.top,ph.width,ph.height]
                                    row['box']=[round(v/914400,3) if v is not None else old
                                                for v,old in zip(wh,row['box'])]
                    extended=True
                except (ValueError,KeyError,AttributeError,IndexError,TypeError) as err:
                    report['library_detail']=str(err)
        report['reader']='python-pptx + OOXML' if extended else 'OOXML'
        report['font_known']=extended
        for num,page in enumerate(book.ordered(root,'sldId'),1):
            xml=book.get(page)
            lp=book.one(page,'slideLayout')
            if lp not in mapping:
                raise ValueError('slide %s invalid layout'%num)
            mi,li,label=mapping[lp]
            obj=shapes(xml)
            title=''
            items=[]
            texts=[]
            pics=tables=0
            sizes=[]
            for sh in obj:
                row=props(sh)
                row['text']=value(sh)
                row['type']=sh.tag.split('}')[-1]
                if row['kind'] in ('title','ctrTitle'):
                    title=row['text']
                if row['idx'] is not None:
                    phs=report['masters'][mi]['layouts'][li]['placeholders']
                    base=[a for a in phs if a['idx']==row['idx']]
                    if len(base)==1:
                        row['box']=[a if a is not None else b for a,b in zip(row['box'],base[0]['box'])]
                items.append(row)
                texts += [t.text or '' for t in sh.iter(A+'t')]
                for pic in sh.iter(P+'pic'):
                    blip=pic.find('.//'+A+'blip')
                    if blip is not None and blip.get(R+'embed'):
                        target=book.links(page)[blip.get(R+'embed')][1]
                        if not z.getinfo(target).file_size:
                            raise ValueError('empty picture '+target)
                        pics+=1
                tables+=sum(1 for t in sh.iter(A+'tbl') if t.find(A+'tr') is not None)
                if extended:
                    for run in sh.iter(A+'r'):
                        fmt=run.find(A+'rPr')
                        if fmt is not None and fmt.get('sz') and value_run(run):
                            sizes.append(int(fmt.get('sz'))/100)
                    for fmt in sh.iter(A+'defRPr'):
                        if fmt.get('sz'):sizes.append(int(fmt.get('sz'))/100)
            note=book.one(page,'notesSlide')
            notes=''
            if note:
                notes='\n'.join(value(sh) for sh in shapes(book.get(note))
                                if props(sh)['kind'] in ('body',None)).strip()
            report['slides'].append(dict(page=num,part=page,master=mi,layout=li,layout_name=label,
                title=title,objects=items,object_count=len(items),chars=len(''.join(texts).strip()),
                pictures=pics,tables=tables,notes=notes,min_pt=min(sizes) if sizes else None))
        report['slide_count']=len(report['slides'])
        return report

def value_run(run):
    return (run.findtext(A+'t') or '').strip()

