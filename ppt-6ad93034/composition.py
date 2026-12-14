"""Search actual template geometry, style native charts, localize rendered regressions."""
from itertools import permutations
from functools import lru_cache
from pathlib import Path
import json,math,unicodedata
from pptx.util import Pt
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.chart import XL_LABEL_POSITION, XL_TICK_MARK
from PIL import ImageFont
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

@lru_cache(80)
def font(size):
    for face in ('calibri.ttf','Arial.ttf','DejaVuSans.ttf','LiberationSans-Regular.ttf'):
        try:return ImageFont.truetype(face,int(size*2))
        except OSError: pass
    return None

@lru_cache(16384)
def width(s,size):
    f=font(size)
    total=0
    latin=''
    for ch in str(s):
        if unicodedata.east_asian_width(ch) in ('F','W'):total+=size
        else:latin+=ch
    return total+(f.getlength(latin)/2 if f and hasattr(f,'getlength') else .55*size*len(latin))

def items(page):
    return ([dict(type='body',text=page['body'])] if page.get('body') else [])+page.get('visuals',[])

def cost(spec,bounds):
    x,y,w,h=bounds
    if min(w,h)<.5:return 1e6
    if spec['type']=='body':
        lines=spec['text'] if isinstance(spec['text'],list) else str(spec['text']).splitlines()
        need=sum(max(1,math.ceil(width(str(t),20)/max(1,w*72-25))) for t in lines)*28
        return 70*max(need/(h*72)-.85,0)+.12*abs(w-4.6)
    if spec['type']=='table':
        rows=spec['rows']
        return 12*max(0,len(rows)*.43-h)+6*max(0,len(rows[0])*1.1-w)-.22*w
    aspect=spec.get('aspect',1.55)
    need=1.6+len(spec.get('categories',[]))*.8
    return 3*abs(math.log(w/h/aspect))+4*max(0,need-w)-.36*w*h

def assign(objects,slots):
    seq=range(min(7,len(slots)))
    options=permutations(seq,len(objects)) if len(objects)<=4 else [tuple(range(len(objects)))]
    return min((sum(cost(o,slots[i])+.12*abs(i-j) for j,(o,i) in enumerate(zip(objects,ix))),ix) for ix in options)

def numerical(spec):
    if spec.get('type') in ('bar','line'):return True
    if spec.get('type')!='table':return False
    from evidence import numbers
    rows=spec.get('rows',[])[1:]
    return bool(rows) and any(all(len(numbers(str(v)))==1 for v in col) for col in list(zip(*rows))[1:])

def search_needed(page):
    return page.get('refit') or any(numerical(o) or o.get('type')=='image' for o in items(page))

def layout(deck,page,base):
    if not search_needed(page):return base
    from slides import usable,box,is_content,layouts,ph_type,TITLE_TYPES
    objs=items(page)
    if page.get('role') in ('cover','title') or 'layout_index' in page or not objs or len(objs)>4:return base
    observed=page.get('_sample_layouts',[])
    options=[]
    for i,lay in enumerate(layouts(deck)):
        slots=[box(p) for p in lay.placeholders if is_content(p) and usable(p) and ph_type(p)!=4]
        title=next((box(p) for p in lay.placeholders if usable(p) and ph_type(p) in TITLE_TYPES),None)
        if not title or len(slots)<len(objs):continue
        if any(s[1]<title[1]+title[3]-.08 for s in slots):continue
        penalty,order=assign(objs,slots)
        overflow=max(0,width(page['title'],30)/(72*title[2])-.95)
        options.append((penalty+20*overflow+6*(len(slots)-len(objs))-(2 if lay.name in observed else 0),i))
    if not options:return base
    _,idx=min(options)
    return idx,layouts(deck)[idx]

def order_slots(page,ordered):
    if not search_needed(page):return ordered
    from slides import box
    objs=items(page)
    if not objs or len(objs)>4 or 'slot_order' in page or page.get('role') in ('cover','title'): return ordered
    if len(objs)<=len(ordered):
        indices=assign(objs,[box(s) for s in ordered])[1]
        return [ordered[i] for i in indices]
    return ordered

