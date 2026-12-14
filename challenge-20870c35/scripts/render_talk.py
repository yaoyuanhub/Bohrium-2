"""Export the final editable deck and record actual page review."""

import argparse
import importlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import REVIEW_CHECKS as TALK_CHECKS, load, publish, sha256, validate_reviews, write_json


class RenderError(Exception):
    pass


def versions():
    result = {key: shutil.which(key) for key in ("soffice", "libreoffice", "pdftoppm")}
    result.update(platform=platform.platform(), python=sys.version.split()[0])
    for key, name in (("python-pptx", "pptx"), ("pymupdf", "fitz"), ("Pillow", "PIL")):
        try:
            module = importlib.import_module(name)
            result[key] = str(getattr(module, "__version__", getattr(module, "VersionBind", "available")))
        except ImportError:
            result[key] = None
    return result


def run(command):
    process = subprocess.run(command, encoding="utf-8", errors="replace", capture_output=True, timeout=180)
    if process.returncode:
        raise RenderError(f"exporter returned {process.returncode}: {(process.stderr or process.stdout).strip()}")
    return dict(command=command, returncode=process.returncode, stdout=process.stdout[-4000:], stderr=process.stderr[-4000:])


def office_pdf(source, target, backend, executable):
    if backend == "libreoffice":
        if not executable:
            raise RenderError("LibreOffice was not discovered")
        with tempfile.TemporaryDirectory(prefix="lo-profile-") as profile:
            command = [str(executable), "--headless", f"-env:UserInstallation={Path(profile).as_uri()}",
                       "--convert-to", "pdf", "--outdir", str(target.parent), str(source)]
            receipt = run(command)
        produced = target.parent / (source.stem + ".pdf")
        if produced != target:
            produced.replace(target)
        return receipt
    if os.name != "nt":
        raise RenderError("PowerPoint COM export requires Windows")
    import pythoncom
    from win32com.client import DispatchEx
    app, presentation = None, None
    pythoncom.CoInitialize()
    try:
        app = DispatchEx("PowerPoint.Application")
        presentation = app.Presentations.Open(str(source), ReadOnly=True, WithWindow=False)
        presentation.SaveAs(str(target), 32)
    finally:
        try:
            if presentation is not None:
                presentation.Close()
            if app is not None:
                app.Quit()
        finally:
            pythoncom.CoUninitialize()
    return {"command": ["PowerPoint.COM", "Presentations.Open", "SaveAs(ppSaveAsPDF)"], "returncode": 0}


def python_pdf(source, target):
    import fitz
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    deck = Presentation(str(source))
    warnings = ["Limited Python renderer: master/theme, charts, SmartArt, fonts, animations, and Office line breaking can differ."]
    with fitz.open() as pdf:
        for number, slide in enumerate(deck.slides, 1):
            page = pdf.new_page(width=deck.slide_width / 12700, height=deck.slide_height / 12700)
            page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
            for shape in slide.shapes:
                try:
                    left, top, width, height = (value / 12700 for value in (shape.left, shape.top, shape.width, shape.height))
                    rect = fitz.Rect(left, top, left + width, top + height)
                    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                        page.insert_image(rect, stream=shape.image.blob, keep_proportion=True)
                        if any(getattr(shape, "crop_" + side) for side in ("left", "right", "top", "bottom")):
                            warnings.append(f"slide {number}: verify crop on {shape.name} against Office")
                    elif shape.has_text_frame and shape.text.strip():
                        fonts = [font.size.pt for paragraph in shape.text_frame.paragraphs
                                 for font in (paragraph.font, *(run.font for run in paragraph.runs)) if font.size]
                        amount = page.insert_textbox(rect, shape.text, fontsize=max(fonts, default=18), fontname="helv",
                                                     color=(.08, .08, .08), align=0)
                        if amount < 0:
                            warnings.append(f"slide {number}: text overflow in {shape.name}")
                    elif shape.has_table:
                        table = shape.table
                        row_height, cell_width = height / len(table.rows), width / len(table.columns)
                        for row in range(len(table.rows)):
                            for col in range(len(table.columns)):
                                cell = table.cell(row, col)
                                if cell.text.strip():
                                    x, y = left + col * cell_width, top + row * row_height
                                    page.insert_textbox(fitz.Rect(x, y, x + cell_width, y + row_height), cell.text, fontsize=12)
                    elif shape.has_chart:
                        warnings.append(f"slide {number}: chart {shape.name} needs an Office renderer")
                except Exception as exc:
                    warnings.append(f"slide {number}: could not render {shape.name}: {exc}")
        pdf.set_metadata(dict(title=source.stem, creator="render_talk.py", producer="PyMuPDF",
                              creationDate="D:20000101000000Z", modDate="D:20000101000000Z"))
        pdf.save(target, garbage=4, deflate=True)
    return {"command": ["python-pptx", "PyMuPDF", "write PDF from editable objects"], "returncode": 0}, warnings


