"""Template-first PowerPoint refitting. All examples and content come from the caller.

inspect TEMPLATE.pptx REPORT.json; extract START.pptx PLAN.json
build PLAN.json OUT.pptx --template TEMPLATE.pptx; render OUT.pptx PREVIEW_DIR
"""

import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile
from lxml import etree
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from copy import deepcopy
import math
from unicodedata import east_asian_width
from pptx.chart.data import CategoryChartData
from pptx.util import Inches, Pt
import argparse
import shutil
import subprocess
import sys


EMU = 914400


TITLE_TYPES = {1, 3, 5}


CONTENT_TYPES = {2, 4, 6, 7, 8, 9, 11, 12, 17, 18}


FOOTER_TYPES = {13, 15, 16}


NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_json(path, data):
    dest = Path(path)
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def layouts(deck):
    result = []
    for master in deck.slide_masters:
        result.extend(master.slide_layouts)
    return result


def box(shape):
    try:
        coords = (shape.left, shape.top, shape.width, shape.height)
    except (AttributeError, KeyError, ValueError):
        return None
    if any(value is None for value in coords):
        return None
    return [round(value / EMU, 5) for value in coords]


def usable(shape):
    bounds = box(shape)
    return bounds is not None and min(bounds[2:]) > 0


def ph_type(shape):
    if shape.is_placeholder:
        return int(shape.placeholder_format.type)
    return None


def is_content(shape):
    return ph_type(shape) in CONTENT_TYPES


def xml_hash(element):
    return hashlib.sha256(etree.tostring(element)).hexdigest()


def theme_info(path):
    themes = []
    with ZipFile(path) as package:
        for part in sorted(package.namelist()):
            if not (part.startswith("ppt/theme/") and part.endswith(".xml")):
                continue
            raw = package.read(part)
            node = etree.fromstring(raw)
            fonts = {}
            for family in ("majorFont", "minorFont"):
                fonts[family] = [dict(font.attrib) for font in node.findall(".//a:" + family + "/*", NS)]
            palette = {etree.QName(color).localname: dict(color[0].attrib)
                       for color in node.findall(".//a:clrScheme/*", NS) if len(color)}
            themes.append(dict(part=part, fonts=fonts, colors=palette, sha256=hashlib.sha256(raw).hexdigest()))
    return themes


def inherited_shapes(shape, slide):
    lineage = [shape]
    if shape.is_placeholder:
        layout = slide.slide_layout
        slot = shape.placeholder_format.idx
        for layout_shape in layout.placeholders:
            if layout_shape.placeholder_format.idx == slot:
                lineage.append(layout_shape)
                break
        kind = ph_type(shape)
        compatible = TITLE_TYPES if kind in TITLE_TYPES else {kind}
        for master_shape in layout.slide_master.placeholders:
            if ph_type(master_shape) in compatible:
                lineage.append(master_shape)
                break
    return lineage


def text_size(shape, slide, role):
    selectors = (".//a:p/a:r/a:rPr/@sz | .//a:p/a:pPr/a:defRPr/@sz", ".//a:lvl1pPr/a:defRPr/@sz")
    for owner in inherited_shapes(shape, slide):
        for query in selectors:
            matches = owner._element.xpath(query)
            if matches:
                return int(matches[0]) / 100
    heading = role == "title"
    family = "titleStyle" if heading else "bodyStyle"
    xml = slide.slide_layout.slide_master._element
    inherited = xml.xpath(".//p:" + family + "/a:lvl1pPr/a:defRPr/@sz")
    if inherited:
        return int(inherited[0]) / 100
    return 28 if heading else 20


def _describe_layout(index, layout):
    slots = []
    for shape in layout.placeholders:
        p = shape.placeholder_format
        slots.append(dict(idx=p.idx, name=shape.name, type=str(p.type), box=box(shape),
                          text_style_xml=etree.tostring(shape._element).decode()))
    return dict(index=index, name=layout.name, part=str(layout.part.partname),
                master=str(layout.slide_master.part.partname), sha256=xml_hash(layout._element), placeholders=slots)