def chart_style(chart,spec):
    traces=spec['series']
    plot=chart.plots[0]
    if spec['type']=='bar':
        plot.gap_width=75
        plot.vary_by_categories=False
    axis=chart.value_axis
    if spec['type']=='bar':
        numeric=[v for s in traces for v in s['values'] if isinstance(v,(int,float))]
        if numeric and min(numeric)>=0:axis.minimum_scale=0
        if numeric and max(numeric)<=0 and min(numeric)<0:axis.maximum_scale=0
        if numeric and min(numeric)==max(numeric)==0:axis.maximum_scale=1
    axis.major_tick_mark=XL_TICK_MARK.NONE
    axis.tick_labels.font.size=Pt(13)
    chart.category_axis.tick_labels.font.size=Pt(13)
    if axis.has_major_gridlines:
        line=axis.major_gridlines.format.line
        line.color.theme_color=MSO_THEME_COLOR.TEXT_1
        line.color.brightness=.82
        line.width=Pt(.65)
    if len(traces)==1:
        chart.has_title=False
        axis.has_title=True
        axis.axis_title.text_frame.text=traces[0]['name']
        axis.axis_title.text_frame.paragraphs[0].runs[0].font.size=Pt(14)
        if len(spec['categories'])<=7 and spec.get('value_labels',True) is not False:
            plot.has_data_labels=True
            lab=plot.data_labels
            lab.show_value=True
            lab.number_format=spec.get('value_labels') or traces[0].get('number_format') or 'General'
            lab.font.size=Pt(13)
            lab.font.bold=True
            if spec['type']=='bar':lab.position=XL_LABEL_POSITION.OUTSIDE_END
    if spec['type']=='bar' and len(traces)==1:
        focus=spec.get('focus')
        for category,point in zip(spec['categories'],chart.series[0].points):
            fill=point.format.fill
            fill.solid()
            fill.fore_color.theme_color=MSO_THEME_COLOR.ACCENT_1 if not focus or category==focus else MSO_THEME_COLOR.TEXT_1
            if focus and category!=focus:fill.fore_color.brightness=.32

def table_style(table):
    table.first_row=True
    table.horz_banding=True
    n=len(table.columns)
    widths=[max(width(row.cells[i].text,17) for row in table.rows) for i in range(n)]
    weights=[max(70,min(360,x+25)) for x in widths]
    span=sum(c.width for c in table.columns)
    for c,w in zip(table.columns,weights):c.width=int(span*w/sum(weights))
    for j,row in enumerate(table.rows):
        for k,cell in enumerate(row.cells):
            cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            for p in cell.text_frame.paragraphs:
                if k:p.alignment=PP_ALIGN.RIGHT
                if not j:
                    for r in p.runs:r.font.bold=True

def fit_feedback(pdf,plan,out):
    import pymupdf
    src=Path(plan)
    doc=json.loads(src.read_text('utf8'))
    expanded=src.with_suffix('.resolved.json')
    compare=doc
    if expanded.exists() and expanded.stat().st_mtime>=src.stat().st_mtime:
        possible=json.loads(expanded.read_text('utf8'))
        if len(possible['slides'])==len(doc['slides']):compare=possible
    findings=[]
    with pymupdf.open(pdf) as f:
        if len(f)!=len(doc['slides']):raise ValueError('Different page count')
        for i,(p,page) in enumerate(zip(f,doc['slides']),1):
            view=compare['slides'][i-1]
            seen=[]
            bad=set()
            for block in p.get_text('dict',flags=0)['blocks']:
                for line in block.get('lines',[]):
                    text=''.join(s['text'] for s in line['spans']).strip()
                    if not text:continue
                    rect=pymupdf.Rect(line['bbox'])
                    ratio=rect.y0/p.rect.height
                    if rect.x0<0 or rect.x1>p.rect.width+.2 or rect.y1>p.rect.height+.2:bad.add('outside')
                    if .18<ratio<.88 and min(s['size'] for s in line['spans'])<9:bad.add('tiny')
                    if any((rect & r).get_area()>.23*min(rect.get_area(),r.get_area()) for r in seen):bad.add('text_collision')
                    seen.append(rect)
            normalize=lambda x:''.join(str(x).split()).casefold()
            full=normalize(p.get_text())
            body=view.get('body',[])
            for line in [view['title']]+(body if isinstance(body,list) else [body]):
                if normalize(line) not in full:bad.add('missing_text')
            if bad:
                findings.append(dict(page=i,risks=sorted(bad)))
                page['refit']=True
    target=Path(out)
    if src.resolve()==target.resolve():raise ValueError('Keep original plan')
    target.write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(pages=findings,plan=str(target),action='Rebuild in a new path if a flagged slide is defective. Inspect before release.')))
if __name__=='__main__':
    import sys
    fit_feedback(*sys.argv[1:])
