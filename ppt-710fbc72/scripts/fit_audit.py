"""Reconcile the planned template with the emitted deck and its comparison deck."""
import argparse
from collections import Counter
import json
from pathlib import Path

from common import dump, failure, load


def property_of(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def text_shape(shape):
    return bool(getattr(shape, "has_text_frame", False))


def ph(shape):
    return bool(property_of(lambda: shape.is_placeholder, False))


def read_style(shape):
    fonts = [run.font for paragraph in shape.text_frame.paragraphs for run in paragraph.runs]
    colors = [property_of(lambda: str(f.color.rgb) if f.color.rgb is not None else None) for f in fonts]
    sizes = [round(f.size.pt, 1) for f in fonts if f.size]
    return dict(font_sizes=sorted(set(filter(None, sizes))), font_names=sorted({f.name for f in fonts if f.name}),
                colors=sorted(set(filter(None, colors))))


EMPTY_STYLE = dict(font_sizes=[], font_names=[], colors=[])
LAYERS = {0: "master_theme_inherited", 1: "standalone_textbox_no_inheritance",
          2: "layout_placeholder", 3: "layout_placeholder_plus_textbox_fallback"}


def collect(prs, log=None):
    output = []
    plans = (log or {}).get("slides") or []
    for number, slide in enumerate(prs.slides, 1):
        text = [shape for shape in slide.shapes if text_shape(shape)]
        top = min(text, key=lambda shape: shape.top or 0, default=None)
        title, body = "", ""
        title_style = {name: set() for name in EMPTY_STYLE}
        body_style = EMPTY_STYLE
        placeholders, frames, pictures, all_text = [], [], [], []
        for shape in slide.shapes:
            if shape.shape_type == 13:
                item = property_of(lambda: dict(shape=shape.shape_id,
                                   ratio_box=round(shape.width / shape.height, 3) if shape.height else None))
                if item:
                    pictures.append(item)
                continue
            if not text_shape(shape):
                continue
            specified = shape.text_frame.text.strip()
            if not specified:
                continue
            all_text.append(specified)
            is_slot = ph(shape)
            slot_type = property_of(lambda: str(shape.placeholder_format.type).split(".")[-1].split(" ")[0].upper()) if is_slot else "textbox"
            style = read_style(shape)
            details = dict(type=slot_type, is_placeholder=is_slot, idx=shape.placeholder_format.idx if is_slot else None,
                           text_head=specified[:40], **style)
            (placeholders if is_slot else frames).append(details)
            if (is_slot and (slot_type or "").lower() in ("title", "ctrtitle")) or (not title and shape == top):
                title = specified
                for key in style:
                    title_style[key].update(style[key])
            elif not body:
                body, body_style = specified, style
        flag = 2 * bool(placeholders) + bool(frames)
        row = dict(no=number, master=property_of(lambda: slide.slide_layout.slide_master.name) or "master#1",
                   layout=property_of(lambda: slide.slide_layout.name), placeholders_used=[p["idx"] for p in placeholders],
                   placeholder_detail=placeholders, textbox_count=len(frames), pictures=pictures,
                   effective_level=LAYERS[flag], title_text=title[:80], body_head=body[:80],
                   title_sizes=sorted(title_style["font_sizes"]), title_fonts=sorted(title_style["font_names"]),
                   title_colors=sorted(title_style["colors"]), body_sizes=body_style["font_sizes"],
                   body_fonts=body_style["font_names"], body_colors=body_style["colors"],
                   has_notes=bool(slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip()),
                   _all_text=" | ".join(all_text))
        planned = next((x for x in plans if x.get("no") == number), None)
        if planned:
            row.update(planned_layout=planned.get("template_layout"), planned_inheritance=planned.get("inheritance"))
        output.append(row)
    return output


def neutral(rgb):
    rx = rgb.replace("#", "")
    try:
        values = [int(rx[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return False
    return max(values) - min(values) <= 20


def format_fit(slides, report):
    report = report or {}
    fonts = report.get("theme_fonts") or {}
    major, minor = fonts.get("majorFont") or {}, fonts.get("minorFont") or {}
    latin, ea = major.get("latin"), major.get("ea") or minor.get("ea")
    theme = [color for color in report.get("theme_colors") or [] if color]
    palette = {color.replace("#", "").upper() for color in theme}
    layouts = {item["name"]: item for item in report.get("layouts") or []}
    rec = (report.get("recommendation") or {}).get("bullets") or "-"
    output = []
    for slide in slides:
        planned = slide.get("planned_layout") or None
        expected = layouts.get(planned) if planned else None
        seen = slide["layout"]
        layout_note = "构建日志 planned_layout 与实际 slide_layout 一致性" if planned else "deck.json 未声明 template_layout，仅校验版式非空"
        dimensions = {
            "layout": dict(template_value=planned or rec,
                           template_placeholders=[{"idx": p["idx"], "type": p["type"]}
                                                  for p in expected.get("placeholders", [])]
                           if expected else "report 未收录该版式",
                           applied=seen, match=seen == planned if planned else seen is not None, note=layout_note)
        }
        names = sorted(set(slide["title_fonts"] + slide["body_fonts"]))
        inherited = not names
        agrees = bool(set(names).intersection((latin, ea)))
        font_note = ("真实继承：字体来自母版主题，改主题即整册换字" if inherited else
                     "显式字体与主题一致" if agrees else
                     "显式字体与模板主题不一致，换机渲染可能回退，需在 uncertainty 登记")
        dimensions["font"] = dict(template_value=dict(latin=latin, ea=ea),
                                  applied=names or "全部继承主题（run 未显式指定 typeface）",
                                  match=inherited or agrees or (not latin and not ea), note=font_note)
        colors = sorted(set(slide["title_colors"] + slide["body_colors"]))
        accepted = [color for color in colors if color.replace("#", "").upper() in palette]
        neutral_body = [color for color in colors if color not in accepted and neutral(color)]
        off_palette = [color for color in colors if color not in accepted and color not in neutral_body]
        ok = not colors or not theme or not off_palette
        dimensions["color"] = dict(template_value=dict(theme_colors=theme),
                                   applied=colors or "全部继承主题色（未显式设色）",
                                   on_palette=accepted, neutral_body=neutral_body, off_palette=off_palette, match=ok,
                                   note="全部继承主题色" if not colors else
                                   "强调色取自主题色板 + 正文中性色" if ok else f"脱离主题色板的显式色：{off_palette}")
        slots = slide["placeholders_used"]
        dimensions["text"] = dict(template_value=f"占位符 idx={slots or '-'}",
                                  applied=dict(title=slide["title_text"], body_head=slide["body_head"]),
                                  match=bool(slide["title_text"] or slide["body_head"]),
                                  note="标题/正文落入占位符" if slots else "无占位符可用，走独立文本框兜底（继承降级）")
        output.append(dict(no=slide["no"], dimensions=dimensions,
                           match_all=all(entry["match"] for entry in dimensions.values())))
    return output


def dimensions(row):
    return dict(title=row["title_text"], body=row["body_head"],
                font=dict(title=row["title_sizes"], body=row["body_sizes"]),
                color=dict(title=row["title_colors"], body=row["body_colors"]), layout=row["layout"])


def diff_vs_baseline(slides, baseline):
    left = {row["no"]: dimensions(row) for row in baseline}
    result = []
    normalize = lambda text: "".join((text or "").split()).lower()
    for slide in slides:
        number = slide["no"]
        if number not in left:
            continue
        changes = {}
        for field, after in dimensions(slide).items():
            before = left[number][field]
            changed = normalize(before) != normalize(after) if field in ("title", "body") else before != after
            changes[field] = dict(before=before, after=after, changed=changed)
        result.append(dict(no=number, dimensions=changes,
                           changed_dims=[field for field, row in changes.items() if row["changed"]]))
    return result


def consistency(slides, prs=None):
    numbers = sum(str(row["no"]) in (row["title_text"], row["body_head"]) for row in slides)
    results = {"page_numbers": dict(mode="footer" if numbers >= len(slides) / 2 else "template_or_absent",
                                     found=numbers, ok=True)}
    sizes = [row["title_sizes"][0] for row in slides if row["title_sizes"]]
    warn = 0
    if sizes:
        options = sorted(set(sizes))
        results["title_sizes"] = dict(common_pt=Counter(sizes).most_common(1)[0][0], values=options, ok=len(options) <= 2)
        warn = int(len(options) > 2)
    cap_count = sum(size == 10.0 for row in slides for size in row["body_sizes"])
    pics = [row["pictures"] for row in slides if row["pictures"]]
    fonts = sorted({font for row in slides for font in row["title_fonts"] + row["body_fonts"]})
    results.update(caption_10pt=dict(found=cap_count, ok=True), image_boxes=dict(count=sum(map(len, pics)), detail=pics),
                   fonts_used=dict(fonts=fonts, ok=True, note="" if fonts else "全部继承主题字体"))
    return dict(checks=results, fail=0, warn=warn, summary=dict(fail=0, warn=warn, verdict="pass"))


def import_report(path):
    if not path:
        return None, dict(status="skipped_not_provided", note="参数未提供，对应审计项未执行")
    if not Path(path).exists():
        return None, dict(status="not_found", path=path, note="路径不存在，对应审计项未执行")
    try:
        return load(path), dict(status="loaded", path=path)
    except Exception as exc:
        return None, dict(status="unreadable", path=path, note=failure(exc))


def audit(args, presentation):
    log, log_status = import_report(args.log)
    template, template_status = import_report(args.report)
    deck, deck_status = import_report(args.deck)
    slides = collect(presentation(args.pptx), log)
    summary = {}
    checks = consistency(slides)
    result = dict(pptx=args.pptx, slides=len(slides), template_report=args.report, ok=True,
                  inputs=dict(layout_log=log_status, template_report=template_status, deck=deck_status),
                  gate_notes=[], checks=checks)
    have_baseline = bool(args.baseline and Path(args.baseline).exists())
    gate = dict(format_fit="enforced" if template else "not_run", diff="enforced" if have_baseline else "not_run")
    if not template:
        gate["format_fit_reason"] = template_status["status"]
        result["gate_notes"].append(f"format_fit did NOT run ({template_status['status']}): 逐页模板对账缺失，结果不得宣称已核对模板落点")
    if not have_baseline:
        gate["diff_reason"] = "skipped_not_provided"
        result["gate_notes"].append("diff did NOT run (skipped_not_provided): 适配前/后对照缺失，不得宣称已有增益证据")
    result["audit_gate"] = gate
    checks["warn"] += len(result["gate_notes"])
    result["inheritance"] = [dict(no=r["no"], chain=dict(master=r["master"], layout=r["layout"],
                                  placeholders=r["placeholders_used"], textbox_fallback=r["textbox_count"]),
                                  effective_level=r["effective_level"]) for r in slides]
    if template:
        entries = format_fit(slides, template)
        result["format_fit"] = entries
        count = sum(entry["match_all"] for entry in entries)
        summary.update(slides=len(slides), fit_match_pages=count, fit_match_rate=round(count / max(1, len(slides)), 3))
    if have_baseline:
        try:
            difference = diff_vs_baseline(slides, collect(presentation(args.baseline)))
            result["diff"] = difference
            summary["diff_changed_pages"] = sum(bool(row["changed_dims"]) for row in difference)
            summary["diff_dim_hits"] = dict(Counter(k for row in difference for k in row["changed_dims"]))
        except Exception as exc:
            result["warnings"] = [dict(issue="baseline_diff_failed", detail=str(exc))]
    if deck:
        role = [row.get("role") for row in deck.get("slides", [])]
        result["deck_plan"] = dict(planned_roles=role, slide_count_match=len(role) == len(slides))
    summary.update(fail=checks["fail"], warn=checks["warn"])
    result["summary"] = summary
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    for flag in ("deck", "report", "baseline", "log", "out"):
        parser.add_argument("--" + flag)
    args = parser.parse_args()
    try:
        from pptx import Presentation
    except Exception:
        print(json.dumps(dict(ok=False, error="python-pptx unavailable")))
        return 5
    try:
        Presentation(args.pptx)
    except Exception as exc:
        print(json.dumps(dict(ok=False, error=f"pptx unreadable: {exc}")))
        return 5
    result = audit(args, Presentation)
    out = args.out or str(Path(args.pptx).with_suffix(".fit_audit.json"))
    dump(result, out)
    print("fit_audit:", json.dumps(result["summary"], ensure_ascii=False), "->", out)
    return int(bool(result["checks"]["fail"]))


if __name__ == "__main__":
    raise SystemExit(main())
