#!/usr/bin/env python3
"""Describe the slides, layouts and placeholders of a PowerPoint file."""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

EMU_PER_INCH = 914400.0
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"


def emu_to_in(val: int | None) -> float | None:
    return round(val / EMU_PER_INCH, 3) if val is not None else None


def _shape_info(shape):
    placeholder = shape.placeholder_format
    record = dict(idx=placeholder.idx, type=str(placeholder.type), name=shape.name)
    for axis in ("left", "top", "width", "height"):
        record[axis + "_in"] = emu_to_in(getattr(shape, axis))
    return record


def _existing(slide, number):
    title = slide.shapes.title
    return dict(index=number, layout_name=slide.slide_layout.name if slide.slide_layout else None,
                title=title.text.strip() if title and title.has_text_frame else "",
                shapes_count=len(slide.shapes))


def inspect_with_pptx(pptx_path: Path) -> dict:
    from pptx import Presentation

    deck = Presentation(str(pptx_path))
    description = dict(parser="python-pptx", file=str(pptx_path),
                       slide_width_in=emu_to_in(deck.slide_width),
                       slide_height_in=emu_to_in(deck.slide_height),
                       existing_slides_count=len(deck.slides),
                       existing_slides=[_existing(slide, n) for n, slide in enumerate(deck.slides, 1)],
                       masters=[])
    for n, master in enumerate(deck.slide_masters):
        layouts = [dict(layout_index=i, name=layout.name,
                        placeholders=[_shape_info(shape) for shape in layout.placeholders])
                   for i, layout in enumerate(master.slide_layouts)]
        description["masters"].append(dict(master_index=n, layouts=layouts))
    return description


def _layout_record(package, member):
    root = ET.fromstring(package.read(member))
    content = root.find(_P + "cSld")
    name = Path(member).stem if content is None else content.get("name", Path(member).stem)
    placeholders = []
    for shape in root.iterfind(".//" + _P + "sp"):
        marker = shape.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
        if marker is None:
            continue
        label = shape.find(f"{_P}nvSpPr/{_P}cNvPr")
        placeholders.append(dict(idx=int(marker.get("idx", "0")), type=marker.get("type", "body"),
                                 name=label.get("name", "") if label is not None else ""))
    return dict(file=member, name=name, placeholders=placeholders)


def inspect_with_stdlib(pptx_path: Path) -> dict:
    output = dict(parser="stdlib-xml", file=str(pptx_path), slide_width_in=None,
                  slide_height_in=None, existing_slides_count=0, layouts=[])
    with zipfile.ZipFile(pptx_path) as package:
        names = package.namelist()
        main_part = "ppt/presentation.xml"
        if main_part in names:
            contents = ET.fromstring(package.read(main_part))
            size = contents.find(_P + "sldSz")
            if size is not None:
                for field, attr in (("slide_width_in", "cx"), ("slide_height_in", "cy")):
                    raw = size.get(attr)
                    output[field] = emu_to_in(int(raw)) if raw else None
            output["existing_slides_count"] = len(contents.findall(f"{_P}sldIdLst/{_P}sldId"))
        layouts = sorted(name for name in names
                         if name.startswith("ppt/slideLayouts/slideLayout") and name.endswith(".xml"))
        output["layouts"] = [_layout_record(package, item) for item in layouts]
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="提取模板 PPTX 布局与占位符结构")
    parser.add_argument("template", help="模板或起始 PPTX 路径")
    parser.add_argument("-o", "--output", help="输出 JSON 路径（不传则打印到标准输出）")
    options = parser.parse_args()
    source = Path(options.template)
    if not source.exists():
        print(f"[FAIL] 模板文件不存在: {source}", file=sys.stderr)
        return 2
    try:
        result = inspect_with_pptx(source)
    except ImportError:
        result = inspect_with_stdlib(source)
    except Exception as problem:
        print(f"[FAIL] 解析 PPTX 失败: {problem}", file=sys.stderr)
        return 1
    content = json.dumps(result, indent=2, ensure_ascii=False)
    if options.output:
        destination = Path(options.output)
        destination.parent.mkdir(exist_ok=True, parents=True)
        destination.write_text(content + "\n", encoding="utf-8")
        print(f"[PASS] 模板测绘完成 ({result['parser']}): {destination}")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
