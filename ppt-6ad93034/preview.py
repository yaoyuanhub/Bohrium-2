"""A real Office conversion only. Use a fresh destination per revision."""
import os
import shutil
import subprocess
from pptx import Presentation

COM = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
    $doc = $app.Presentations.Open($env:SLIDE_SOURCE, -1, 0, 0)
    try { $doc.SaveAs($env:SLIDE_PDF, 32) }
    finally { $doc.Close() }
} finally {
    if ($app.Presentations.Count -eq 0) { $app.Quit() }
}
"""


def convert(source, dest, pdf):
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if executable:
        profile = (dest / ".lo-profile").as_uri()
        subprocess.run([executable, "-env:UserInstallation=" + profile, "--headless",
                        "--convert-to", "pdf", "--outdir", str(dest), str(source)],
                       stdout=subprocess.DEVNULL, check=True, timeout=180)
    elif os.name == "nt":
        env = dict(os.environ, SLIDE_SOURCE=str(source), SLIDE_PDF=str(pdf))
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", COM],
                       env=env, check=True, timeout=180)
    else:
        raise RuntimeError("no Office renderer found on PATH")


def render(source, dest):
    source, dest = source.resolve(), dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    pdf = dest / (source.stem + ".pdf")
    convert(source, dest, pdf)
    if not pdf.is_file():
        raise FileNotFoundError(f"missing output PDF: {pdf}")
    try:
        import fitz
        with fitz.open(str(pdf)) as doc:
            count = len(Presentation(str(source)).slides)
            if len(doc) != count:
                raise ValueError(f"page count mismatch: PDF={len(doc)}, PPTX={count}")
            for i, page in enumerate(doc, 1):
                page.get_pixmap(matrix=fitz.Matrix(1.4, 1.4), alpha=False).save(
                    str(dest / f"slide-{i:02d}.png"))
    except ImportError:
        pass
    return dict(status="rendered", pdf=str(pdf))
