"""Insert new native pages while keeping existing package parts byte-for-byte."""
import io
from zipfile import ZipFile, ZIP_DEFLATED
from pptx import Presentation
from lxml import etree as ET

import slides
import native_edit
from transfer import verify_relationships
from workflow import sha, write_json

CHANGED={'[Content_Types].xml','ppt/presentation.xml','ppt/_rels/presentation.xml.rels'}


def insert(source, plan, order, target):
    doc=Presentation(source)
    size=len(doc.slides)
    with ZipFile(source) as old:
        parents=native_edit.Package(old,b'').pages
        if parents!=[f'ppt/slides/slide{k+1}.xml' for k in range(size)]:
            raise ValueError('Nonsequential source parts. Use explicit native insertion.')
        if any(n.lower().startswith('_xmlsignatures/') for n in old.namelist()):
            raise ValueError('Preserve signed source. Do not modify.')
        dims=[doc.slide_width/slides.EMU,doc.slide_height/slides.EMU]
        ids=doc.slides._sldIdLst
        original=list(ids)
        chosen=[]
        reports=[]
        for i,(page,k) in enumerate(zip(plan['slides'],order),1):
            if k:
                chosen.append(original[k-1])
            else:
                reports.append(slides._make_page(doc,page,i,target.parent,dims))
                chosen.append(ids[-1])
        for child in list(ids):
            ids.remove(child)
        for child in chosen:
            ids.append(child)
        stream=io.BytesIO()
        doc.save(stream)
        with ZipFile(stream) as new:
            package=native_edit.Package(new,b'')
            if any(k and package.pages[i]!=parents[k-1] for i,k in enumerate(order)):
                raise ValueError('Existing page relationships changed.')
            if any(not k and package.pages[i] in old.namelist() for i,k in enumerate(order)):
                raise ValueError('New page would overwrite an old part.')
            # Do not allow serializer cleanup to drop original media types or presentation relationships.
            for path,key in [('[Content_Types].xml',('PartName','Extension')),('ppt/_rels/presentation.xml.rels',('Id',))]:
                def records(z):
                    parser=ET.XMLParser(resolve_entities=False,no_network=True)
                    return {tuple(n.get(k) for k in key):dict(n.attrib) for n in ET.fromstring(z.read(path),parser)}
                src,gen=records(old),records(new)
                if any(gen.get(k)!=v for k,v in src.items()):
                    raise ValueError('Cannot preserve all original relations or types.')
            with ZipFile(target,'w',compression=ZIP_DEFLATED) as out:
                for n in old.namelist():
                    out.writestr(n,new.read(n) if n in CHANGED else old.read(n))
                for n in sorted(set(new.namelist())-set(old.namelist())):
                    out.writestr(n,new.read(n))
        with ZipFile(target) as out:
            verify_relationships(out)
            protected=set(old.namelist())-CHANGED
            if out.testzip() or any(old.read(k)!=out.read(k) for k in protected):
                raise ValueError('An original object changed. Stop before publishing.')
    write_json(target.with_suffix('.pptx.report.json'),dict(source_sha256=sha(source),deck_sha256=sha(target),
               order=order,insertions=reports,unchanged_parts=len(protected)))

