"""Build a standalone editable fallback via the Open XML package format."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as XML
from zipfile import ZIP_DEFLATED, ZipFile

from common import EMU, DRAWING, PRESENTATION, RELATIONSHIPS

PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
NS = dict(a=DRAWING, p=PRESENTATION, r=RELATIONSHIPS)
for prefix, uri in NS.items():
    XML.register_namespace(prefix, uri)


def q(name):
    prefix, local = name.split(":")
    return f"{{{NS[prefix]}}}{local}"


def create(element_name, **attributes):
    return XML.Element(q(element_name), {q(k) if ":" in k else k: str(v) for k, v in attributes.items()})


def sub(parent, element_name, **attributes):
    node = create(element_name, **attributes)
    parent.append(node)
    return node


def transform(parent, name, box):
    x, y, w, h = (int(value * EMU) for value in box)
    af = sub(parent, name)
    sub(af, "a:off", x=x, y=y)
    sub(af, "a:ext", cx=w, cy=h)
    return af


def cloud(root, name=None, group=False):
    c = sub(root, "p:cSld", **({"name": name} if name else {}))
    tree = sub(c, "p:spTree")
    props = sub(tree, "p:nvGrpSpPr")
    sub(props, "p:cNvPr", id=1, name="")
    sub(props, "p:cNvGrpSpPr")
    sub(props, "p:nvPr")
    gp = sub(tree, "p:grpSpPr")
    if group:
        dim = transform(gp, "a:xfrm", (0, 0, 0, 0))
        sub(dim, "a:chOff", x=0, y=0)
        sub(dim, "a:chExt", cx=0, cy=0)
    return tree


def rect(parent, box):
    sp = sub(parent, "p:spPr")
    transform(sp, "a:xfrm", box)
    sub(sub(sp, "a:prstGeom", prst="rect"), "a:avLst")


def nv(parent, group, prop, name, **attrs):
    props = sub(parent, group)
    sub(props, "p:cNvPr", id=0, name=name)
    sub(props, prop, **attrs)
    return sub(props, "p:nvPr")


def paragraph(host, text, size, fonts, *, color="1A1A1A", bold=False, italic=False,
              bullet=False, align="l", spacing=6):
    para = sub(host, "a:p")
    p_props = sub(para, "a:pPr", algn=align)
    sub(sub(p_props, "a:spcAft"), "a:spcPts", val=spacing * 100)
    if bullet:
        sub(p_props, "a:buChar", char="•")
    else:
        sub(p_props, "a:buNone")
    if not text:
        sub(para, "a:endParaRPr")
        return
    detail = dict(lang="zh-CN", altLang="en-US", sz=int(size * 100), dirty=0)
    if bold:
        detail["b"] = 1
    if italic:
        detail["i"] = 1
    run = sub(para, "a:r")
    prop = sub(run, "a:rPr", **detail)
    sub(sub(prop, "a:solidFill"), "a:srgbClr", val=color)
    sub(prop, "a:latin", typeface=fonts[0])
    sub(prop, "a:ea", typeface=fonts[1])
    sub(run, "a:t").text = str(text)


def textbox(host, name, box, wrap="square", anchor="t"):
    shape = sub(host, "p:sp")
    nv(shape, "p:nvSpPr", "p:cNvSpPr", name, txBox=1)
    rect(shape, box)
    text = sub(shape, "p:txBody")
    props = sub(text, "a:bodyPr", wrap=wrap, lIns=36000, tIns=18000, rIns=36000, bIns=18000, anchor=anchor)
    sub(props, "a:noAutofit")
    sub(text, "a:lstStyle")
    return text


def image_dimensions(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) >= 24:
        return tuple(int.from_bytes(raw[i:i + 4], "big") for i in (16, 20))
    cursor = 2
    try:
        while cursor + 3 < len(raw):
            if raw[cursor] != 255:
                cursor += 1
                continue
            marker = raw[cursor + 1]
            if 0xC0 <= marker <= 0xC3:
                return tuple(int.from_bytes(raw[cursor + i:cursor + i + 2], "big") for i in (7, 5))
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                cursor += 2
            else:
                cursor += 2 + int.from_bytes(raw[cursor + 2:cursor + 4], "big")
    except IndexError:
        pass
    return 1600, 1200


def picture(tree, data, bounds, link, vertically_centered):
    x, y, w, h = bounds
    a, b = (size / 96.0 for size in image_dimensions(data))
    if a > 0 and b > 0:
        factor = min(w / a, h / b)
        w1, h1 = a * factor, b * factor
    else:
        w1, h1 = w, h
    shape = sub(tree, "p:pic")
    nv(shape, "p:nvPicPr", "p:cNvPicPr", "figure")
    fill = sub(shape, "p:blipFill")
    sub(fill, "a:blip", **{"r:embed": link})
    sub(sub(fill, "a:stretch"), "a:fillRect")
    top = y + (h - h1) / 2 if vertically_centered else y
    rect(shape, (x + (w - w1) / 2, top, w1, h1))


def table(tree, rows, font_size):
    bounds = (0.7, 1.5, 11.9, 4.8)
    shape = sub(tree, "p:graphicFrame")
    nv(shape, "p:nvGraphicFramePr", "p:cNvGraphicFramePr", "table")
    transform(shape, "p:xfrm", bounds)
    data = sub(sub(shape, "a:graphic"), "a:graphicData", uri=DRAWING.replace("/main", "/table"))
    tbl = sub(data, "a:tbl")
    sub(tbl, "a:tblPr", firstRow=1)
    columns = max(map(len, rows))
    grid = sub(tbl, "a:tblGrid")
    for _ in range(columns):
        sub(grid, "a:gridCol", w=int(bounds[2] * EMU / columns))
    for row_index, values in enumerate(rows):
        row = sub(tbl, "a:tr", h=380000)
        for index in range(columns):
            cell = sub(row, "a:tc")
            tx = sub(cell, "a:txBody")
            sub(tx, "a:bodyPr")
            sub(tx, "a:lstStyle")
            val = values[index] if index < len(values) else ""
            paragraph(tx, val, font_size, ("Arial", "Noto Sans CJK SC"), bold=row_index == 0)
            sub(cell, "a:tcPr")


def draw_slide(item, number, fonts, media):
    root = create("p:sld")
    tree = cloud(root, group=True)
    page = textbox(tree, "pageno", (12.45, 7.05, 0.6, 0.35), wrap="none")
    paragraph(page, str(number), 10, fonts, color="808080", align="r", spacing=0)
    rel = [("slideLayout", "../slideLayouts/slideLayout1.xml")]
    layout = item.get("layout", "bullets")
    title, size = item.get("title", ""), item.get("title_size", 28)
    if layout in ("title", "closing", "section"):
        section = layout == "section"
        dims = (1, 3, 11.33, 1.5) if section else (1, 2.7, 11.33, 1.3)
        box = textbox(tree, "section" if section else "title", dims, anchor="ctr")
        paragraph(box, title, 34 if section else size + 8, fonts, bold=True,
                  color="2B5BA8" if section else "2B3A55", align="ctr", spacing=0 if section else 10)
        subtitle = item.get("subtitle")
        if subtitle and not section:
            box = textbox(tree, "subtitle", (1, 4, 11.33, 1.4))
            for line in subtitle if isinstance(subtitle, list) else [subtitle]:
                paragraph(box, line, 16, fonts, color="444444", align="ctr", spacing=4)
    elif layout in ("bullets", "bullets+figure", "two-col", "table", "figure"):
        box = textbox(tree, "title", (0.6, 0.35, 12.13, 0.9))
        paragraph(box, title, size, fonts, bold=True, color="2B3A55", spacing=0)
        item_image = item.get("figure")
        body_width = 12.13
        if item_image and item_image.get("path") and layout in ("figure", "bullets+figure"):
            full = layout == "figure"
            src = Path(item_image["path"])
            raw = src.read_bytes()
            pic_file = f"img{number}{src.suffix.lower()}"
            media["ppt/media/" + pic_file] = raw
            rel.append(("image", "../media/" + pic_file))
            picture(tree, raw, (1.2, 1.35, 10.9, 5.1) if full else (8.35, 1.45, 4.35, 4.6), "rId2", full)
            caption = item_image.get("caption")
            if caption:
                dims = (1.2, 6.5, 10.9, 0.5) if full else (8.35, 1.45 + 4.6 + 0.08, 4.35, 0.75)
                box = textbox(tree, "caption", dims)
                paragraph(box, caption, 11 if full else 10, fonts, color="555555",
                          italic=True, align="ctr" if full else "l", spacing=0)
            if not full:
                body_width = 7.5
        body_size = item.get("body_size", 18)
        if layout == "table":
            table(tree, item.get("table", {}).get("rows", item.get("rows", [[""]])), item.get("body_size", 13))
        elif layout == "two-col":
            for index, column in enumerate(item.get("columns", [[], []])[:2]):
                box = textbox(tree, f"col{index}", (0.6 + index * (5.85 + 0.35), 1.45, 5.85, 5.3))
                for line in column:
                    paragraph(box, line, body_size, fonts, bullet=True)
        else:
            box = textbox(tree, "body", (0.6, 1.45, body_width, 5.3))
            for line in item.get("bullets", []):
                if isinstance(line, dict):
                    paragraph(box, line.get("text", ""), line.get("size", body_size), fonts,
                              bullet=line.get("bullet", True), bold=line.get("bold", False),
                              color=line.get("color", "1A1A1A"))
                else:
                    paragraph(box, line, body_size, fonts, bullet=True)
    sub(sub(root, "p:clrMapOvr"), "a:overrideClrMapping", bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2")
    return root, rel


def notes(text):
    root = create("p:notes")
    shape = sub(cloud(root), "p:sp")
    props = sub(shape, "p:nvSpPr")
    sub(props, "p:cNvPr", id=2, name="Notes Placeholder")
    sub(sub(props, "p:cNvSpPr"), "a:spLocks", noGrp=1)
    sub(sub(props, "p:nvPr"), "p:ph", type="body", idx=1)
    sub(shape, "p:spPr")
    frame = sub(shape, "p:txBody")
    sub(frame, "a:bodyPr")
    sub(frame, "a:lstStyle")
    run = sub(sub(frame, "a:p"), "a:r")
    sub(run, "a:rPr", lang="zh-CN", dirty=0)
    sub(run, "a:t").text = str(text)
    return root


def relationships(items, offset=1):
    root = XML.Element("Relationships", xmlns=PKG_REL)
    for number, (kind, target) in enumerate(items, offset):
        XML.SubElement(root, "Relationship", Id=f"rId{number}", Type=f"{RELATIONSHIPS}/{kind}", Target=target)
    return root


def default_theme():
    root = create("a:theme", name="Minimal Acad")
    elems = sub(root, "a:themeElements")
    colors = sub(elems, "a:clrScheme", name="Minimal")
    for name, value in zip(["dk1", "lt1", "dk2", "lt2", *(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink"],
                           ["1A1A1A", "FFFFFF", "2B3A55", "F2F5F9", "2B5BA8", "3E7CB1", "6AA1C4",
                            "8FB8D8", "B3CFE5", "D7E6F2", "2B5BA8", "6AA1C4"]):
        sub(sub(colors, "a:" + name), "a:srgbClr", val=value)
    fonts = sub(elems, "a:fontScheme", name="Minimal")
    for level in ("majorFont", "minorFont"):
        font = sub(fonts, "a:" + level)
        for script, face in (("latin", "Arial"), ("ea", "Noto Sans CJK SC"), ("cs", "")):
            sub(font, "a:" + script, typeface=face)
    styles = sub(elems, "a:fmtScheme", name="Minimal")
    for group in ("fillStyleLst", "lnStyleLst", "effectStyleLst", "bgFillStyleLst"):
        host = sub(styles, "a:" + group)
        for _ in range(3):
            if group == "effectStyleLst":
                sub(sub(host, "a:effectStyle"), "a:effectLst")
            else:
                target = sub(host, "a:ln") if group == "lnStyleLst" else host
                sub(sub(target, "a:solidFill"), "a:schemeClr", val="phClr")
    return root


def base_package():
    master = create("p:sldMaster")
    cloud(master)
    names = ("bg1", "tx1", "bg2", "tx2", *(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink")
    values = ("lt1", "dk1", "lt2", "dk2", "hlink", "folHlink", *(f"accent{i}" for i in range(1, 7)))
    sub(master, "p:clrMap", **dict(zip(names, values)))
    sub(sub(master, "p:sldLayoutIdLst"), "p:sldLayoutId", id=2147483649, **{"r:id": "rId1"})
    layout = create("p:sldLayout", type="blank", preserve=1)
    cloud(layout, "Blank")
    sub(sub(layout, "p:clrMapOvr"), "a:masterClrMapping")
    return {
        "_rels/.rels": relationships([("officeDocument", "ppt/presentation.xml")]),
        "ppt/theme/theme1.xml": default_theme(),
        "ppt/slideMasters/slideMaster1.xml": master,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": relationships([
            ("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": relationships([("slideMaster", "../slideMasters/slideMaster1.xml")]),
    }


def build(spec, out_path):
    pkg = base_package()
    meta = spec.get("deck_meta", {})
    fonts = (meta.get("font_latin", "Arial"), meta.get("font_ea", "Noto Sans CJK SC"))
    presentation = create("p:presentation", saveSubsetFonts=1)
    sub(sub(presentation, "p:sldMasterIdLst"), "p:sldMasterId", id=2147483648, **{"r:id": "rId1"})
    ids = sub(presentation, "p:sldIdLst")
    sub(presentation, "p:sldSz", cx=12192000, cy=6858000)
    sub(presentation, "p:notesSz", cx=6858000, cy=9144000)
    refs = [("slideMaster", "slideMasters/slideMaster1.xml")]
    types = XML.Element("Types", xmlns=TYPES)
    for key, value in (("rels", "application/vnd.openxmlformats-package.relationships+xml"), ("xml", "application/xml"),
                       ("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg")):
        XML.SubElement(types, "Default", Extension=key, ContentType=value)

    def content(part, kind):
        namespace = "officedocument" if kind == "theme" else "officedocument.presentationml"
        XML.SubElement(types, "Override", PartName="/" + part,
                       ContentType=f"application/vnd.openxmlformats-{namespace}.{kind}+xml")

    for part, kind in (("ppt/presentation.xml", "presentation.main"), ("ppt/slideMasters/slideMaster1.xml", "slideMaster"),
                       ("ppt/slideLayouts/slideLayout1.xml", "slideLayout"), ("ppt/theme/theme1.xml", "theme")):
        content(part, kind)
    for number, slide in enumerate(spec.get("slides", []), 1):
        root, links = draw_slide(slide, number, fonts, pkg)
        relative = f"slides/slide{number}.xml"
        pkg["ppt/" + relative] = root
        if slide.get("notes"):
            note_name = f"notesSlide{number}.xml"
            pkg[f"ppt/notesSlides/{note_name}"] = notes(slide["notes"])
            pkg[f"ppt/notesSlides/_rels/{note_name}.rels"] = relationships([("slide", "../" + relative)], 2)
            links.append(("notesSlide", "../notesSlides/" + note_name))
            content("ppt/notesSlides/" + note_name, "notesSlide")
        pkg[f"ppt/slides/_rels/slide{number}.xml.rels"] = relationships(links)
        content("ppt/" + relative, "slide")
        sub(ids, "p:sldId", id=255 + number, **{"r:id": f"rId{number + 1}"})
        refs.append(("slide", relative))
    pkg["ppt/presentation.xml"] = presentation
    pkg["ppt/_rels/presentation.xml.rels"] = relationships(refs)
    pkg["[Content_Types].xml"] = types
    with ZipFile(out_path, "w", ZIP_DEFLATED) as archive:
        for name, item in pkg.items():
            archive.writestr(name, item if isinstance(item, bytes) else XML.tostring(item, encoding="utf-8", xml_declaration=True))
    return out_path


def main():
    if len(sys.argv) < 3:
        print("usage: pptx_minimal.py spec.json out.pptx")
        return 2
    with open(sys.argv[1], encoding="utf-8") as source:
        build(json.load(source), sys.argv[2])
    print("written:", sys.argv[2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
