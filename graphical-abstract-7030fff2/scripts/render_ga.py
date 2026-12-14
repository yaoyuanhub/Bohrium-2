"""Render editable layers from evidence-tagged graphical abstract specifications."""
from __future__ import annotations

import argparse
from ga_routes import Router
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from xml.sax.saxutils import escape

from ga_common import CONFIG, ENTITIES, FONT, PRESETS, RELATIONS, THEMES, VERSION
from ga_common import parts, read_json, relation, report, safe_id, save, source_attrs, svg as svg_element
from ga_layout import CJK, MARGIN, place, text_width, wrap

LAYERS = ("background", "panels", "edges", "nodes", "data-visuals", "edge-labels",
          "insets", "annotations", "legend", "titles-panels")
DARK = "#0F172A"
MUTED = "#475569"
BAR_COLORS = ("#0072B2", "#009E73", "#D55E00", "#E69F00", "#6D28D9", "#56B4E9", "#334155")


def svg(group, tag, text=None, **attrs):
    coords = {"x", "y", "x1", "y1", "x2", "y2", "width", "height", "cx", "cy", "rx", "ry", "dy"}
    attrs = {k: str(round(v, 1) if k in coords and isinstance(v, float) else v)
             for k, v in attrs.items() if v is not None}
    return svg_element(group, tag, text, **attrs)


def rect(group, x, y, w, h, fill, stroke=None, radius=0, **attrs):
    return svg(group, "rect", x=x, y=y, width=w, height=h, fill=fill, stroke=stroke,
               rx=radius or None, ry=radius or None, **attrs)


def line(group, start, end, color, width=1, **attrs):
    return svg(group, "line", x1=start[0], y1=start[1], x2=end[0], y2=end[1],
               stroke=color, stroke_width=width, **attrs)


def points(coords):
    return " ".join(f"{float(x):.1f},{float(y):.1f}" for x, y in coords)


def path_commands(segments):
    """Use absolute coordinates rounded to one decimal place for editable paths."""
    return " ".join(" ".join([command, *(f"{v:.1f}" for v in values)])
                    for command, *values in segments)


def label(group, value, x, y, size, color=DARK, weight=None, anchor=None, leading=None, **attrs):
    if not str(attrs.get("id","")).startswith("node-"):
        size=round(size,1)
    node = svg(group, "text", x=x, y=y, font_size=size, fill=color, font_weight=weight,
               text_anchor=anchor, **attrs)
    if isinstance(value, (list, tuple)):
        for i, part in enumerate(value):
            svg(node, "tspan", part, x=x, dy=(leading or size * 1.3) if i else 0)
    else:
        node.text = str(value)
    return node


def box_shape(group, box, shape, color, stroke, sw):
    x, y, w, h = box.x, box.y, box.w, box.h
    props = {"fill": color, "stroke": stroke, "stroke_width": sw}
    if shape == "ellipse":
        svg(group, "ellipse", cx=x+w/2, cy=y+h/2, rx=w/2, ry=h/2, **props)
        return
    if shape == "hexagon":
        d = min(14, w*.14)
        outline = [(x+d,y), (x+w-d,y), (x+w,y+h/2), (x+w-d,y+h), (x+d,y+h), (x,y+h/2)]
        svg(group, "polygon", points=points(outline), **props)
        return
    if shape == "receptor":
        r, cx = min(8,w/5,h/5), x+w/2
        right, bottom = x+w,y+h
        segments = [
            ("M",x+r,y),("L",cx-10,y),("L",cx,y+8),("L",cx+10,y),("L",right-r,y),
            ("Q",right,y,right,y+r),("L",right,bottom-r),("Q",right,bottom,right-r,bottom),
            ("L",x+r,bottom),("Q",x,bottom,x,bottom-r),("L",x,y+r),("Q",x,y,x+r,y),("Z",),
        ]
        path=path_commands(segments)
        svg(group, "path", d=path, **props)
        return
    if shape == "gene":
        rect(group,x,y,w,h,color,stroke,4,stroke_width=sw)
        svg(group,"path",d=path_commands([("M",x+10,y+2),("L",x+10,y-7),("L",x+28,y-7)]),fill="none",stroke=stroke,stroke_width=1.6)
        svg(group,"polygon",points=points(((x+31,y-7),(x+25,y-10),(x+25,y-4))),fill=stroke)
        return
    if shape == "cylinder":
        ry = 6.5
        outline = (path_commands([("M",x,y+ry),("L",x,y+h-ry)])+
                   f" A {w/2:.1f} {ry:.1f} 0 0 0 {x+w:.1f} {y+h-ry:.1f} "+
                   path_commands([("L",x+w,y+ry),("Z",)]))
        svg(group, "path", d=outline, **props)
        svg(group, "ellipse", cx=x+w/2, cy=y+ry, rx=w/2, ry=ry, **props)
        return
    radius = h/2 if shape == "pill" else 7 if shape == "double_rect" else 8
    rect(group, x, y, w, h, color, stroke, radius, stroke_width=sw)
    if shape == "double_rect":
        rect(group, x+3.5, y+3.5, w-7, h-7, "none", stroke, 4.5, stroke_width=.9, stroke_opacity=.7)
    if shape == "kpi_card":
        rect(group, x, y, 6, h, stroke, "none", radius=3)