def inspect(path, out):
    deck = Presentation(path)
    report = dict(source_sha256=digest(path), slide_size_inches=[deck.slide_width / EMU, deck.slide_height / EMU],
                  themes=theme_info(path), masters=[], layouts=[], slides=[])
    for master in deck.slide_masters:
        report["masters"].append(dict(part=str(master.part.partname), sha256=xml_hash(master._element)))
    report["layouts"] = [_describe_layout(i, layout) for i, layout in enumerate(layouts(deck))]
    report["unresolved_geometry"] = [
        dict(layout_index=layout["index"], idx=p["idx"], name=p["name"])
        for layout in report["layouts"] for p in layout["placeholders"] if p["box"] is None
    ]
    for i, slide in enumerate(deck.slides, start=1):
        shapes = [dict(index=n, name=shape.name, box=box(shape), text=shape.text if shape.has_text_frame else "",
                       type=str(shape.shape_type)) for n, shape in enumerate(slide.shapes)]
        artwork = [shape.name for shape in slide.shapes if not shape.is_placeholder]
        report["slides"].append(dict(page=i, layout=slide.slide_layout.name, local_artwork=artwork, shapes=shapes))
    save_json(out, report)
    print(json.dumps(dict(status="inspected", layouts=len(report["layouts"]), slides=len(deck.slides))))


class _SourcePage:
    def __init__(self, slide, page_number, assets, plan_dir):
        self.assets = assets
        self.plan_dir = plan_dir
        self.number = page_number
        self.title = slide.shapes.title
        self.page = dict(source_page=page_number, role="cover" if page_number == 1 else "body",
                         title=self.title.text if self.title is not None else "", body=[], visuals=[],
                         evidence=[], uncertainty=[])
        if slide.has_notes_slide:
            self.page["notes"] = slide.notes_slide.notes_text_frame.text
        self.collect(slide.shapes)

    def warn(self, message):
        self.page["uncertainty"].append(message)

    def table(self, shape):
        rows = shape.table.rows
        self.page["visuals"].append(dict(type="table", rows=[[cell.text for cell in row.cells] for row in rows],
                                         source_object=shape.name))
        if any(cell.is_merge_origin or cell.is_spanned for row in rows for cell in row.cells):
            self.warn(f"Merged cells in {shape.name}: preserve their structure with a native editor.")

    def chart(self, shape):
        chart = shape.chart
        if chart._chartSpace.xpath(".//c:errBars"):
            self.warn(f"Error bars in {shape.name}: preserve the original native chart and its uncertainty.")
            return
        kinds = {XL_CHART_TYPE.COLUMN_CLUSTERED: "bar", XL_CHART_TYPE.LINE: "line",
                 XL_CHART_TYPE.LINE_MARKERS: "line"}
        if chart.chart_type not in kinds:
            self.warn(f"Unsupported native chart {shape.name}: retain and refit with a native editor.")
            return
        self.page["visuals"].append(dict(type=kinds[chart.chart_type],
                                         categories=[item.label for item in chart.plots[0].categories],
                                         series=[dict(name=s.name, values=list(s.values)) for s in chart.series],
                                         source_object=shape.name))

    def picture(self, shape):
        bitmap = shape.image
        asset = self.assets / f"p{self.number}-shape{shape.shape_id}.{bitmap.ext}"
        asset.write_bytes(bitmap.blob)
        crop = [getattr(shape, "crop_" + side) for side in ("left", "top", "right", "bottom")]
        self.page["visuals"].append(dict(type="image", path=os.path.relpath(asset, self.plan_dir),
                                         source_object=shape.name, source_crop=crop))
        if any(crop):
            self.warn(f"Cropped image {shape.name}: review intended source panel bounds before placing the full image.")

    def collect(self, shapes):
        for obj in shapes:
            if obj == self.title or ph_type(obj) in FOOTER_TYPES:
                continue
            if obj.shape_type == 6:
                self.warn(f"Grouped geometry {obj.name}: preserve with a native editor if scientifically meaningful.")
                self.collect(obj.shapes)
            elif obj.has_table:
                self.table(obj)
            elif obj.has_chart:
                self.chart(obj)
            elif obj.shape_type == 13:
                self.picture(obj)
            elif obj.has_text_frame:
                self.page["body"].extend(p.text for p in obj.text_frame.paragraphs if p.text)
                if not obj.is_placeholder:
                    self.warn(f"Text geometry {obj.name}: confirm its reading order and meaning.")
            else:
                self.warn(f"Native object {obj.name}: inspect and preserve if meaningful.")


