"""Read real theme parts and placeholder geometry from a presentation."""
import argparse
import json
from xml.etree import ElementTree as XML
from zipfile import ZipFile

from common import DRAWING, EMU, PROBE_LAYOUTS, dump, failure, match_layout, placeholder_type, print_json, shape_box


def theme_report(filename):
    ns = {"a": DRAWING}
    with ZipFile(filename) as pptx:
        entry = next((name for name in pptx.namelist() if "theme" in name and name.endswith(".xml")), None)
        if entry is None:
            return {}
        root = XML.fromstring(pptx.read(entry).decode("utf-8", errors="replace"))
    fonts = {}
    for name in ("majorFont", "minorFont"):
        node = root.find(f".//a:{name}", ns)
        if node is not None:
            fonts[name] = {lang: item.get("typeface") if item is not None else None
                           for lang in ("latin", "ea") for item in [node.find(f"a:{lang}", ns)]}
    colors = []
    for index in range(1, 7):
        node = root.find(f".//a:accent{index}/a:srgbClr", ns)
        colors.append(node.get("val") if node is not None else None)
    return {"theme_fonts": fonts, "theme_colors": colors}


def inspect(prs, filename):
    layouts = []
    for layout in prs.slide_layouts:
        slots = []
        for ph in layout.placeholders:
            try:
                bounds = dict(zip("xywh", shape_box(ph, 2)))
            except (AttributeError, TypeError, ValueError):
                bounds = None
            slots.append(dict(idx=ph.placeholder_format.idx, type=placeholder_type(ph), name=ph.name, geom=bounds))
        layouts.append(dict(name=layout.name, placeholders=slots))
    report = {"template": filename, "ok": True,
              "slide_size": {"w_in": round(prs.slide_width / EMU, 3), "h_in": round(prs.slide_height / EMU, 3)},
              "masters": len(prs.slide_masters), "layouts": layouts}
    try:
        report.update(theme_report(filename))
    except Exception as exc:
        report["theme_note"] = f"theme parse failed: {exc}"
    report["recommendation"] = {kind: (match_layout(layouts, words) or {}).get("name")
                                for kind, words in PROBE_LAYOUTS.items()}
    warnings = []
    if not layouts:
        warnings.append("no layouts found; template may be corrupt")
    if not any(row["placeholders"] for row in layouts):
        warnings.append("no placeholders in any layout; slot filling impossible, use standalone boxes over cloned template")
    report["warnings"] = warnings
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("template")
    parser.add_argument("--out")
    args = parser.parse_args()
    out = args.out or "template_report.json"
    try:
        from pptx import Presentation
    except Exception:
        print_json({"ok": False, "error": "python-pptx unavailable"})
        return 5
    try:
        prs = Presentation(args.template)
    except Exception as exc:
        report = dict(template=args.template, ok=False, error=failure(exc), fallback="academic_default_layouts",
                      warnings=["template_unusable"])
        dump(report, out)
        print_json(dict(ok=False, error=report["error"], fallback=report["fallback"], out=out))
        return 0
    report = inspect(prs, args.template)
    dump(report, out)
    print("template probe:", len(report["layouts"]), "layouts, fonts:",
          json.dumps(report.get("theme_fonts", {}), ensure_ascii=False), "->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
