"""Extract source text by page and retain the original raster evidence."""
import argparse
from pathlib import Path
import shutil
import subprocess

from common import dump, print_json

MIN_SIZE_DEFAULT = 180


def extract_with_fitz(pdf, outdir, min_size):
    import fitz

    image_dir = Path(outdir, "figures")
    image_dir.mkdir(parents=True, exist_ok=True)
    records = []
    count = 0
    with fitz.open(pdf) as document:
        for index, page in enumerate(document, 1):
            text = page.get_text("text")
            images = []
            for ordinal, descriptor in enumerate(page.get_images(full=True), 1):
                try:
                    pixmap = fitz.Pixmap(document, descriptor[0])
                    if min(pixmap.width, pixmap.height) < min_size:
                        continue
                    if pixmap.n - pixmap.alpha > 3:
                        pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
                    count += 1
                    filename = f"fig_p{index}_{ordinal}.png"
                    pixmap.save(image_dir / filename)
                    images.append(dict(file="figures/" + filename, w=pixmap.width, h=pixmap.height, page=index))
                except Exception:
                    continue
            records.append(dict(page=index, chars=len(text),
                                images=sorted(images, key=lambda row: -row["w"] * row["h"])))
        pages = document.page_count
    return dict(tool="pymupdf", pages=pages, text_file="paper_text.txt", pages_meta=records,
                figures_total=count, scanned=pages > 0 and all(row["chars"] < 40 for row in records))


def extract_with_pdftotext(pdf, outdir):
    executable = shutil.which("pdftotext")
    if not executable:
        return None
    destination = Path(outdir, "paper_text.txt")
    result = subprocess.run([executable, "-layout", pdf, str(destination)], capture_output=True, timeout=120)
    if result.returncode or not destination.is_file():
        return None
    content = destination.read_text(encoding="utf-8", errors="replace")
    pages = content.count("\f") + 1
    return dict(tool="pdftotext", pages=pages, text_file=destination.name, pages_meta=[],
                figures_total=0, scanned=len(content) < 400 and pages <= 3,
                note="no figure extraction without PyMuPDF; render pages instead")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--outdir", default="extracted")
    parser.add_argument("--min-size", type=int, default=MIN_SIZE_DEFAULT)
    args = parser.parse_args()
    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    detail = None
    try:
        result = extract_with_fitz(args.pdf, args.outdir, args.min_size)
    except Exception as first:
        detail = f"fitz failed: {first}"
        try:
            result = extract_with_pdftotext(args.pdf, args.outdir)
        except Exception as second:
            detail += f" | pdftotext failed: {second}"
            result = None
    if result is None:
        print_json(dict(ok=False, error=detail or "no extractor available"))
        return 4
    dump(dict(ok=True, **result), Path(args.outdir, "manifest.json"))
    print_json(dict(ok=True, tool=result["tool"], pages=result["pages"], figures=result["figures_total"],
                    scanned=result["scanned"], outdir=args.outdir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
