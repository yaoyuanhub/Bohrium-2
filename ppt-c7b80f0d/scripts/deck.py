"""Build native pages in the supplied layout or patch explicitly selected original runs."""
import hashlib
import unicodedata
import math
import re
import editorial

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN, MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from paper import crop, input_path, table_values, unique, add_source
from publish import tight


def bounds(item):
    return [int(x or 0) for x in (item.left, item.top, item.width, item.height)]


def width(text):
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else 0.55 for c in text)


def can_fit(strings, w, h, minimum, preferred, gap=0):
    for size in range(preferred, minimum - 1, -1):
        usable = w / Pt(1)
        lines = sum(
            max(1, math.ceil(width(line) * size * 1.09 / usable))
            for s in strings
            for line in s.split("\n")
        )
        if 1.34 * size * lines + gap * (len(strings) - 1) <= h / Pt(1):
            return size
    raise ValueError(
        f"shorten text or use a larger slot, {round(w/Pt(1))} × {round(h/Pt(1))} pt: {strings[0][:45]}"
    )


def place(slide, slot, rect, lines, lo, hi, *, name, bold=False, color=None, gap=5, align=None):
    x, y, w, h = map(int, rect)
    if min(w, h) <= 0 or not lines:
        raise ValueError(f"no room for {name}")
    size = can_fit(lines, w, h, lo, hi, gap)
    if slot is None:
        slot = slide.shapes.add_textbox(x, y, w, h)
        slot.name = name
    else:
        slot.left, slot.top, slot.width, slot.height = x, y, w, h
    frame = slot.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, s in enumerate(lines):
        p = frame.add_paragraph() if i else frame.paragraphs[0]
        p.space_before = Pt(0)
        p.space_after = Pt(gap if i < len(lines) - 1 else 0)
        p.line_spacing = 1.06
        if align is not None:
            p.alignment = align
        pr = p._p.get_or_add_pPr()
        pr.set("marL", "0")
        pr.set("indent", "0")
        pr.append(OxmlElement("a:buNone"))
        run = p.add_run()
        run.text = s
        run.font.size = Pt(size)
        run.font.bold = bold
        if color is not None:
            run.font.color.theme_color = color
    return slot


def contents(slide):
    slots = [
        p
        for p in slide.placeholders
        if p.placeholder_format.type in (PH.BODY, PH.OBJECT, PH.SUBTITLE, PH.PICTURE, PH.TABLE, PH.CHART)
        and min(bounds(p)[2:]) > 0
    ]
    return sorted(slots, key=lambda o: (o.left, o.top))


def layout_for(deck, spec):
    if "layout" in spec:
        m, l = spec["layout"]
        if min(m, l) < 0:
            raise ValueError("layout indices must be nonnegative")
        return deck.slide_masters[m].slide_layouts[l]

    def rank(layout):
        types = [ph.placeholder_format.type for ph in layout.placeholders]
        cover = spec["role"] == "title"
        title = PH.TITLE in types or PH.CENTER_TITLE in types
        slots = contents(layout)
        return (
            title and bool(slots),
            (PH.SUBTITLE in types) == cover,
            len(slots) == 1,
            any(x.placeholder_format.type in (PH.OBJECT, PH.BODY) for x in slots),
            max((i.width * i.height for i in slots), default=0),
        )

    return max((l for m in deck.slide_masters for l in m.slide_layouts), key=rank)