def marker(group, kind, tip, tangent, color, name):
    length = math.hypot(*tangent) or 1
    tx, ty = tangent[0] / length, tangent[1] / length
    x, y = tip
    if kind == "circle":
        svg(group, "circle", id=name, cx=x-tx*3.5, cy=y-ty*3.5, r=4.0, fill=color)
    elif kind == "tbar":
        line(group, (x-ty*7.2,y+tx*7.2), (x+ty*7.2,y-tx*7.2), color, 2.6, id=name, stroke_linecap="round")
    elif kind in {"arrow", "open_arrow"}:
        a = (x-10*tx-4.4*ty, y-10*ty+4.4*tx)
        b = (x-10*tx+4.4*ty, y-10*ty-4.4*tx)
        if kind == "arrow":
            svg(group, "polygon", points=points((tip, a, b)), fill=color, id=name)
        else:
            # Some PDF backends stroke only the explicit sides of SVG polygons.
            svg(group, "polygon", points=points((tip, a, b, tip)), stroke=color, stroke_width=1.5, fill="#FFFFFF", id=name)


class Drawing:
    def __init__(self, spec, font):
        self.spec = spec
        self.font = font
        self.size = float(spec.get("font_size", 11.4))
        self.small = float(spec.get("sub_font_size", max(9.2, self.size - 2)))
        layout = place(spec, self.size, self.small)
        self.mode, self.panels, self.entities, self.bars, right, self.bottom, self.overlaps = layout
        self.edges = parts(spec)[2]
        self.provenance = []
        self.insets = spec.get("insets") or []
        self.scale = spec.get("scale_bar")
        self.annotations = spec.get("annotations") or []
        self.legend = spec.get("legend") or [
            {"kind": "edge", "relation_type": rt, "label": RELATIONS[rt][4] if rt in RELATIONS else rt.replace("_"," ").title()}
            for rt in dict.fromkeys(map(relation, self.edges))
        ]
        n_items = len(self.legend)
        self.legend_cols = max(1, min(4, n_items))
        self.legend_height = 36.0 + 23 * math.ceil(n_items / self.legend_cols) if n_items else 0
        self.inset_height = 44 + 15.5 * max(1, max((len(x.get("details", [])) for x in self.insets), default=0))
        canvas = spec.get("canvas") or {}
        self.width = round(max(float(canvas.get("min_width", 860)), right + MARGIN), 1)
        footer = sum(a.get("x") is None or a.get("y") is None for a in self.annotations)
        extra = 28 + (self.inset_height + 16 if self.insets else 0) + (26 if self.scale else 0)
        extra += (footer*16.5 + 12 if footer else 0) + (self.legend_height + 16 if n_items else 0)
        extra += 36*len(spec.get("encodings",[]))
        self.height = round(max(float(canvas.get("min_height", 340)), self.bottom + extra), 1)
        self.preset = spec.get("journal_preset") or "elsevier_ga"
        preset_width, bound, *_ = PRESETS.get(self.preset, PRESETS["elsevier_ga"])
        mm = float(canvas.get("width_mm") or preset_width)
        maximum = float(canvas.get("max_height_mm") or bound)
        self.mm_w, self.mm_h = mm, round(mm * (self.height/self.width), 1)
        if self.mm_h > maximum:
            self.mm_w, self.mm_h = round(mm * maximum/self.mm_h, 1), round(maximum, 1)
        self.root = svg(None, "svg", version="1.1", width=f"{self.mm_w}mm", height=f"{self.mm_h}mm",
                        viewBox=f"0 0 {self.width} {self.height}")
        self.metadata = svg(self.root, "metadata", id="scientific-provenance")
        self.layer = {k: svg(self.root, "g", id=f"layer-{k}", data_layer=k) for k in LAYERS}
        rect(self.layer["background"], 0, 0, self.width, self.height, "#FFFFFF", id="canvas-bg")

    def record(self, kind, key, sid, spec, **metadata):
        self.provenance.append(dict(id=key, svg_id=sid, kind=kind, **metadata, source_ref=spec.get("source_ref")))

    def draw_panels(self):
        layer = self.layer["panels"]
        sequence = list(self.panels.items())
        chevrons = self.mode in {"three_stage", "four_stage"} and (self.spec.get("layout") or {}).get("show_stage_arrows", True)
        for i, (key, b) in enumerate(sequence):
            p = b.spec
            role = str(p.get("role") or "default").lower()
            fill, border, header, text = (f"#{c}" for c in THEMES.get(role, THEMES["default"]))
            fill, border, header, text = (p.get("fill") or fill, p.get("stroke") or border,
                                          p.get("header_bg") or header, p.get("text_color") or text)
            sid = "panel-" + safe_id(key)
            title = p.get("title") or p.get("label") or key
            group = svg(layer, "g", id=sid, data_panel_id=key, data_panel_role=role, data_source_ref=source_attrs(p))
            svg(group, "title", title)
            rect(group, b.x, b.y, str(b.w), b.h, fill, border, 10, stroke_width=1.5)
            rect(group, b.x, b.y, str(b.w), 30, header, border, 10, stroke_width=1.0)
            left = self.mode == "compartment"
            label(group, title, b.x+14 if left else b.center[0], b.y+20, self.size+.2, text, 700,
                  "start" if left else "middle", id=f"{sid}-title")
            if p.get("takeaway"):
                content = wrap(p["takeaway"], b.w-24, self.small-.3)
                y = b.y+b.h-9-(len(content)-1)*11.5
                line(group, (b.x+10,y-12), (b.x+b.w-10,y-12), border, .9, stroke_opacity=.35)
                label(group, content, b.x+b.w-14 if left else b.center[0], y, self.small-.3,
                      text, 600, "end" if left else "middle", 11.5, id=f"{sid}-takeaway")
            if chevrons and i+1 < len(sequence):
                x, y = (b.x+b.w+sequence[i+1][1].x)/2, b.y+15
                svg(layer, "polygon", id=f"stage-chevron-{i+1}", points=points(((x-6,y-6),(x+7,y),(x-6,y+6))),
                    fill=border, fill_opacity=.85)
            self.record("panel", key, sid, p, role=role, title=title)

    def draw_nodes(self):
        for key, b in self.entities.items():
            n = b.spec
            kind = str(n.get("entity_type") or n.get("role") or "default").lower()
            base_shape, base_fill, base_stroke = ENTITIES.get(kind, ENTITIES["default"])
            shape = n.get("shape") or base_shape
            stroke = n.get("stroke") or f"#{base_stroke}"
            sid = "node-" + safe_id(key)
            group = svg(self.layer["nodes"], "g", id=sid, data_entity_id=key, data_entity_type=kind,
                        data_source_ref=source_attrs(n))
            svg(group, "title", n.get("label", key))
            box_shape(group, b, shape, n.get("fill") or f"#{base_fill}", stroke, float(n.get("stroke_width", 1.6)))
            step, small_step = self.size*1.3, self.small*1.24
            total = len(b.title)*step + (len(b.detail)*small_step+3 if b.detail else 0)
            x = b.center[0] + (2 if shape == "kpi_card" else 0)
            y = b.center[1]-total/2+self.size*.85-(16 if n.get('_gauge') else 0)
            styles = CONFIG["entity_styles"]
            title_color = styles.get(kind, styles["default"])["text"]
            label(group, b.title, x, y, self.size, n.get("text_color") or title_color,
                  700, "middle", step, id=f"{sid}-label")
            if b.detail:
                label(group, b.detail, x, y+(len(b.title)-1)*step+small_step+2, self.small, MUTED,
                      anchor="middle", leading=small_step, id=f"{sid}-sublabel")
            if n.get("badge"):
                badge = svg(group, "g", id=f"{sid}-badge")
                badge_text = str(n["badge"]).strip()
                width = max(24.0, round(text_width(badge_text, 8.5)+10, 1))
                bx, by = b.x+b.w-width+4, b.y-8
                rect(badge, bx, by, width, 15, stroke, radius=4)
                label(badge, badge_text, bx+width/2, by+10.8, 8.5, "#FFFFFF", 700, "middle")
            if n.get("_gauge"):
                from ga_encoding import mark
                mark(self,n,b,group)
            self.record("entity", key, sid, n, entity_type=kind, label=n.get("label"), sublabel=n.get("sublabel"))

    def draw_edges(self):
        self.router = Router(self)
        boxes = {**self.panels, **self.entities}
        requests, captions = {}, []
        for i, e in enumerate(self.edges, 1):
            source, target = e.get("source"), e.get("target")
            if source not in boxes or target not in boxes:
                self.router.note(e.get("id") or f"e{i}", "unknown endpoint, relation not drawn")
                continue
            tip = RELATIONS.get(relation(e),RELATIONS["causal"])[1]
            requests[i] = (e.get("id") or f"e{i}",e,boxes[source],boxes[target],e.get("marker_end",tip))
        wires = self.router.plan(requests)
        for i, (key,e,a,b,tip_type) in requests.items():
            source, target = e["source"], e["target"]
            rt = relation(e)
            color, _, dash, width, _ = RELATIONS.get(rt, RELATIONS["causal"])
            color = e.get("stroke") or f"#{color}"
            dash = e.get("stroke_dasharray") or dash
            sid = "edge-" + safe_id(key)
            wire = wires[i]
            shorten = {"arrow": 8, "open_arrow": 8, "tbar": 2.5}.get(tip_type, 0)
            path = path_commands(wire.stroke(shorten))
            g = svg(self.layer["edges"], "g", id=sid, data_edge_id=key, data_source=source, data_target=target,
                    data_relation_type=rt, data_source_ref=source_attrs(e))
            svg(g, "title", f"{source} --[{rt}]--> {target}")
            svg(g, "path", d=path, id=f"{sid}-path", fill="none", stroke=color, stroke_linecap="round",
                stroke_width=float(e.get("stroke_width", width)), stroke_dasharray=dash if dash not in ("","none") else None)
            marker(g, tip_type, wire.pts[-1], wire.tangent, color, sid+"-marker-end")
            text = str(e.get("label") or "").strip()
            if rt == "unconfirmed" and "[?]" not in text:
                text = f"[?] {text}".strip()
            if text:
                captions.append((wire, sid, text, color))
            self.record("relation", key, sid, e, source=source, target=target, relation_type=rt, label=text)
        # Label only after every route and endpoint is known.
        for wire, sid, text, color in captions:
            size = max(8.8, round(self.size-2.3,1))
            chosen = self.router.caption(wire, text, size)
            x, y = chosen.center
            lg = svg(self.layer["edge-labels"], "g", id=sid+"-label-group")
            rect(lg, chosen.x, chosen.y, chosen.w, chosen.h, "#FFFFFF", color, 3.5, stroke_width=.75,
                 stroke_opacity=.4, fill_opacity=.96)
            label(lg, text, x, y+size*.34, size, "#1E293B", anchor="middle", id=sid+"-label")

    def draw_bars(self):
        from ga_measurements import draw
        draw(self,(svg,rect,line,label,BAR_COLORS,DARK))

    def draw_footer(self):
        y = self.router.footer_start()
        layer = self.layer["insets"]
        if self.insets:
            gap = 18
            width = (self.width-2*MARGIN-gap*(len(self.insets)-1))/len(self.insets)
            for i, item in enumerate(self.insets, 1):
                key = item.get("id") or f"inset_{i}"
                sid = "inset-"+safe_id(key)
                x = MARGIN+(i-1)*(width+gap)
                g = svg(layer, "g", id=sid, data_inset_id=key, data_source_ref=source_attrs(item))
                target = item.get("target_node")
                if target in self.entities:
                    b = self.entities[target]
                    for fraction,end_x in ((.35,x+16),(.65,x+width-16)):
                        line(g, (b.x+b.w*fraction,b.y+b.h),(end_x,y),"#B45309",1.2,stroke_dasharray="4,3")
                rect(g, x, y, width, self.inset_height, "#FFFBEB", "#B45309", 7, stroke_width=1.3, stroke_dasharray="5,3")
                label(g, item.get("title","Detail"), x+12, y+17, self.small+.4, "#78350F", 700)
                for j, detail in enumerate(item.get("details", [])):
                    label(g, "• "+str(detail), x+16, y+33+j*15.5, self.small-.2, "#334155")
                self.record("inset", key, sid, item, target_node=target)
            y += self.inset_height+16
        if isinstance(self.scale, dict) and self.scale.get("label"):
            width = float(self.scale.get("width_px", 68))
            x = round(self.width-MARGIN-width,1)
            g = svg(layer, "g", id="scale-bar", data_source_ref=source_attrs(self.scale))
            line(g, (x,y+10), (x+width,y+10), DARK, 2.6, id="scale-bar-line")
            for pos in (x,x+width):
                line(g, (pos,y+6.5), (pos,y+13.5), DARK, 1.4)
            label(g,self.scale["label"],x+width/2,y+4,9.0,weight=700,anchor="middle",id="scale-bar-label")
            self.record("scale_bar","scale_bar","scale-bar",self.scale,label=self.scale["label"])
            y += 22
        for i, item in enumerate(self.annotations, 1):
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            key = item.get("id") or f"ann_{i}"
            sid = "ann-"+safe_id(key)
            free = item.get("x") is not None and item.get("y") is not None
            label(self.layer["annotations"],text,item["x"] if free else MARGIN,item["y"] if free else y+4,
                  self.small-.3,"#334155" if free else MUTED,font_style=None if free else "italic",id=sid,data_source_ref=source_attrs(item))
            if not free:
                y += 16.5
            self.record("annotation",key,sid,item,text=text)
        self.draw_legend(y+8)

    def draw_legend(self, y):
        if not self.legend:
            return
        layer = self.layer["legend"]
        width = self.width-2*MARGIN
        rect(layer,MARGIN,y,width,self.legend_height,"#F8FAFC","#CBD5E1",6,id="legend-frame",stroke_width=1)
        label(layer,"Legend",MARGIN+12,y+17,self.small+.2,"#1E293B",weight=700)
        for i, item in enumerate(self.legend):
            row, col = divmod(i,self.legend_cols)
            x, yy = round(MARGIN+12+col*(width-24)/self.legend_cols,1),round(y+36+row*23,1)
            kind = str(item.get("kind","edge")).lower()
            sid = f"legend-item-{i+1}"
            group = svg(layer,"g",id=sid,data_legend_kind=kind)
            text = str(item.get("label") or "")
            if kind == "edge":
                color, symbol, dash, _, _ = RELATIONS.get(relation(item),("334155","arrow","",2,""))
                color = item.get("stroke") or f"#{color}"
                symbol = item.get("marker_end",symbol)
                dash = item.get("dasharray",dash)
                end=x+(22.5 if symbol in {"arrow","open_arrow"} else 28.5)
                line(group,(x,yy-3.5),(end,yy-3.5),color,2.0,stroke_dasharray=dash if dash and dash != "none" else None)
                marker(group,symbol,(x+30,yy-3.5),(1,0),color,sid+"-marker")
                x += 38
            elif kind == "colorbar":
                colors = item.get("colors") or ["#440154","#3B528B","#21918C","#5EC962","#FDE725"]
                step = round(50/len(colors),1)
                for j, color in enumerate(colors):
                    rect(group,x+j*step,yy-10,step,10,color,"none")
                rect(group,x,yy-10,step*len(colors),10,"none",MUTED,stroke_width=.8)
                bounds = f"{item.get('min_label','Low')}–{item.get('max_label','High')}"
                text = f"{text} ({bounds})" if text else bounds
                x += step*len(colors)+7
            else:
                entity_type = str(item.get("entity_type") or "default").lower()
                _, default_fill, default_stroke = ENTITIES.get(entity_type,("", "0072B2", ""))
                color = item.get("color") or item.get("fill") or f"#{default_fill}"
                rect(group,x,yy-10,18,11,color,item.get("stroke") or (f"#{default_stroke}" if default_stroke else color),3,stroke_width=1.2)
                x += 25
            label(group,text,x,yy,self.small-.3,"#1E293B")

    def compile(self):
        self.draw_panels()
        self.draw_edges()
        self.draw_nodes()
        self.draw_bars()
        self.draw_footer()
        if self.spec.get("encodings"):
            from ga_encoding import draw_keys
            draw_keys(self)
        title_layer = self.layer["titles-panels"]
        for field, key, x, y, size, weight, color, align in (
            ("panel_label","figure-panel-label",16,28,self.size+5.5,700,DARK,"start"),
            ("title","figure-title",self.width/2,28,self.size+3.4,700,DARK,"middle"),
            ("subtitle","figure-subtitle",self.width/2,48,self.small+.4,None,MUTED,"middle"),
        ):
            if self.spec.get(field):
                value = str(self.spec[field])
                label(title_layer,value,x,y,round(size,1),color,weight,None if align=="start" else align,id=key)
        for element in self.root.iter("{http://www.w3.org/2000/svg}text"):
            element.set("font-family",self.font)
        provenance = {"schema_version": VERSION, "case_id": self.spec.get("case_id"),
                      "diagram_type": "graphical_abstract", "sources": self.spec.get("sources", []),
                      "elements": self.provenance, "uncertainties": self.spec.get("uncertainties", [])}
        identifiers={k:provenance[k] for k in ("schema_version","case_id","diagram_type")}
        self.metadata.text = json.dumps(dict(identifiers, layout_mode=self.mode, title=self.spec.get("title"),
                                             element_count=len(self.provenance), uncertainties=provenance["uncertainties"]),
                                        ensure_ascii=False)
        layout = {"canvas":{"width":self.width,"height":self.height,"width_mm":self.mm_w,"height_mm":self.mm_h,
                            "journal_preset":self.preset},"layout_mode":self.mode,"font_family":self.font,
                  "panel_count":len(self.panels),"node_count":len(self.entities),"edge_count":len(self.edges),
                  "embedded_bar_groups":len(self.bars),"overlaps":self.overlaps,"routing":self.router.report(),
                  "overlap_free":not self.overlaps and not self.router.notes}
        return provenance, layout


