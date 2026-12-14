"""Compose an ordered slide list with native selected source shapes on target layouts."""
from pathlib import Path
from copy import deepcopy
from hashlib import sha256
from pptx import Presentation
from pptx.opc.package import Part, _Relationship
from pptx.opc.packuri import PackURI
from pptx.util import Inches
from lxml import etree as ET
import json,os,sys,tempfile,zipfile,posixpath
R='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
P='{http://schemas.openxmlformats.org/presentationml/2006/main}'
def sha(f):return sha256(Path(f).read_bytes()).hexdigest()

class Importer:
    def __init__(self,deck):
        self.package=deck.part.package
        self.names={str(p.partname) for p in self.package.iter_parts()}
    def fork(self,obj,seen):
        if obj in seen:return seen[obj]
        path=Path(str(obj.partname))
        serial=1
        while True:
            uri=posixpath.join(str(obj.partname).rsplit('/',1)[0],'copy'+str(serial)+'-'+path.name)
            if uri not in self.names:break
            serial+=1
        self.names.add(uri)
        if any(k in obj.content_type.lower() for k in ('oleobject','macroenabled','activex','vba','presentationml.slide+')):
            raise ValueError('Unsupported linked, active or embedded slide content')
        part=Part(PackURI(uri),obj.content_type,self.package,obj.blob)
        seen[obj]=part
        for rel in obj.rels.values():
            if rel.is_external:raise ValueError('External data links need native review')
            child=self.fork(rel.target_part,seen)
            part._rels._rels[rel.rId]=_Relationship(part.partname.baseURI,rel.rId,rel.reltype,'Internal',child)
        return part

    def add(self,origin,shape,page,rect,ids):
        node=deepcopy(shape._element)
        if node.find('.//'+P+'ph') is not None:
            ph=node.find('.//'+P+'ph')
            ph.getparent().remove(ph)
        if node.find('.//'+P+'oleObj') is not None:raise ValueError('Cannot transplant OLE')
        seen={}
        for elem in node.iter():
            if elem.tag==P+'cNvPr':elem.set('id',str(ids[elem.get('id')]))
            if ET.QName(elem).localname in ('stCxn','endCxn'):
                if elem.get('id') not in ids:raise ValueError('Missing connector endpoint')
                elem.set('id',str(ids[elem.get('id')]))
            for key,value in list(elem.attrib.items()):
                if key.startswith(R):
                    rel=origin.part.rels[value]
                    if rel.is_external:
                        if not rel.reltype.endswith('/hyperlink'):raise ValueError('External media requires manual review')
                        rid=page.part.relate_to(rel.target_ref,rel.reltype,is_external=True)
                    else:rid=page.part.relate_to(self.fork(rel.target_part,seen),rel.reltype)
                    elem.set(key,rid)
        page.shapes._spTree.insert_element_before(node,'p:extLst')
        result=page.shapes[-1]
        result.left,result.top,result.width,result.height=[Inches(z) for z in rect]

def verify_relationships(archive):
    # Reading Presentation.slides can renumber part names. Validate the stored graph directly.
    from urllib.parse import unquote
    names=set(archive.namelist())
    for name in names:
        if not name.endswith('.rels'):continue
        base=posixpath.dirname(posixpath.dirname(name))
        rels=ET.fromstring(archive.read(name),parser=ET.XMLParser(resolve_entities=False,no_network=True))
        ids=set()
        for rel in rels:
            key=rel.get('Id')
            if not key or key in ids:raise ValueError('Ambiguous relationship in '+name)
            ids.add(key)
            if rel.get('TargetMode')=='External':continue
            path=unquote(rel.get('Target','').split('#')[0])
            dest=posixpath.normpath(posixpath.join(base,path)).lstrip('/')
            if dest not in names:raise ValueError(f'Broken {name} -> {dest}')