def extract(path, out):
    deck = Presentation(path)
    dest = Path(out)
    directory = dest.parent / (dest.stem + "-assets")
    directory.mkdir(parents=True, exist_ok=True)
    plan = dict(source_deck=os.path.relpath(Path(path).resolve(), dest.parent.resolve()),
                source_sha256=digest(path), required_slides=len(deck.slides), slides=[])
    for number, slide in enumerate(deck.slides, 1):
        plan["slides"].append(_SourcePage(slide, number, directory, dest.parent).page)
    save_json(dest, plan)
    print(json.dumps(dict(status="extracted_for_review", slides=len(deck.slides), plan=str(dest))))


def _visual_list(page):
    legacy = [page["visual"]] if page.get("visual") else []
    return page.get("visuals", legacy)


def _score_layout(layout, required, on_cover):
    slots = [slot for slot in layout.placeholders if usable(slot)]
    capacity = sum(map(is_content, slots))
    kinds = {ph_type(slot) for slot in slots}
    title_bonus = 5 if kinds.intersection(TITLE_TYPES) else 0
    subtitle_bonus = (30 if on_cover else -30) if 4 in kinds else 0
    shortage = required - capacity
    feasibility = -12 * shortage if shortage > 0 else 12
    return title_bonus + subtitle_bonus + feasibility - abs(capacity - max(required, 1))


def choose_layout(deck, page):
    choices = layouts(deck)
    if "layout_index" in page:
        selection = int(page["layout_index"])
        if not 0 <= selection < len(choices):
            raise ValueError("layout_index is out of range")
    else:
        n_items = bool(page.get("body")) + len(_visual_list(page))
        cover = page.get("role") in ("cover", "title")
        selection = max(range(len(choices)), key=lambda i: _score_layout(choices[i], n_items, cover))
    from composition import layout
    return layout(deck,page,(selection,choices[selection]))


def fits(text, shape, size):
    frame = shape.text_frame
    width_pt = (shape.width - frame.margin_left - frame.margin_right) / 12700
    height_pt = (shape.height - frame.margin_top - frame.margin_bottom) / 12700
    total = 0
    for line in str(text).split("\n"):
        units = sum(1 if east_asian_width(letter) in {"W", "F"} else 0.53 for letter in line)
        total += max(1, math.ceil(units * size / max(width_pt, 1)))
    return total * size * 1.25 <= height_pt


def _format_prototypes(shape, slide):
    paragraph_style = run_style = None
    for ancestor in inherited_shapes(shape, slide):
        if ancestor.has_text_frame:
            paragraph = ancestor.text_frame.paragraphs[0]
            if paragraph_style is None:
                paragraph_style = deepcopy(paragraph._p.pPr)
            if run_style is None and paragraph.runs:
                run_style = deepcopy(paragraph.runs[0]._r.rPr)
    return paragraph_style, run_style


def fill_text(shape, text, slide, role, warnings, size=None):
    paragraph_style, run_style = _format_prototypes(shape, slide)
    initial_size = size or text_size(shape, slide, role)
    lower_bound = min(initial_size, 18 if role == "title" else 16)
    current = initial_size
    while not fits(text, shape, current):
        if current <= lower_bound:
            warnings.append(f"{shape.name}: text may overflow; shorten wording or choose a larger slot, then render.")
            break
        current -= 1

    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    for index, value in enumerate(str(text).split("\n")):
        paragraph = frame.add_paragraph() if index else frame.paragraphs[0]
        if paragraph_style is not None:
            previous = paragraph._p.pPr
            if previous is not None:
                paragraph._p.remove(previous)
            paragraph._p.insert(0, deepcopy(paragraph_style))
        run = paragraph.add_run()
        run.text = value
        if run_style is not None:
            run._r.insert(0, deepcopy(run_style))
        if current != initial_size or size is not None:
            run.font.size = Pt(current)
    return dict(template_size_pt=initial_size, used_size_pt=current, box=box(shape))