def select_font(spec, explicit):
    fallback = explicit or spec.get("font_family") or FONT
    catalog = shutil.which("fc-list")
    if not explicit and catalog and CJK.search(json.dumps(spec, ensure_ascii=False)):
        try:
            process = subprocess.run([catalog, ":lang=zh", "family"], capture_output=True, encoding="utf-8",
                                     errors="replace", timeout=6, check=True)
            available = [line.split(",",1)[0].strip() for line in process.stdout.splitlines() if line.strip()]
            preferred = ("Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Micro Hei", "Source Han Sans SC", "Droid Sans Fallback")
            if available:
                selected = next((f for f in preferred if f in available), available[0])
                if selected not in fallback:
                    fallback = f"'{selected}', {fallback}"
        except (OSError, subprocess.SubprocessError):
            pass
    return fallback


def serialize_drawing(root):
    """Write named layers on separate lines and keep single compound marks together."""
    geometric = "id d points x y x1 y1 x2 y2 cx cy r width height rx ry dy"
    typography = "text-anchor font-family font-size font-weight font-style"
    paint = "fill fill-opacity stroke stroke-width stroke-opacity stroke-linecap stroke-dasharray"
    escape_chars = {'"': "&quot;", "'": "&apos;"}

    def tagname(node):
        return node.tag.rsplit("}", 1)[-1]

    def opening(node):
        tag = tagname(node)
        order = geometric+" "+typography+" "+paint
        if tag == "svg":
            order = "width height viewBox version"
        elif tag == "line" or "fill-opacity" in node.attrib:
            order = order.replace("stroke-width stroke-opacity","stroke-opacity stroke-width")
        priority = {key:i for i,key in enumerate(order.split())}
        attrs = sorted(node.items(), key=lambda pair: priority.get(pair[0],len(priority)))
        serialized = "".join(' '+key+'="'+escape(val,escape_chars)+'"' for key,val in attrs)
        namespace = ' xmlns="http://www.w3.org/2000/svg"' if tag=="svg" else ""
        return "<"+tag+namespace+serialized

    def compact(node):
        tag=tagname(node)
        head=opening(node)
        if not len(node) and tag not in {"title","tspan","text","g"}:
            return head+"/>"
        inner=escape(node.text or "",escape_chars)+"".join(compact(c) for c in node)
        return head+">"+inner+"</"+tag+">"

    def block(node,depth):
        tag=tagname(node)
        pad="  "*depth
        if tag=="metadata":
            yield pad+opening(node)+">"
            yield pad+"  <![CDATA["+node.text.replace("]]>","]]]]><![CDATA[>")+"]]>"
            yield pad+"</metadata>"
            return
        grouped = node.get("id","").endswith(("-badge","-label-group")) or "data-legend-kind" in node.attrib
        if grouped or (not len(node) and tag!="g"):
            yield pad+compact(node)
            return
        yield pad+opening(node)+">"
        mark=[]
        for child in node:
            if "data-entity-id" in node.attrib and tagname(child) in {"rect","polygon","ellipse","path"}:
                mark.append(compact(child))
                continue
            if mark:
                yield pad+"  "+"".join(mark)
                mark.clear()
            yield from block(child,depth+1)
        if mark:
            yield pad+"  "+"".join(mark)
        yield pad+"</"+tag+">"

    lines=['<?xml version="1.0" encoding="UTF-8"?>',*block(root,0),""]
    return "\n".join(lines).replace("\n",os.linesep)


def main():
    parser = argparse.ArgumentParser(description="Compile ga_spec.json to a 9-layer editable Graphical Abstract SVG.")
    for name in ("spec","out-svg"):
        parser.add_argument("--"+name, required=True)
    for name in ("out-provenance","out-layout","font-family"):
        parser.add_argument("--"+name, default="")
    args = parser.parse_args()
    from ga_measurements import prepare
    spec = prepare(read_json(args.spec),args.spec)
    page = Drawing(spec,select_font(spec,args.font_family))
    provenance, layout = page.compile()
    output=serialize_drawing(page.root)
    if spec.get("encodings"):
        from xml.etree import ElementTree
        import ga_encoding
        ga_encoding.verify(page,ElementTree.fromstring(output))
    save(args.out_svg,output)
    if args.out_provenance:
        report(provenance,args.out_provenance)
    if args.out_layout:
        report(layout,args.out_layout)
    print(report({"status":"ok","svg":str(Path(args.out_svg)),"canvas":layout["canvas"],
                  "overlap_free":layout["overlap_free"],"routing_issues":page.router.notes,
                  "crossings_to_inspect":layout["routing"]["crossings"],
                  "provenance_elements":len(provenance["elements"])}))


if __name__ == "__main__":
    main()