def export_previews(pdf, folder, dpi, poppler):
    if poppler:
        prefix = folder / "page"
        record = run([poppler, "-png", "-r", str(dpi), str(pdf), str(prefix)])
        pages = sorted(folder.glob("page-*.png"), key=lambda page: int(page.stem.rsplit("-", 1)[-1]))
        for index, path in enumerate(pages, 1):
            path.replace(folder / f"slide-{index:03d}.png")
        return record, len(pages)
    import fitz
    with fitz.open(pdf) as doc:
        for index, page in enumerate(doc, 1):
            page.get_pixmap(dpi=dpi, alpha=False).save(folder / f"slide-{index:03d}.png")
        return {"command": ["PyMuPDF", f"render at {dpi} DPI", "write previews"], "returncode": 0}, len(doc)


def load_review(path, count, checks=TALK_CHECKS):
    if path is None:
        return []
    try:
        rows = load(path)["slides"]
        validate_reviews(rows, count)
    except (OSError, TypeError, KeyError, ValueError) as exc:
        raise RenderError(f"invalid review {path}: {exc}") from exc
    return rows


def export(args, report_path):
    tools = versions()
    source = args.pptx.resolve()
    if not source.is_file():
        raise RenderError(f"final PPTX does not exist: {source}")
    checks = load_review(args.review, args.expected_slides)
    executable = args.soffice or tools["soffice"] or tools["libreoffice"]
    backend = args.exporter if args.exporter != "auto" else ("libreoffice" if executable else "python")
    output = args.output_dir.resolve()
    with tempfile.TemporaryDirectory(prefix=".render-") as directory:
        stage = Path(directory)
        pdf, png = stage / "presentation.pdf", stage / "previews"
        png.mkdir()
        warnings = []
        if backend == "python":
            export_command, warnings = python_pdf(source, pdf)
        else:
            export_command = office_pdf(source, pdf, backend, executable)
        if not pdf.is_file() or not pdf.read_bytes().startswith(b"%PDF-"):
            raise RenderError("exporter did not write a genuine PDF")
        preview_command, count = export_previews(pdf, png, args.dpi, tools["pdftoppm"])
        if count != args.expected_slides:
            raise RenderError(f"rendered {count} pages but expected {args.expected_slides}")
        previews = sorted(png.glob("slide-*.png"))
        if not checks:
            checks = [dict(slide=n, status="unknown", observations="Export exists. Visual inspection has not been recorded.",
                           checks={name: "pass" if name == "export_consistency" else "unknown" for name in TALK_CHECKS})
                      for n in range(1, count + 1)]
        report = dict(status="pass" if all(row["status"] == "pass" for row in checks) else "review_required",
                      exporter=backend, tools=tools, commands=[export_command, preview_command],
                      warnings=sorted(set(warnings)), pptx_sha256=sha256(source), pdf_sha256=sha256(pdf),
                      pdf=pdf.name, previews=[path.relative_to(stage).as_posix() for path in previews], slides=checks,
                      limitations="Rendering and counts do not establish source accuracy. The Python exporter renders a subset of Office features.")
        staged_report = stage / "render_report.json"
        write_json(staged_report, report)
        destinations = [(pdf, output / pdf.name), (staged_report, report_path)]
        destinations.extend((path, output / path.relative_to(stage)) for path in previews)
        names = {path.name for path in previews}
        obsolete = [item for item in (output / "previews").glob("*.png") if item.name not in names]
        publish(destinations, obsolete)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pptx", type=Path, required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    cli.add_argument("--expected-slides", type=int, required=True)
    cli.add_argument("--exporter", choices=("auto", "libreoffice", "powerpoint", "python"), default="auto")
    cli.add_argument("--soffice", type=Path)
    cli.add_argument("--review", type=Path)
    cli.add_argument("--report", type=Path)
    cli.add_argument("--dpi", type=int, default=144)
    cli.add_argument("--require-reviewed", action="store_true")
    args = cli.parse_args()
    if args.expected_slides < 1 or args.dpi < 72:
        cli.error("slides must be positive and DPI at least 72")
    report_path = args.report or args.output_dir / "render_report.json"
    try:
        report = export(args, report_path)
    except Exception as exc:
        write_json(report_path, dict(status="fail", errors=[f"{type(exc).__name__}: {exc}"],
                                     tools=versions(), commands=[], slides=[], pptx=str(args.pptx)))
        print(f"RENDER ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"EXPORTED: {args.expected_slides} pages and PNGs, status={report['status']}")
    return int(args.require_reviewed and report["status"] != "pass")


if __name__ == "__main__":
    sys.exit(main())