def _inches(values):
    return tuple(map(Inches, values))


def add_text(slide, bounds, text, role, warnings, donor=None, size=None):
    textbox = slide.shapes.add_textbox(*_inches(bounds))
    if donor is not None and donor.has_text_frame:
        textbox._element.replace(textbox.text_frame._txBody, deepcopy(donor.text_frame._txBody))
    fill_text(textbox, text, slide, role, warnings, size)
    return textbox


def content_slots(slide, page, W, H, warnings):
    ordered = sorted((s for s in slide.placeholders if is_content(s) and usable(s)),
                     key=lambda item: (item.left, item.top))
    required = bool(page.get("body")) + len(page.get("visuals", []))
    from composition import order_slots
    ordered=order_slots(page,ordered)
    if required <= len(ordered):
        if page.get("role") in ("cover", "title"):
            ordered.sort(key=lambda item: ph_type(item) != 4)
        return [(box(item), item) for item in ordered[:required]]

    donor = ordered[0] if ordered else None
    if ordered:
        x, y, width, height = box(max(ordered, key=lambda item: item.height * item.width))
    else:
        bottom_edges = (item.top + item.height for item in slide.placeholders
                        if ph_type(item) in TITLE_TYPES and usable(item))
        y = max(bottom_edges, default=int(H * .15 * EMU)) / EMU + H * .03
        x, width, height = W * .06, W * .88, H * .90 - y
        warnings.append("Layout has no content slot; derived a fallback inside the title/footer margins.")
    if width <= 0 or height <= 0:
        raise ValueError("Template has no usable content area")

    ncols = min(2, required)
    nrows = math.ceil(required / ncols)
    gutter = min(W, H) * .025
    cell_w = (width - gutter * (ncols - 1)) / ncols
    cell_h = (height - gutter * (nrows - 1)) / nrows
    result = []
    for position in range(required):
        row, col = divmod(position, ncols)
        bounds = [x + col * (cell_w + gutter), y + row * (cell_h + gutter), cell_w, cell_h]
        result.append((bounds, donor))
    return result


def _picture(shapes, filename, rect):
    from PIL import Image

    with Image.open(filename) as raster:
        aspect = raster.width / raster.height
    x, y, width, height = rect
    draw_w, draw_h = min(width, height * aspect), min(height, width / aspect)
    fitted = (x + (width - draw_w) / 2, y + (height - draw_h) / 2, draw_w, draw_h)
    return shapes.add_picture(str(filename), *_inches(fitted))


def _table(slide, rows, coords, height, donor, warnings):
    if not rows or len(set(map(len, rows))) != 1:
        raise ValueError("Table rows must be nonempty and rectangular")
    nrows = len(rows)
    item = slide.shapes.add_table(nrows, len(rows[0]), *coords)
    font_pt = 18 if donor is None else min(20, text_size(donor, slide, "body"))
    if height * 72 / nrows < font_pt * 1.6:
        warnings.append("Table rows are too short for the template typography; enlarge the slot or simplify the table.")
    for row_index, row in enumerate(rows):
        for col_index, label in enumerate(row):
            cell = item.table.cell(row_index, col_index)
            cell.text = str(label)
            for p in cell.text_frame.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(font_pt)
    if nrows * .28 > height:
        warnings.append("Table is dense for its template slot; split or shorten it and inspect the render.")
    from composition import table_style
    from composition import numerical
    if numerical({"type":"table","rows":rows}): table_style(item.table)
    return item


def _chart(slide, spec, coords):
    workbook = CategoryChartData()
    labels = spec["categories"]
    workbook.categories = labels
    traces = spec["series"]
    for trace in traces:
        values = trace["values"]
        if len(values) != len(labels):
            raise ValueError("Chart categories and values differ in length")
        workbook.add_series(trace["name"], values, number_format=trace.get("number_format"))
    chart_type = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS}
    chart_frame = slide.shapes.add_chart(chart_type[spec["type"]], *coords, workbook)
    chart_frame.chart.has_legend = len(traces) > 1
    from composition import chart_style
    chart_style(chart_frame.chart,spec)
    return chart_frame


