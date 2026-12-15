"""Inventory page text and extract eligible embedded images without selecting evidence."""
import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from support import write, say, short

def primary(pdf,folder,limit):
    import fitz
    (folder/"figures").mkdir(exist_ok=True)
    total=0
    pages=[]
    errors=[]
    with fitz.open(pdf) as source:
        for n,p in enumerate(source,1):
            images=[]
            chars=len(p.get_text("text"))
            for j,asset in enumerate(p.get_images(full=True),1):
                try:
                    pix=fitz.Pixmap(source,asset[0])
                    if min(pix.width,pix.height)<limit:
                        continue
                    if pix.n-pix.alpha>3:
                        pix=fitz.Pixmap(fitz.csRGB,pix)
                    total+=1
                    path="figures/fig_p%d_%d.png"%(n,j)
                    pix.save(str(folder/path))
                    images.append(dict(file=path,w=pix.width,h=pix.height,page=n))
                except Exception as exc:
                    errors.append(dict(page=n,resource=j,error=short(exc)))
            images.sort(key=lambda img:-(img["w"]*img["h"]))
            pages.append(dict(page=n,chars=chars,images=images))
    result=dict(ok=True,tool="pymupdf",pages=len(pages),text_file="paper_text.txt",
                pages_meta=pages,figures_total=total,scanned=bool(pages) and all(p["chars"]<40 for p in pages))
    if errors:
        result["image_errors"]=errors
    return result

def backup(pdf,folder,note):
    tool=shutil.which("pdftotext")
    if not tool:
        raise FileNotFoundError("pdftotext")
    path=folder/"paper_text.txt"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        temp=Path(tmp)/path.name
        result=subprocess.run([tool,"-layout",pdf,str(temp)],timeout=120,capture_output=True)
        if result.returncode or not temp.is_file():
            raise RuntimeError("pdftotext rc=%d "%result.returncode+result.stderr.decode("utf8","replace")[:160])
        raw=temp.read_text(encoding="utf8",errors="replace")
        os.replace(temp,path)
    count=raw.count("\f")+1
    return dict(ok=True,tool="pdftotext",pages=count,text_file=path.name,pages_meta=[],figures_total=0,
                scanned=len(raw)<400 and count<=3,note="text only. PyMuPDF: "+note)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf")
    ap.add_argument("--outdir",type=Path,default=Path("extracted"))
    ap.add_argument("--min-size",type=int,default=180)
    a=ap.parse_args()
    a.outdir.mkdir(exist_ok=True,parents=True)
    try:
        result=primary(a.pdf,a.outdir,a.min_size)
    except Exception as exc:
        try:
            result=backup(a.pdf,a.outdir,short(exc))
        except Exception as err:
            result=dict(ok=False,error=short(exc)+" | "+short(err))
    write(a.outdir/"manifest.json",result)
    if result["ok"]:
        say(ok=True,tool=result["tool"],pages=result["pages"],figures=result["figures_total"],
            scanned=result["scanned"],outdir=str(a.outdir))
        return 0
    say(**result)
    return 4

if __name__=="__main__":
    raise SystemExit(main())
