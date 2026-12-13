"""Render the current SVG and audit object or pixel changes against a source copy."""

import argparse
import hashlib
import math
import re
import shutil
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops

from _browser import data_uri, offline_page
from _common import elements_by_id, file_hash, local_name, parse_svg, write_json

UNITS = {"": 1, "px": 1, "pt": 96 / 72, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96}
ADVANCED = {"marker", "pattern", "filter", "mask"}


def item_hashes(svg):
    index = elements_by_id(parse_svg(svg).getroot())
    result = {}
    for name, element in index.items():
        xml = ET.tostring(element, encoding="unicode")
        canonical = ET.canonicalize(xml).encode("utf-8")
        result[name] = hashlib.sha256(canonical).hexdigest()
    return result


def svg_page_size(root):
    viewbox = re.split(r"[\s,]+", root.get("viewBox", "").strip())
    dimensions = []
    for name, position in (("width", 2), ("height", 3)):
        value = root.get(name, "")
        match = re.fullmatch(r"([0-9]*\.?[0-9]+)(px|pt|pc|mm|cm|in)?", value)
        if match:
            pixels = float(match[1]) * UNITS[match[2] or ""]
        elif (not value or value.endswith("%")) and len(viewbox) == 4:
            pixels = float(viewbox[position])
        else:
            raise ValueError("Specify SVG dimensions or a viewBox")
        if not math.isfinite(pixels) or pixels <= 0:
            raise ValueError("SVG page needs positive finite dimensions")
        dimensions.append(pixels)
    return dimensions


def print_svg(svg, pdf, root):
    width, height = svg_page_size(root)
    for item in root.iter():
        if local_name(item) == "image":
            link = item.get("href") or item.get("{http://www.w3.org/1999/xlink}href", "")
            if link and not link.startswith(("data:", "#")):
                raise ValueError("Embed externally referenced SVG images before export")
    html = (
        "<style>"
        f"@page{{size:{width}px {height}px;margin:0}}"
        "*{margin:0;padding:0}"
        f"img{{display:block;width:{width}px;height:{height}px}}"
        "</style>"
        f'<img src="{data_uri(svg)}">'
    )
    with offline_page() as page:
        page.set_content(html, wait_until="load")
        if not page.locator("img").evaluate("image => image.complete && image.naturalWidth > 0"):
            raise ValueError("Chromium could not decode the SVG")
        page.pdf(path=str(pdf), prefer_css_page_size=True, print_background=True)


def to_pdf(svg, pdf):
    root = parse_svg(svg).getroot()
    inkscape = shutil.which("inkscape")
    if inkscape:
        subprocess.run([inkscape, str(svg), "--export-type=pdf", f"--export-filename={pdf}"], check=True)
        return "Inkscape"
    if any(local_name(node) in ADVANCED for node in root.iter()):
        try:
            print_svg(svg, pdf, root)
        except ImportError as error:
            raise RuntimeError("Install Chromium via Playwright or Inkscape to render advanced SVG") from error
        return "Chromium"
    try:
        import cairosvg
    except ImportError:
        import fitz

        with fitz.open(svg) as image:
            pdf.write_bytes(image.convert_to_pdf())
        return "MuPDF"
    cairosvg.svg2pdf(url=str(svg), write_to=str(pdf))
    return "CairoSVG"


def render(svg, pdf, png, dpi):
    engine = to_pdf(svg, pdf)
    subprocess.run(
        ["pdftoppm", "-f", "1", "-l", "1", "-singlefile", "-r", str(dpi), "-png",
         str(pdf), str(png.with_suffix(""))],
        check=True,
    )
    with Image.open(png) as image:
        pixels = image.convert("RGB")
        background = Image.new("RGB", pixels.size, "white")
        bounds = ImageChops.difference(pixels, background).getbbox()
        if bounds is None:
            raise ValueError("Rendered page contains no visible ink")
        return {"renderer": engine, "pixels": list(pixels.size), "ink_bounds": bounds}


def export(svg, output, dpi, before=None, protect=()):
    output.mkdir(parents=True, exist_ok=True)
    final = item_hashes(svg)
    png = output / f"{svg.stem}.png"
    pdf = output / f"{svg.stem}.pdf"
    report = {"source": str(svg), "sha256": file_hash(svg), "dpi": dpi, "editable_ids": sorted(final)}
    report.update(render(svg, pdf, png, dpi))
    if before is not None:
        original = item_hashes(before)
        shared = final.keys() & original.keys()
        report["added"] = sorted(final.keys() - original.keys())
        report["removed"] = sorted(original.keys() - final.keys())
        report["modified"] = sorted(name for name in shared if final[name] != original[name])
        report["protected_changes"] = [name for name in protect if name not in shared or name in report["modified"]]
        reference = output / "reference-render"
        reference.mkdir(exist_ok=True)
        old_png = reference / "before.png"
        render(before, reference / "before.pdf", old_png, dpi)
        with Image.open(old_png) as old, Image.open(png) as current:
            if old.size == current.size:
                delta = ImageChops.difference(old.convert("RGB"), current.convert("RGB"))
                report["changed_pixel_bounds"] = delta.getbbox()
                delta.save(reference / "difference.png")
            else:
                report["original_pixels"] = old.size
    write_json(output / "export-check.json", report)
    if report.get("protected_changes"):
        raise SystemExit("The protected SVG content changed")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("svg", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--before", type=Path)
    cli.add_argument("--dpi", type=int, default=200)
    cli.add_argument("--protect", action="append", default=[])
    args = cli.parse_args()
    if args.dpi <= 0:
        cli.error("DPI must be positive")
    export(args.svg, args.out, args.dpi, args.before, args.protect)


if __name__ == "__main__":
    main()