def native_table(slide, box, rows):
    x, y, w, h = map(int, box)
    count = len(rows[0])
    weights = [max(4, max(width(r[j]) for r in rows)) for j in range(count)]
    weights = [max(v, sum(weights) / count * 0.66) for v in weights]
    if count == 2 and w < Pt(400):
        weights = [max(v, max(weights) * 0.85) for v in weights]
    cw = [round(w * v / sum(weights)) for v in weights]
    cw[-1] += w - sum(cw)
    rh = min(Pt(47), h // len(rows))
    if rh < Pt(23):
        raise ValueError("table too dense for body rectangle")
    top = y + (h - rh * len(rows)) // 2
    shape = slide.shapes.add_table(len(rows), count, x, top, w, rh * len(rows))
    shape.name = "Evidence table"
    table = shape.table
    for j, v in enumerate(cw):
        table.columns[j].width = v
    font = min(can_fit([c], cw[j] - Pt(12), rh - Pt(4), 13, 19) for r in rows for j, c in enumerate(r))
    for i, row in enumerate(rows):
        for j, s in enumerate(row):
            cell = table.cell(i, j)
            cell.margin_left = cell.margin_right = Pt(5)
            cell.margin_top = cell.margin_bottom = Pt(1)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            col = cell.fill.fore_color
            col.theme_color = TC.ACCENT_1
            if i:
                col.brightness = 0.90 if i % 2 else 0.97
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if not j else PP_ALIGN.RIGHT
            run = p.add_run()
            run.text = s
            run.font.size = Pt(font)
            run.font.bold = i == 0
            run.font.color.theme_color = TC.LIGHT_1 if not i else TC.DARK_1
    return shape


def patch(slide, spec, locked):
    if locked and spec.get("replace"):
        raise ValueError("cannot edit a locked slide")
    changes = []
    for edit in spec.get("replace", []):
        target = next((o for o in slide.shapes if o.shape_id == edit["shape"]), None)
        if target is None or not target.has_text_frame:
            raise ValueError("select an existing editable text object by id")
        runs = [r for p in target.text_frame.paragraphs for r in p.runs if r.text == edit["old"]]
        if not edit["old"] or len(runs) != 1 or not edit["new"].strip():
            raise ValueError("old run missing or ambiguous; inspect inventory and select exact text")
        runs[0].text = edit["new"]
        changes.append(edit)
    title = slide.shapes.title
    if title and title.text.strip() and tight(title.text) != tight(spec["title"]):
        raise ValueError("edit the actual title run or retain its existing title")
    frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    if locked:
        if frame is None or tight(spec["speaker_notes"]) != tight(frame.text):
            raise ValueError("protected notes differ from original")
    else:
        slide.notes_slide.notes_text_frame.text = spec["speaker_notes"]
    text = tight(" ".join(t.text for t in slide.shapes if t.has_text_frame))
    if any(tight(v) not in text for v in spec["key_points"]):
        raise ValueError("existing slide points must reflect real visible text; use replace for changes")
    markers = set(re.findall(r"\[(E\d+)\]", text + spec["speaker_notes"]))
    if markers - set(spec["evidence_refs"]):
        raise ValueError(
            "retained page/notes mention unbound evidence: "
            + str(sorted(markers - set(spec["evidence_refs"])))
        )
    return changes


def draw(deck, slide, spec, root, work, doc, ev, foot):
    W, H = deck.slide_width, deck.slide_height
    title = slide.shapes.title
    media = spec.get("figure") or spec.get("table")
    cover = spec["role"] == "title" and not media
    slots = contents(slide)
    region = max(slots, key=lambda v: v.width * v.height, default=None)
    if "slot" in spec:
        region = next(o for o in slots if o.placeholder_format.idx == spec["slot"])
    if title is not None and min(bounds(title)[2:]) > 0:
        tbox = bounds(title)
    else:
        tbox = [int(W * 0.065), int(H * 0.05), int(W * 0.87), int(H * 0.16)]
    if region is not None:
        x, y, w, h = bounds(region)
    else:
        x, y, w, h = [int(n) for n in (W * 0.065, H * 0.245, W * 0.87, H * 0.61)]
        doc["change_record"].append(
            {"step": "body_fallback", "reason": spec["slide_id"] + " has no suitable body placeholder"}
        )
    if "body_pt" in spec:
        x, y, w, h = [Pt(v) for v in spec["body_pt"]]
    if x < 0 or y < 0 or x + w > W + Pt(1) or y + h > H + Pt(1):
        raise ValueError("body area outside slide")
    # Preserve dedicated footer area in real layouts.
    bottom = min(y + h, int(H * 0.912))
    for p in slide.slide_layout.placeholders:
        if (
            p.placeholder_format.type in (PH.FOOTER, PH.SLIDE_NUMBER, PH.DATE)
            and p.top
            and p.top > H * 0.65
        ):
            bottom = min(bottom, p.top - Pt(3))
    if tbox[0] + tbox[2] > x and x + w > tbox[0]:
        y = max(y, tbox[1] + tbox[3] + Pt(3))
    h = bottom - y
    if h < Pt(52):
        raise ValueError("layout lacks content space; select a different measured layout or body_pt")
    styled = editorial.plain(slide, spec)
    if styled and cover and "body_pt" not in spec:
        x, w = tbox[0], tbox[2]
    if styled:
        tx, ty, tw, th = tbox
        if cover and ty > Pt(34):
            editorial.line(slide, tx, ty - Pt(14), min(Pt(96), tw // 4), 4)
        elif not cover and y - ty - th >= Pt(3):
            editorial.line(slide, tx, ty + th, tw, 1.35)
    place(
        slide,
        title,
        tbox,
        [spec["title"]],
        20,
        37 if cover else 29,
        name="Claim",
        bold=True,
        align=PP_ALIGN.LEFT if styled else None,
        color=TC.TEXT_2 if styled else None,
    )
    align = PP_ALIGN.CENTER if cover and not styled else PP_ALIGN.LEFT
    sw = w - Pt(75) if styled else w
    place(
        slide,
        None,
        (x, bottom - Pt(18), sw, Pt(18)),
        [foot],
        10,
        12,
        name="Sources",
        align=align,
        color=TC.TEXT_2 if styled else None,
    )
    if styled:
        folio = f'{int(spec["slide_id"][1:]):02d}  /  {len(doc["result"]["slides"]):02d}'
        place(
            slide,
            None,
            (x + sw, bottom - Pt(18), w - sw, Pt(18)),
            [folio],
            10,
            12,
            name="Page",
            align=PP_ALIGN.RIGHT,
            color=TC.TEXT_2,
        )
    h -= Pt(27)
    points = spec["key_points"]
    if media:
        cap = media["caption"]
        if not cap.strip():
            raise ValueError("supply a visible caption")
        cap_h = Pt(39 if width(cap) * 14 > w / Pt(1) * 0.9 else 23)
        if "table" in spec:
            note_h = Pt(65 if len(points) > 1 else 39) if points else 0
            box = (x, y, w, h - note_h - cap_h)
            source_rows = table_values(media, spec["evidence_refs"], ev)
            data = editorial.dataset(media)
            if data:
                if w < Pt(540) or box[3] < Pt(120):
                    raise ValueError("choose a wider layout or set plot false")
                tw = int(w * 0.54)
                spec["chart"] = editorial.compare(
                    slide, (x + tw + Pt(5), y, w - tw - Pt(5), box[3]), media, data
                )
                box = (x, y, tw, box[3])
            obj = native_table(slide, box, source_rows)
            caption = place(
                slide,
                None,
                (x, y + box[3], w, cap_h),
                [cap],
                12,
                15,
                name="Table caption",
                align=PP_ALIGN.LEFT,
            )
            pbox = (x, y + box[3] + cap_h, w, note_h)
        else:
            ref = media["ref"]
            if ref not in spec["evidence_refs"]:
                raise ValueError("figure needs a reference on its own slide")
            path = work / (spec["slide_id"] + ".png")
            req = crop(root, doc, ev[ref], media, path)
            spec["source_crop"] = req
            iw, ih = req["pixels"]
            if iw / ih > 1.9 or not points:
                note_h = Pt(59 if len(points) > 1 else 34) if points else 0
                pbox = (x, y + h - note_h, w, note_h)
                fx, fw, fh = x, w, h - cap_h - note_h
            else:
                fw, fh = int(w * 0.59), h - cap_h
                fx = x + w - fw
                pbox = (x, y, w - fw - Pt(14), h)
                cap_h = Pt(42)
                fh = h - cap_h
            scale = min(fw / iw, fh / ih)
            pw, ph = int(scale * iw), int(scale * ih)
            if min(pw, ph) < Pt(35):
                raise ValueError("insufficient room for readable figure")
            obj = slide.shapes.add_picture(str(path), fx + (fw - pw) // 2, y + (fh - ph) // 2, pw, ph)
            caption = place(
                slide,
                None,
                (fx, y + fh, fw, cap_h),
                [cap],
                12,
                15,
                name="Figure caption",
                align=PP_ALIGN.CENTER,
            )
        spec["visual_ids"] = {"object": obj.shape_id, "caption": caption.shape_id}
    else:
        pbox = x, y, w, h
    if points:
        text_slot = (
            region
            if region is not None and region.placeholder_format.type in (PH.BODY, PH.OBJECT, PH.SUBTITLE)
            else None
        )
        if (
            styled
            and not media
            and not cover
            and 2 <= len(points) <= 4
            and pbox[3] > Pt(55 * len(points))
        ):
            editorial.rows(slide, place, pbox, points, text_slot, spec.get("labels"))
        else:
            place(
                slide,
                text_slot,
                pbox,
                points,
                16,
                22 if media or cover else 25,
                name="Key findings",
                gap=9,
                align=align,
                color=TC.TEXT_2 if styled and cover else None,
            )
    slide.notes_slide.notes_text_frame.text = spec["speaker_notes"]


def generate(root, work, doc, case, plan, ev, target):
    template = plan.get("template") or unique(
        root, case, ["template_path", "template", "template_pptx"], "template.pptx"
    )
    starter = plan.get("starter") or unique(
        root,
        case,
        ["starter_path", "starter_deck", "starter_deck_path", "starting_deck"],
        "starter_deck.pptx",
    )
    if template:
        add_source(doc, root, template, "template")
    if starter:
        add_source(doc, root, starter, "deck")
    if not starter and not template and not plan.get("allow_default"):
        raise ValueError("no template supplied; use allow_default only if authorized by the case")
    deck = (
        Presentation(str(input_path(root, starter or template)))
        if starter or template
        else Presentation()
    )
    if starter and template:
        other = Presentation(str(input_path(root, template)))

        def masters(d):
            return (d.slide_width, d.slide_height, [m.part.blob for m in d.slide_masters])

        if masters(other) != masters(deck):
            raise ValueError(
                "starter and target masters differ; map layouts explicitly via the adaptation workflow"
            )
    fixed = set(case.get("protected_slides") or []) | set(plan.get("protected", []))
    if len(deck.slides) and not starter:
        if plan.get("template_samples") != "remove":
            raise ValueError(
                "template contains slides: choose starter mode to retain or template_samples=remove for examples only"
            )
        ids = deck.slides._sldIdLst
        for s in list(ids):
            deck.part.drop_rel(s.rId)
            ids.remove(s)
    n = len(deck.slides)
    if n > len(doc["result"]["slides"]):
        raise ValueError("starting pages would be silently dropped")
    for i, s in enumerate(doc["result"]["slides"], 1):
        try:
            if i <= n:
                slide = deck.slides[i - 1]
                if s.get("original") != slide.slide_id or s.get("figure") or s.get("table"):
                    raise ValueError(
                        "specify original slide_id; to retain existing visuals omit new table and figure"
                    )
                changes = patch(slide, s, i in fixed)
                if changes:
                    doc["change_record"].append({"step": "edit", "page": i, "changes": changes})
            else:
                if "original" in s or s.get("replace"):
                    raise ValueError("no such original slide")
                slide = deck.slides.add_slide(layout_for(deck, s))
                draw(deck, slide, s, root, work, doc, ev, s["source_label"])
            s["layout_ref"] = slide.slide_layout.name
            s["native_id"] = slide.slide_id
            s["objects"] = [
                {"id": o.shape_id, "name": o.name, "kind": str(o.shape_type)}
                for o in slide.shapes
                if o.has_table
                or o.has_chart
                or o.shape_type == 13
                or (o.has_text_frame and o.text.strip())
            ]
        except Exception as exc:
            raise ValueError(f"slide {i}: {exc}") from exc
    deck.save(target)
    reopened = Presentation(target)
    for page, s in zip(reopened.slides, doc["result"]["slides"]):
        if s.get("chart"):
            data = s["chart"]
            chart = next(v for v in page.shapes if v.shape_id == data["id"]).chart
            if (
                list(chart.series[0].values) != [float(v) for v in data["values"]]
                or [c.label for c in chart.plots[0].categories] != data["categories"]
            ):
                raise ValueError("chart values or categories changed")
        if "visual_ids" in s:
            obj = next(v for v in page.shapes if v.shape_id == s["visual_ids"]["object"])
            if (
                "table" in s
                and [[c.text for c in r.cells] for r in obj.table.rows] != s["table"]["rows"]
            ):
                raise ValueError("native table read-back mismatch")
            if (
                "figure" in s
                and hashlib.sha256(obj.image.blob).hexdigest() != s["source_crop"]["sha256"]
            ):
                raise ValueError("picture read-back mismatch")
    return fixed, starter