def add_visual(slide, visual, base, bounds, donor, warnings):
    label = str(visual.get("caption", ""))
    if visual.get("series") and len(visual["series"])==1 and label==visual["series"][0]["name"]:label=""
    x, y, width, height = list(visual.get("box", bounds))
    label_space = min(.45, height * .16) if label else 0
    draw_h = height - label_space
    if min(width, draw_h) <= 0:
        raise ValueError("Visual slot must have positive width and height")
    rect = (x, y, width, draw_h)
    coords = _inches(rect)
    kind = visual["type"]
    if kind == "table":
        item = _table(slide, visual["rows"], coords, draw_h, donor, warnings)
    elif kind in ("bar", "line"):
        item = _chart(slide, visual, coords)
    elif kind == "image":
        item = _picture(slide.shapes, (base / visual["path"]).resolve(), rect)
    else:
        raise ValueError("Unsupported visual type; preserve the original with a native editor: " + kind)
    if label:
        caption_rect = (x, y + draw_h + .02, width, max(.15, label_space - .02))
        add_text(slide, caption_rect, label, "body", warnings, donor, 11)
    return item


def add_footers(slide, page, number, warnings=None):
    installed = set(map(ph_type, slide.placeholders))
    layout = slide.slide_layout
    for owner in (layout, layout.slide_master):
        for sample in owner.placeholders:
            kind = ph_type(sample)
            if kind in installed or kind not in FOOTER_TYPES or not sample.has_text_frame or not sample.text.strip():
                continue
            if not usable(sample):
                if warnings is not None:
                    warnings.append(f"{sample.name}: footer geometry unavailable on {owner.part.partname}; check template.")
                continue
            element = deepcopy(sample._element)
            for properties in element.xpath(".//p:cNvPr"):
                properties.set("id", str(slide.shapes._next_shape_id))
            slide.shapes._spTree.insert_element_before(element, "p:extLst")
            if kind == 13:
                for node in element.xpath(".//a:t"):
                    node.text = str(number)
            if kind == 15 and page.get("footer") is not None:
                for i, node in enumerate(element.xpath(".//a:t")):
                    node.text = "" if i else str(page["footer"])
            installed.add(kind)


def _check_source(plan, folder, report):
    if not plan.get("source_deck"):
        return
    filename = (folder / plan["source_deck"]).resolve()
    checksum = digest(filename)
    if plan.get("source_sha256") and checksum != plan["source_sha256"]:
        raise ValueError("Source deck changed since extraction")
    count = len(Presentation(filename).slides)
    pages = plan["slides"]
    if not all("source_page" in entry for entry in pages):
        raise ValueError("Every adapted page needs source_page")
    mapping = [entry["source_page"] for entry in pages]
    if any(not isinstance(i, int) or i < 1 or i > count for i in mapping):
        raise ValueError("source_page is outside the original deck")
    report.update(source_sha256=checksum, source_pages=count,
                  unmapped_source_pages=sorted(set(range(1, count + 1)).difference(mapping)))


def _body(slide, body, slot, warnings, page_math=False):
    bounds, donor = slot
    value = "\n".join(map(str, body)) if isinstance(body, list) else str(body)
    if page_math and donor is not None and box(donor)==bounds:
        from composition import width
        cap=text_size(donor,slide,'body')
        pt=max(16,min(cap,int((bounds[2]*72-32)*20/max(1,max(width(t,20) for t in value.splitlines())))))
        return donor,fill_text(donor,value,slide,'body',warnings,pt)
    if donor is not None and box(donor) == bounds:
        return donor, fill_text(donor, value, slide, "body", warnings)
    item = add_text(slide, bounds, value, "body", warnings, donor)
    return item, dict(box=bounds, template_size_pt=text_size(item, slide, "body"))


def _speaker_notes(slide, page, evidence):
    blocks = [str(page.get("notes", ""))]
    if evidence:
        blocks.append("Sources: " + "; ".join(map(str, evidence)))
    if page.get("transition"):
        blocks.append("Transition: " + str(page["transition"]))
    slide.notes_slide.notes_text_frame.text = "\n".join(filter(None, blocks))