def build(parent,recipe,template,out):
    from slides import layouts,save_json,digest,box,fill_text,add_footers,ph_type,FOOTER_TYPES
    src=Presentation(parent)
    doc=Presentation(template)
    data=json.loads(Path(recipe).read_text('utf-8-sig'))
    if sha(parent)!=data['source_sha256']:raise ValueError('Stale source')
    if not data['slides'] or data.get('required_slides',len(data['slides']))!=len(data['slides']):raise ValueError('Check page count')
    dst=Path(out)
    if dst.exists() or Path(str(dst)+'.report.json').exists():raise ValueError('Keep versions separate')
    dst.parent.mkdir(parents=True,exist_ok=True)
    templates=list(doc.slides._sldIdLst)
    take=Importer(doc)
    pages=[]
    oldsize=[src.slide_width/914400,src.slide_height/914400]
    w,h=[doc.slide_width/914400,doc.slide_height/914400]
    factor=min(w/oldsize[0],h/oldsize[1])
    for no,spec in enumerate(data['slides'],1):
        origins=spec.get('take',[dict(page=spec['source_page'])] if 'source_page' in spec else [])
        base=spec.get('layout_index')
        if base is None:
            blocks=[b['box'] for b in spec.get('add',[])]
            for entry in origins:
                page_num=entry['page']
                if not 1<=page_num<=len(src.slides):
                    raise ValueError('Missing page')
                parent_page=src.slides[page_num-1]
                for shape in parent_page.shapes:
                    if shape==parent_page.shapes.title or ph_type(shape) in FOOTER_TYPES:
                        continue
                    if 'ids' in entry and shape.shape_id not in entry['ids']:
                        continue
                    rect=entry.get('boxes',{}).get(str(shape.shape_id))
                    if rect is None and box(shape):
                        left,top,sw,sh=box(shape)
                        rect=[left*factor+(w-oldsize[0]*factor)/2,top*factor+(h-oldsize[1]*factor)/2,sw*factor,sh*factor]
                    if rect:
                        blocks.append(rect)
            def score(layout):
                rect=next((box(ph) for ph in layout.placeholders if ph_type(ph) in (1,3,5) and box(ph)),None)
                if rect is None:
                    return (2,0,0,0)
                x,y,tw,th=rect
                clash=sum(max(0,min(x+tw,l+bw)-max(x,l))*max(0,min(y+th,t+bh)-max(y,t))
                          for l,t,bw,bh in blocks)
                return (int(tw < w*.58 or y > h*.26), round(clash/max(.01,tw*th),2), -round(tw,2),abs(len(layout.placeholders)-4))
            available=layouts(doc)
            base=min(range(len(available)),key=lambda i:score(available[i]))
        page=doc.slides.add_slide(layouts(doc)[base])
        title=page.shapes.title
        for p in list(page.placeholders):
            if p!=title:p._element.getparent().remove(p._element)
        if title is None:title=page.shapes.add_textbox(Inches(.65), Inches(.25), Inches(w-1.3), Inches(.95))
        warnings=[]
        notes=[]
        kept=[]
        omitted=[]
        name=spec.get('title')
        for entry in origins:
            pn=entry['page']
            if not 1<=pn<=len(src.slides):raise ValueError('Missing page')
            org=src.slides[pn-1]
            if org._element.find(P+'timing') is not None:raise ValueError('Use in-place edit for animations')
            if name is None and org.shapes.title is not None:name=org.shapes.title.text
            if org.has_notes_slide:notes.append(org.notes_slide.notes_text_frame.text)
            pool={s.shape_id:s for s in org.shapes if s!=org.shapes.title and ph_type(s) not in FOOTER_TYPES}
            chosen=entry.get('ids',list(pool))
            if len(set(chosen))!=len(chosen) or set(chosen)-pool.keys():raise ValueError('Invalid selection')
            omitted.extend([[pn,k] for k in pool if k not in chosen])
            maxid=max([1]+[int(e.get('id')) for e in page._element.iter(P+'cNvPr')])
            ids={}
            for k in chosen:
                for e in pool[k]._element.iter(P+'cNvPr'):
                    maxid+=1
                    ids[e.get('id')]=maxid
            for k in chosen:
                shape=pool[k]
                x,y,sw,sh=box(shape)
                rect=[x*factor+(w-oldsize[0]*factor)/2,y*factor+(h-oldsize[1]*factor)/2,sw*factor,sh*factor]
                override=entry.get('boxes',{}).get(str(k))
                if override is not None:
                    rect=list(override)
                    if (shape.shape_type in (6,13)) and sw and sh:
                        f=min(rect[2]/sw,rect[3]/sh)
                        rect=[rect[0]+(rect[2]-f*sw)/2,rect[1]+(rect[3]-f*sh)/2,f*sw,f*sh]
                x,y,ww,hh=rect
                if min(ww,hh)<=0 or min(x,y)<-.001 or x+ww>w+.002 or y+hh>h+.002:raise ValueError('Shape outside target')
                take.add(org,shape,page,rect,ids)
                kept.append(dict(original=pn,shape=k,box=rect))
        if not name:raise ValueError('Each output page needs a title')
        fill_text(title,name,page,'title',warnings)
        for block in spec.get('add',[]):
            if 'rows' in block:
                from slides import _table
                coords=[Inches(i) for i in block['box']]
                _table(page,block['rows'],coords,block['box'][3],None,warnings)
                continue
            t=page.shapes.add_textbox(*[Inches(i) for i in block['box']])
            fill_text(t,block['text'],page,'body',warnings,size=block.get('pt',20))
        page.notes_slide.notes_text_frame.text=spec.get('notes','\n'.join(notes))
        add_footers(page,spec,no,warnings)
        pages.append(dict(page=no,title=name,retained=kept,omitted=omitted,warnings=warnings,reason=spec.get('change')))
    for sid in templates:
        doc.part.drop_rel(sid.rId)
        doc.slides._sldIdLst.remove(sid)
    tmp=tempfile.NamedTemporaryFile(dir=dst.parent,suffix='.pptx',delete=False)
    tmp.close()
    try:
        doc.save(tmp.name)
        verify=Presentation(tmp.name)
        if len(verify.slides)!=len(pages):raise ValueError('Page count changed')
        with zipfile.ZipFile(tmp.name) as archive:
            if archive.testzip() or len(set(archive.namelist()))!=len(archive.namelist()):raise ValueError('Damaged members')
            verify_relationships(archive)
        if dst.exists():raise ValueError('Target appeared during write')
        os.replace(tmp.name,dst)
    finally:Path(tmp.name).unlink(missing_ok=True)
    save_json(str(dst)+'.report.json',dict(source_sha256=sha(parent),template_sha256=sha(template),
              plan_sha256=sha(recipe),deck_sha256=sha(dst),pages=pages,status='pending_render_and_object_review'))
    print(json.dumps(dict(pages=len(pages),output=str(dst))))
if __name__=='__main__':build(*sys.argv[1:])
