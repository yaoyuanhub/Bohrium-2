"""A sparse theme-derived treatment for unbranded content layouts; preserve custom masters."""
import re
from decimal import Decimal
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Pt
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_DATA_LABEL_POSITION, XL_TICK_LABEL_POSITION


def plain(slide, spec):
    override = spec.get("style")
    if override is not None:
        if override not in {"inherit", "editorial"}:
            raise ValueError("style must be inherit or editorial")
        return override == "editorial"
    layout = slide.slide_layout
    return (
        layout.name in ("Title Slide", "Title and Content", "Title Only", "Two Content")
        and all(s.is_placeholder for obj in (layout, layout.slide_master) for s in obj.shapes)
        and not any(obj._element.xpath("./p:cSld/p:bg") for obj in [layout])
    )


def line(slide, x, y, w, thickness=1, subtle=False):
    sh = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, int(x), int(y), int(x + w), int(y))
    sh.line.width = Pt(thickness)
    sh.line.color.theme_color = TC.ACCENT_1
    if subtle:
        sh.line.color.brightness = 0.65
    sh.shadow.inherit = False
    sh.name = "Text divider"


def rows(slide, place, box, lines, slot, labels):
    x, y, w, h = box
    if labels and len(labels) != len(lines):
        raise ValueError("one short label per point")
    unit = h // len(lines)
    labelw = int(w * 0.205) if labels else Pt(46)
    for i, txt in enumerate(lines):
        anchor = y + i * unit
        if i:
            line(slide, x, anchor, w, subtle=True)
        label = labels[i] if labels else f"{i+1:02d}"
        place(
            slide,
            None,
            (x, anchor, labelw - Pt(5), unit),
            [label],
            13,
            17 if labels else 19,
            name="Reading cue",
            color=TC.ACCENT_1,
            bold=True,
            align=PP_ALIGN.LEFT,
        )
        place(
            slide,
            slot if not i else None,
            (x + labelw, anchor, w - labelw, unit),
            [txt],
            16,
            22,
            name="Finding",
            bold=(i == 0),
            align=PP_ALIGN.LEFT,
        )


def dataset(table):
    """Only opt into an extra quantitative view for one comparable, positive unit."""
    rows = table["rows"]
    if not table.get("plot"):
        return
    unit = table.get("unit", "")
    if not unit or not 3 <= len(rows) <= 6 or len(rows[0]) != 2:
        raise ValueError("plot requires a two-column table, two to five groups, one explicit unit")
    values = []
    places = 0
    for name, cell in rows[1:]:
        token = cell.strip().removesuffix(unit).strip()
        if not re.fullmatch(r"\d{1,10}(?:\.\d{1,6})?", token):
            raise ValueError("plot requires literal nonnegative readings; otherwise use the table only")
        v = Decimal(token)
        places = max(places, -v.as_tuple().exponent)
        values.append(v)
    if not max(values) or len(set(r[0] for r in rows[1:])) != len(values):
        raise ValueError("plot requires distinct group names and positive range")
    return values, places


def compare(slide, box, table, data):
    values, places = data
    series = CategoryChartData()
    names = [r[0] for r in table["rows"][1:]]
    series.categories = names
    mask = "0" + ("." + "0" * places if places else "") + '" ' + table["unit"].replace('"', "") + '"'
    series.add_series(table["rows"][0][1], [float(v) for v in values], number_format=mask)
    x, y, w, h = map(int, box)
    shape = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, x, y, w, h, series)
    shape.name = "Reported comparison"
    c = shape.chart
    c.has_legend = False
    c.has_title = False
    c.font.size = Pt(13)
    a = c.value_axis
    a.minimum_scale = 0
    a.maximum_scale = float(max(values)) * 1.55
    a.has_major_gridlines = False
    a.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    a.format.line.fill.background()
    c.category_axis.reverse_order = True
    c.category_axis.tick_labels.font.size = Pt(12)
    c.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    c.plots[0].gap_width = 68
    c.plots[0].has_data_labels = True
    labels = c.plots[0].data_labels
    labels.position = XL_DATA_LABEL_POSITION.OUTSIDE_END
    labels.number_format = mask
    labels.font.size = Pt(13)
    labels.font.bold = True
    for i, p in enumerate(c.series[0].points):
        p.format.fill.solid()
        p.format.fill.fore_color.theme_color = TC.ACCENT_1
        if i % 2 == 0:
            p.format.fill.fore_color.brightness = 0.36
    return {
        "id": shape.shape_id,
        "values": [str(v) for v in values],
        "categories": names,
        "unit": table["unit"],
    }