def _make_page(deck, page, number, folder, dimensions):
    width, height = dimensions
    page = dict(page)
    page["visuals"] = _visual_list(page)
    index, layout = choose_layout(deck, page)
    slide = deck.slides.add_slide(layout)
    issues = list(page.get("uncertainty", []))

    title = next((ph for ph in slide.placeholders if ph_type(ph) in TITLE_TYPES and usable(ph)), None)
    if title is None:
        title = slide.shapes.add_textbox(*_inches((width * .06, height * .04, width * .88, height * .12)))
    if page.get("refit"):
        for obj in slide.placeholders:
            if obj.has_text_frame:
                obj.text_frame.margin_left=obj.text_frame.margin_right=Inches(.05)
    heading_style = fill_text(title, page["title"], slide, "title", issues, 24 if page.get("refit") else None)
    slots = iter(content_slots(slide, page, width, height, issues))
    kept = []
    body_style = None
    if page.get("body") and page.get("refit"):
        bounds,donor=next(slots)
        body=page["body"]
        val=body if isinstance(body,str) else "\n".join(map(str,body))
        item=add_text(slide,bounds,val,"body",issues,donor,17)
        kept.append(item)
    elif page.get("body"):
        item, body_style = _body(slide, page["body"], next(slots), issues, bool(page.get("compare")))
        kept.append(item)
    for visual in page["visuals"]:
        bounds, prototype = next(slots)
        if page.get('compare') and 'focus' not in visual:visual['focus']=page['compare']['target']
        kept.append(add_visual(slide, visual, folder, bounds, prototype, issues))
    for shape in list(slide.placeholders):
        if is_content(shape) and shape not in kept:
            shape._element.getparent().remove(shape._element)
    add_footers(slide, page, number, issues)
    evidence = page.get("evidence", [])
    _speaker_notes(slide, page, evidence)
    for item in slide.shapes:
        if box(item) is None:
            issues.append(f"{item.name}: geometry unresolved; inspect its rendered position")
        elif (item.left < 0 or item.top < 0 or item.left + item.width > deck.slide_width + 1000
                or item.top + item.height > deck.slide_height + 1000):
            issues.append(f"{item.name}: outside page bounds")
    master = layout.slide_master
    visuals_record = [{key: val for key, val in spec.items() if key != "series"} for spec in page["visuals"]]
    return dict(page=number, source_page=page.get("source_page"), role=page.get("role"),
                title=page["title"], layout_index=index, layout=layout.name,
                layout_part=str(layout.part.partname), layout_sha256=xml_hash(layout._element),
                master_part=str(master.part.partname), master_sha256=xml_hash(master._element),
                title_style=heading_style, body_style=body_style, evidence=evidence,
                visuals=visuals_record, seconds=page.get("seconds"), warnings=issues)


def build(plan_file, target, template, index=None):
    plan_path = Path(plan_file)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if index:
        from structured import resolve
        from evidence import write
        from reason import apply
        plan = apply(resolve(plan, index))
        plan_path = plan_path.with_suffix(".resolved.json")
        write(plan_path, plan)
        print(json.dumps({"use_for_check": str(plan_path)}))
    entries = plan["slides"]
    required = plan.get("required_slides")
    if not entries or (required is not None and required != len(entries)):
        raise ValueError("Slide count differs from required_slides or is empty")
    presentation = Presentation(template)
    dimensions = [presentation.slide_width / EMU, presentation.slide_height / EMU]
    slide_ids = presentation.slides._sldIdLst
    example_ids = list(slide_ids)
    report = dict(plan_sha256=digest(plan_path), template_sha256=digest(template),
                  source_sha256=plan.get("source_sha256"), slide_size_inches=dimensions,
                  themes=theme_info(template), pages=[], status="built_pending_render_review")
    _check_source(plan, plan_path.parent, report)
    observed=[sl.slide_layout.name for sl in presentation.slides]
    for number, spec in enumerate(entries, 1):
        spec=dict(spec,_sample_layouts=observed)
        report["pages"].append(_make_page(presentation, spec, number, plan_path.parent, dimensions))
    for old in example_ids:
        presentation.part.drop_rel(old.rId)
        slide_ids.remove(old)
    out = Path(target)
    out.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(out)
    total = sum(len(page["warnings"]) for page in report["pages"])
    report.update(deck_sha256=digest(out), warning_count=total)
    save_json(f"{out}.report.json", report)
    print(json.dumps(dict(status=report["status"], slides=len(entries), warnings=total, output=str(out))))


