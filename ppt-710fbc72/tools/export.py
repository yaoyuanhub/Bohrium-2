"""Export to a fresh run directory. Callers must compare the actual pages."""
import argparse
import subprocess
import shutil
from pathlib import Path
from support import write, say, short

def choose(names):
    for key in names:
        item=shutil.which(key)
        if item:
            return key,item
    return None,None

def pdf_stage(src,d,events):
    name,tool=choose(("soffice","libreoffice","loffice"))
    if not tool:
        for path in (r"C:\Program Files\LibreOffice\program\soffice.exe",
                     r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
                     "/usr/bin/soffice","/usr/local/bin/soffice","/opt/libreoffice/program/soffice"):
            if Path(path).is_file():
                name,tool="soffice",path
                break
    pdf=d/(src.stem+".pdf")
    event=dict(step="pdf",tool=name or "soffice",ok=False)
    events.append(event)
    if tool:
        try:
            job=subprocess.run([tool,"--headless","--norestore","--convert-to","pdf","--outdir",str(d),str(src.resolve())],
                               capture_output=True,timeout=180)
            event.update(returncode=job.returncode,ok=pdf.is_file())
            if job.stderr:
                event["note"]=job.stderr.decode("utf8","replace")[:300]
            if pdf.is_file():
                return pdf
        except Exception as exc:
            event["note"]=short(exc)
    else:
        event["note"]="office backend not found"
    event=dict(step="pdf",tool="powerpoint-com",ok=False)
    events.append(event)
    deck=None
    try:
        from win32com.client import Dispatch
        app=Dispatch("PowerPoint.Application")
        deck=app.Presentations.Open(str(src.resolve()),ReadOnly=True,WithWindow=False)
        deck.SaveAs(str(pdf.resolve()),32)
        event["ok"]=pdf.is_file()
        if pdf.is_file():
            return pdf
    except Exception as exc:
        event["note"]=short(exc)[:200]
    finally:
        if deck is not None:
            deck.Close()
    return None

def raster(pdf,events):
    key,tool=choose(("pdftoppm","mutool","gs"))
    prefix=str(pdf.with_suffix(""))
    if tool:
        args={"pdftoppm":["-png","-r","110",str(pdf),prefix],
              "mutool":["draw","-o",prefix+"-page%d.png","-r","110",str(pdf)],
              "gs":["-sDEVICE=png16m","-r110","-o",prefix+"-page-%03d.png",str(pdf)]}
        event=dict(step="png",tool=key,ok=False,count=0)
        events.append(event)
        try:
            result=subprocess.run([tool,*args[key]],capture_output=True,timeout=180)
            images=sorted(str(p) for p in pdf.parent.iterdir() if p.is_file() and p.name.startswith(pdf.stem) and p.suffix==".png")
            event.update(returncode=result.returncode,ok=bool(images),count=len(images))
            if images:
                return images,key
            event["note"]=result.stderr.decode("utf-8","replace")[:300]
        except Exception as exc:
            event["note"]=short(exc)
    event=dict(step="png",tool="fitz",ok=False,count=0)
    events.append(event)
    images=[]
    try:
        import fitz
        with fitz.open(str(pdf)) as doc:
            for i,page in enumerate(doc,1):
                dest=prefix+"-%02d.png"%i
                page.get_pixmap(dpi=110).save(dest)
                images.append(dest)
        event.update(ok=bool(images),count=len(images))
        return images,"fitz" if images else None
    except Exception as exc:
        event["note"]=short(exc)
        return [],None

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx",type=Path)
    ap.add_argument("--outdir",type=Path)
    ap.add_argument("--log",type=Path)
    a=ap.parse_args()
    d=a.outdir or a.pptx.with_name(a.pptx.stem+"_previews")
    d.mkdir(parents=True,exist_ok=True)
    steps=[]
    pdf=pdf_stage(a.pptx,d,steps)
    images,tool=raster(pdf,steps) if pdf else ([],None)
    status="ok" if pdf and images else "pdf_only_no_png" if pdf else "no_renderer"
    result=dict(pdf=str(pdf) if pdf else None,pngs=images,png_tool=tool,sizes_bytes={"pdf":pdf.stat().st_size} if pdf else {})
    log=a.log or d/"render_log.json"
    write(log,dict(pptx=str(a.pptx),outdir=str(d),steps=steps,status=status,result=result))
    say(status=status,pdf=result["pdf"],pngs=len(images),log=str(log))
    return {"ok":0,"pdf_only_no_png":2,"no_renderer":3}[status]

if __name__=="__main__":
    raise SystemExit(main())
