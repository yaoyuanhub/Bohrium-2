"""Headless PDF conversion and PNG export with recorded fallbacks."""
import argparse
import glob
import os
from pathlib import Path
import shutil
import subprocess

from common import dump, print_json

SOFFICE_LOCATIONS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice", "/usr/local/bin/soffice", "/opt/libreoffice/program/soffice",
)


def which_any(names):
    return next((p for name in names if (p := shutil.which(name))), None)


def soffice_pdf(pptx, directory):
    command = which_any(("soffice", "libreoffice", "loffice"))
    if command is None:
        command = next((item for item in SOFFICE_LOCATIONS if Path(item).exists()), None)
    if command is None:
        return None, "no soffice/libreoffice binary"
    args = [command, "--headless", "--norestore", "--convert-to", "pdf",
            "--outdir", directory, os.path.abspath(pptx)]
    try:
        result = subprocess.run(args, capture_output=True, timeout=180, text=True)
        pdf = os.path.join(directory, Path(pptx).stem + ".pdf")
        if os.path.exists(pdf):
            return pdf, f"soffice ok (rc={result.returncode})"
        return None, f"soffice rc={result.returncode} stderr={(result.stderr or '')[:300]}"
    except Exception as error:
        return None, f"soffice failed: {error}"


def pngs_from_pdf(pdf, directory, stem):
    executable = which_any(("pdftoppm", "mutool", "gs"))
    if executable:
        name = os.path.basename(executable)
        prefix = os.path.join(directory, stem)
        commands = {
            "pdftoppm": ["-png", "-r", "110", pdf, prefix],
            "mutool": ["draw", "-o", prefix + "-page%d.png", "-r", "110", pdf],
        }
        args = commands.get(name, ["-sDEVICE=png16m", "-r110", "-o", prefix + "-page-%03d.png", pdf])
        try:
            subprocess.run([executable, *args], capture_output=True, timeout=180)
            outputs = sorted(glob.glob(prefix + "*.png"))
            if outputs:
                return outputs, name
        except Exception:
            pass
    try:
        import fitz
        outputs = []
        with fitz.open(pdf) as document:
            for page_number, page in enumerate(document, 1):
                address = os.path.join(directory, f"{stem}-{page_number:02d}.png")
                page.get_pixmap(dpi=110).save(address)
                outputs.append(address)
        return outputs, "pymupdf"
    except Exception:
        return [], None


def render_file(filename, directory):
    Path(directory).mkdir(parents=True, exist_ok=True)
    stem = Path(filename).stem
    pdf, note = soffice_pdf(filename, directory)
    steps = [dict(step="pdf", tool="soffice", ok=bool(pdf), note=note)]
    if not pdf:
        try:
            from win32com.client import Dispatch
            application = Dispatch("PowerPoint.Application")
            slides = application.Presentations.Open(os.path.abspath(filename), WithWindow=False)
            candidate = os.path.join(directory, stem + ".pdf")
            try:
                slides.SaveAs(candidate, 32)
            finally:
                slides.Close()
            pdf = candidate if Path(candidate).exists() else None
            steps.append(dict(step="pdf", tool="powerpoint-com", ok=bool(pdf)))
        except Exception as error:
            steps.append(dict(step="pdf", tool="powerpoint-com", ok=False, note=str(error)[:200]))
    pngs, producer = [], None
    if pdf:
        pngs, producer = pngs_from_pdf(pdf, directory, stem)
        steps.append(dict(step="png", tool=producer or "none", ok=bool(pngs), count=len(pngs)))
    state = "ok" if pdf and pngs else ("pdf_only_no_png" if pdf else "no_renderer")
    log = dict(pptx=filename, outdir=directory, steps=steps, status=state,
               result=dict(pdf=pdf, pngs=pngs, png_tool=producer, sizes_bytes={"pdf": os.path.getsize(pdf)} if pdf else {}))
    return log


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pptx")
    parser.add_argument("--outdir")
    parser.add_argument("--log")
    args = parser.parse_args()
    directory = args.outdir or str(Path(args.pptx).with_suffix("")) + "_previews"
    log = render_file(args.pptx, directory)
    output = args.log or os.path.join(directory, "render_log.json")
    dump(log, output)
    print_json(dict(status=log["status"], pdf=log["result"]["pdf"], pngs=len(log["result"]["pngs"]), log=output))
    return {"ok": 0, "pdf_only_no_png": 2, "no_renderer": 3}[log["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