def _convert(source, pdf, timeout=120):
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if office:
        profile = (pdf.parent / ".lo-profile").as_uri()
        args = [office, "-env:UserInstallation=" + profile, "--headless", "--convert-to",
                "pdf", "--outdir", str(pdf.parent), str(source)]
        return "LibreOffice", subprocess.run(args, timeout=timeout, capture_output=True, text=True)
    if sys.platform != "win32":
        raise RuntimeError("No Office PDF renderer available; preserve PPTX and report partial output.")
    # TimeoutExpired includes argv in the persisted error. Preserve the command's
    # one-line representation, including the PowerShell source positions.
    open_args = ",".join(("$env:SLIDE_SOURCE", "$true", "$false", "$false"))
    actions = ["$app=New-Object -ComObject PowerPoint.Application",
               f"$deck=$app.Presentations.Open({open_args})", "$deck.SaveAs($env:SLIDE_PDF,32)"]
    cleanup = ["if ($deck) {$deck.Close()}"]
    automation = "; ".join(("$app=$null", "$deck=$null",
                            "try {" + "; ".join(actions) + "} finally {" + "; ".join(cleanup) + "}"))
    env = {**os.environ, "SLIDE_SOURCE": str(source), "SLIDE_PDF": str(pdf)}
    command = ["powershell", "-NoProfile", "-Command", automation]
    return "PowerPoint", subprocess.run(command, env=env, timeout=timeout, capture_output=True, text=True)


def render(presentation, destination, timeout=120):
    directory = Path(destination).resolve()
    directory.mkdir(exist_ok=True, parents=True)
    source = Path(presentation).resolve()
    pdf = directory / (source.stem + ".pdf")
    record = dict(presentation_sha256=digest(source), status="failed", pdf=None, pngs=[], artifact_sha256={})
    result_path = directory / "render-report.json"
    try:
        if pdf.exists():
            pdf.unlink()
        for image in directory.glob("slide-[0-9][0-9]*.png"):
            image.unlink()
        engine, execution = _convert(source, pdf, timeout=max(1, min(timeout, 120)))
        record["renderer"] = engine
        if execution.returncode or not pdf.is_file() or pdf.stat().st_size == 0:
            raise RuntimeError("PDF export failed: " + (execution.stderr or execution.stdout)[-1200:])
        record["pdf"] = str(pdf)
        record["artifact_sha256"][pdf.name] = digest(pdf)
        try:
            import pymupdf
        except ImportError:
            record.update(status="pdf_created_png_unavailable",
                          uncertainty="Install PyMuPDF for page count and PNG inspection.")
        else:
            with pymupdf.open(pdf) as document:
                if len(document) != len(Presentation(source).slides):
                    raise RuntimeError("PDF page count differs from editable deck")
                for i, page in enumerate(document, 1):
                    output = directory / f"slide-{i:02}.png"
                    page.get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4), alpha=False).save(output)
                    record["pngs"].append(str(output))
                    record["artifact_sha256"][output.name] = digest(output)
            record["status"] = "rendered_pending_visual_review"
    except Exception as failure:
        record["error"] = str(failure)
        save_json(result_path, record)
        raise
    save_json(result_path, record)
    print(json.dumps(record))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = {"inspect": inspect, "extract": extract, "build": build, "render": render}
    modes = cli.add_subparsers(required=True, dest="mode")
    for name in commands:
        sub = modes.add_parser(name)
        sub.add_argument("source")
        sub.add_argument("target")
        if name == "build":
            sub.add_argument("--template", required=True)
            sub.add_argument("--index", help="Expand JSON evidence and material selections before building")
        if name == "render":
            sub.add_argument("--timeout", type=int, default=120, help="maximum seconds for Office export (1–120)")
    args = vars(cli.parse_args())
    action = commands[args.pop("mode")]
    source, target = args.pop("source"), args.pop("target")
    action(source, target, **args)


if __name__ == "__main__":
    main()
