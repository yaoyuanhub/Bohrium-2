from core import *

def edit(src,plan,out,audit):
    from lxml import etree as xml
    need(src.resolve()!=out.resolve() and not (out.exists() and out.samefile(src)),'same path')
    tree=xml.parse(str(src),xml.XMLParser(remove_blank_text=False,resolve_entities=False,no_network=True))
    doc=load(plan);log=[];locks={}
    fields='x y transform fill stroke stroke-width d style width height'.split()
    def fingerprint(e):return digest(xml.tostring(e,method='c14n',with_comments=True))
    if audit:
        fields+='stroke-dasharray marker-start marker-end points cx cy x1 y1 x2 y2'.split()
        ids=index(tree.getroot())
        locks={k:fingerprint(ids[k]) for k in doc.get('protected',[])}
    for op in (doc['edits'] if audit else doc):
        k=op['id']
        if audit:
            el=ids[k]
            for f in ['source','reason']:need(op.get(f,'').strip(),k+' '+f)
        else:
            items=tree.xpath('//*[@id=$key]',key=k);need(len(items)==1,'ID '+k);el=items[0]
        def set_attr(f,old,new):
            need(el.get(f)==old,k+' old '+f);el.set(f,new)
        if audit and 'bar' in op:
            need(tag(el)=='rect','not rect '+k)
            bar=op['bar'];(v0,y0),(v1,y1)=bar['ticks'];v,b=bar['value'],bar['baseline']
            need(v0!=v1 and y0!=y1 and all(map(math.isfinite,[v0,v1,y0,y1,v,b])),'bad ticks '+k)
            def scale(x):return y0+(x-v0)*(y1-y0)/(v1-v0)
            a,z=scale(v),scale(b)
            need(all(map(math.isfinite,[a,z,abs(a-z)])),'bar overflow '+k)
            for f,value in [('y',min(a,z)),('height',abs(a-z))]:set_attr(f,op['old'][f],format(value,'.10g'))
        else:
            f=op['field'];new=op['new']
            if f=='text':
                need(not len(el) and el.text==op['old'] and isinstance(new,str),'leaf text mismatch '+k);el.text=new
            else:
                need(f in fields,'field '+f)
                if f.startswith('marker-') and new!='none':
                    match=re.fullmatch(r'url\(#([^\s()]+)\)',new)
                    need(match and match[1] in ids and tag(ids[match[1]])=='marker','marker '+new)
                set_attr(f,op.get('old') if audit else op['old'],new)
        if audit:log.append(dict(op,after=fingerprint(el)))
    for k,h in locks.items():need(fingerprint(ids[k])==h,'protected '+k)
    tree.write(str(out),encoding='UTF-8',xml_declaration=True)
    if audit:dump(out.with_suffix('.edit-log.json'),dict(source_sha256=digest(src.read_bytes()),edits=log,protected=locks))
def patch(src,plan,out):edit(src,plan,out,True)
def simple(src,plan,out):edit(src,plan,out,False)

