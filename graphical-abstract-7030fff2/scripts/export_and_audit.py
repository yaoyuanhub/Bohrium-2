"""Export and inspect publication graphics with explicit backend evidence."""
from __future__ import annotations
import argparse
from itertools import combinations
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

from PIL import Image
import numpy as np

from edit_ga_svg import name, parse_svg
from ga_common import PRESETS, number, report, save, svg_length, viewbox


def command(args,timeout=28):
    process=subprocess.run(list(map(str,args)),capture_output=True,timeout=timeout,encoding="utf-8",errors="replace")
    if process.returncode:
        raise RuntimeError(process.stderr.strip())


def fitz_pdf(src,dest):
    import fitz
    from svg_integrity import for_preview
    view=for_preview(src)
    with (fitz.open(stream=view,filetype="svg") if view else fitz.open(src)) as document:
        dest.write_bytes(document.convert_to_pdf())


def fitz_png(src,dest,dpi):
    import fitz
    from svg_integrity import for_preview
    view=for_preview(src) if Path(src).suffix.lower()==".svg" else None
    with (fitz.open(stream=view,filetype="svg") if view else fitz.open(src)) as document:
        document[0].get_pixmap(dpi=dpi,alpha=False).save(dest)


def pdf_browser(exe,src,dest):
    root=parse_svg(src).getroot()
    _,_,w,h=viewbox(root)
    width=svg_length(root.get("width"),"mm") or w*25.4/96
    height=svg_length(root.get("height"),"mm") or h*25.4/96
    from lxml import etree
    page=dest.parent/"figure.html"
    vector=etree.tostring(root,encoding="unicode")
    css=f"@page{{size:{width}mm {height}mm;margin:0}}html,body{{margin:0}}svg{{display:block}}"
    page.write_text("<!doctype html><meta charset=utf-8><style>"+css+"</style>"+vector,encoding="utf-8")
    command([exe,"--headless","--disable-gpu","--no-pdf-header-footer","--print-to-pdf-no-header",
             f"--user-data-dir={dest.parent/'profile'}",f"--print-to-pdf={dest}",page.as_uri()])


def export_one(kind,src,dest,dpi,pdf=None,png=None):
    display_path=str(dest)
    src,dest=Path(src),dest.resolve()
    dest.parent.mkdir(parents=True,exist_ok=True)
    attempts=[]
    backend_list=[]
    def add(*items):
        backend_list.append(items)

    rsvg,ink,chrome,office,gs,pdftoppm,pdftops=[next((shutil.which(n) for n in names if shutil.which(n)),None) for names in (
        ("rsvg-convert",),("inkscape",),("chromium","chromium-browser","google-chrome","msedge"),
        ("soffice","libreoffice"),("gs",),("pdftoppm",),("pdftops",))]
    pdf_exists=pdf is not None and pdf.is_file()
    if kind in {"pdf","png"}:
        if rsvg:
            options=["-f",kind] if kind=="pdf" else ["-z",round(max(1,dpi/96),3)]
            add("rsvg-convert",lambda temp:command([rsvg,*options,"-o",temp,src]))
        if ink:
            add("inkscape",lambda temp:command([ink,src,f"--export-type={kind}",f"--export-filename={temp}",
                                                  f"--export-dpi={dpi}"]))
        def cairo(temp):
            import cairosvg
            if kind=="pdf":
                cairosvg.svg2pdf(url=str(src),write_to=str(temp))
            else:
                cairosvg.svg2png(url=str(src),write_to=str(temp),scale=max(1,dpi/96))
        add("cairosvg",cairo)
    if kind=="pdf":
        if chrome:
            add("chromium",lambda temp:pdf_browser(chrome,src,temp))
        add("pymupdf",lambda temp:fitz_pdf(src,temp))
        if office:
            def convert_office(temp):
                command([office,"--headless",f"-env:UserInstallation={(temp.parent/'office').as_uri()}",
                         "--convert-to","pdf","--outdir",temp.parent,src],timeout=55)
                candidate=temp.parent/(src.stem+".pdf")
                if candidate!=temp:
                    candidate.replace(temp)
            add("libreoffice",convert_office)
    if kind=="png":
        source=pdf if pdf_exists else src
        add("pymupdf("+source.suffix[1:]+")",lambda temp:fitz_png(source,temp,dpi))
        if pdftoppm and pdf_exists:
            add("pdftoppm",lambda temp:command([pdftoppm,"-png","-singlefile","-r",dpi,pdf,temp.with_suffix("")]))
    if kind=="tiff" and png is not None and png.is_file():
        def tiff(temp):
            with Image.open(png) as source:
                source.convert("RGB").save(temp,format="TIFF",compression="tiff_lzw",dpi=(dpi,dpi))
        add("pillow_lzw",tiff)
    if kind=="eps":
        if ink:
            add("inkscape",lambda temp:command([ink,src,"--export-type=eps",f"--export-filename={temp}"]))
        if pdftops and pdf_exists:
            add("pdftops",lambda temp:command([pdftops,"-eps",pdf,temp]))
        if gs and pdf_exists:
            add("ghostscript",lambda temp:command([gs,"-q","-dSAFER","-dBATCH","-dNOPAUSE","-dNOCACHE",
                                                   "-sDEVICE=eps2write",f"-sOutputFile={temp}",pdf]))
    with TemporaryDirectory(prefix="ga-render-") as workspace:
        temp=Path(workspace)/("render."+kind)
        for method,render in backend_list:
            try:
                temp.unlink(missing_ok=True)
                render(temp)
                if not temp.is_file() or temp.stat().st_size<=200:
                    raise ValueError("Empty or missing output")
                if kind=="png":
                    with Image.open(temp) as image:
                        updated=image.copy()
                    updated.save(temp,format="PNG",dpi=(dpi,dpi))
                save(dest,temp.read_bytes())
                result=dict(ok=True,backend=method,path=display_path)
                if kind in ("png","tiff"):
                    result["dpi"]=dpi
                if kind=="tiff":
                    result.update(color_space="RGB",file_bytes=dest.stat().st_size)
                else:
                    result["attempts"]=attempts
                return result
            except (ImportError,OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
                attempts.append(dict(backend=method,error=str(exc)))
    if kind=="tiff":
        return dict(ok=False,backend=None,error=attempts[-1]["error"] if attempts else f"PNG source missing: {png}")
    failed=dict(ok=False,backend=None,path=None)
    if kind=="png":
        failed["dpi"]=dpi
    failed["attempts"]=attempts
    return failed


def checked(ok,detail,failure="WARN",**extra):
    return dict(status="PASS" if ok else failure,**extra,detail=detail)


def measure_rect(node):
    values=[number(node.get(key)) for key in ("x","y","width","height")]
    if all(v is not None for v in values):
        return values
    return None


def entity_overlaps(records):
    result=[]
    for (a,aa,ap),(b,bb,bp) in combinations(records,2):
        if ap is bp:
            width=min(aa[0]+aa[2],bb[0]+bb[2])-max(aa[0],bb[0])
            height=min(aa[1]+aa[3],bb[1]+bb[3])-max(aa[1],bb[1])
            if min(width,height)>1:
                result.append(f"{a}<->{b} ({width:.1f}x{height:.1f})")
    return result


def audit_svg(src,preset):
    root=parse_svg(src).getroot()
    raw_box=root.get("viewBox","").strip()
    coords=[number(part) for part in re.split(r"[\s,]+",raw_box)]
    has_box=len(coords)==4 and None not in coords and min(coords[2:])>0
    x,y,w,h=coords if has_box else (0,0,1,1)
    nodes=[n for n in root.iter() if name(n)]
    text=[n for n in nodes if name(n)=="text" and "".join(n.itertext()).strip()]
    groups=[n.get("id") for n in root if name(n)=="g" and n.get("id")]
    images=[n for n in nodes if name(n)=="image"]
    tagged=sum(bool(n.get("data-source-ref")) for n in nodes)
    meta=any(name(n)=="metadata" for n in nodes)
    legend=any("legend" in (n.get("id") or "").lower() for n in nodes)
    font_values=[]
    stroke_values=[]
    outside=[]
    entity=[]
    def get_value(node,key):
        match=re.search(r"[+-]?(?:\d*\.\d+|\d+)",node.get(key,""))
        return float(match[0]) if match else None
    for n in nodes:
        size=get_value(n,"font-size") if name(n)=="text" else None
        if size is not None:
            font_values.append(size)
        stroke=get_value(n,"stroke-width")
        if stroke is not None and stroke>0:
            stroke_values.append(stroke)
        if (not has_box or name(n)!="rect" or n.get("id")=="canvas-bg" or
            any(a is not root and (name(a)=="svg" or a.get("transform")) for a in [n,*n.iterancestors()])):
            continue
        b=measure_rect(n)
        if b and (b[0]<x-3 or b[1]<y-3 or b[0]+b[2]>x+w+3 or b[1]+b[3]>y+h+3):
            outside.append(n.get("id") or f"rect({b[0]},{b[1]})")
    for n in nodes:
        parent=n.getparent()
        if parent is None or parent.get("id")!="layer-nodes" or parent.getparent() is not root:
            continue
        rectangle=next((child for child in n if name(child)=="rect"),None)
        b=measure_rect(rectangle) if rectangle is not None else None
        if b is not None:
            entity.append((n.get("id") or "node",b,root))
    overlap=entity_overlaps(entity)
    min_font=min(font_values,default=None)
    min_stroke=min(stroke_values,default=None)
    checks={
      "svg_xml_valid":checked(has_box,f"viewBox={raw_box!r}, width={root.get('width')!r}, height={root.get('height')!r}" if has_box else "Missing or invalid viewBox."),
      "editable_text_present":checked(bool(text),f"{len(text)} editable <text> element(s) found.","FAIL"),
      "semantic_layers_present":checked(len(groups)>=2,f"{len(groups)} named top-level <g> layer(s): {groups[:10]}"),
      "no_raster_fake":checked(not images,f"Found {len(images)} <image> element(s)." if images else "Zero embedded raster <image> elements."),
      "provenance_traceability":checked(tagged>0 or meta,f"metadata_block={meta}, data-source-ref_elements={tagged}"),
      "bbox_within_viewbox":checked(not outside,f"Elements outside viewBox: {outside[:10]}" if outside else "All measured elements inside viewBox.","FAIL"),
      "node_overlap_check":checked(not overlap,f"Overlapping nodes: {overlap[:10]}" if overlap else "Zero overlapping node boxes.","FAIL"),
      "font_compliance":checked(min_font is None or min_font>=preset[3],f"min_font_size={min_font}, preset_min={float(preset[3])}"),
      "stroke_width_compliance":checked(min_stroke is None or min_stroke>=preset[4],f"min_stroke_width={min_stroke}, preset_min={float(preset[4])}"),
      "legend_presence":checked(legend,"Legend layer/group detected." if legend else "No legend layer detected."),
    }
    metrics=dict(viewBox=[x,y,w,h] if has_box else None,width_attr=root.get("width"),height_attr=root.get("height"),
                 text_element_count=len(text),layer_count=len(groups),source_tagged_elements=tagged,
                 min_font_size=min_font,min_stroke_width=min_stroke)
    return checks,metrics


def raster_checks(path,min_dpi):
    if not path.is_file():
        return checked(False,f"PNG missing: {path}","FAIL"),checked(False,"PNG missing; grayscale check skipped.")
    try:
        with Image.open(path) as im:
            dpi=im.info.get("dpi")
            mode=im.mode
            arr=np.asarray(im.convert("RGB"))
    except (OSError,ValueError) as exc:
        return checked(False,str(exc)),checked(False,"Unreadable image")
    h,w=arr.shape[:2]
    dark=np.any(arr<220,axis=2)
    border=int(dark[:2,:].sum()+dark[-2:,:].sum()+dark[:,:2].sum()+dark[:,-2:].sum())
    ink=float(np.any(arr<248,axis=2).mean())
    dpi_values=[round(float(v),1) for v in dpi] if dpi else None
    usable=w>=300 and h>=150 and border<=max(20,int(.01*(w+h)))
    warnings=[]
    if w<300 or h<150:
        warnings.append(f"Low pixel resolution ({w}x{h}).")
    if ink<.002:
        warnings.append("Image appears nearly blank.")
    if border>max(20,int(.01*(w+h))):
        warnings.append(f"Dark ink touches image border ({border} px) — possible clipping.")
    detail="; ".join(warnings) or f"Valid {w}x{h}px ({mode}), ink_ratio={ink:.3f}, no border clipping."
    raster=checked(usable and ink>=.002,detail,
                   "FAIL" if ink<.002 else "WARN",width_px=w,height_px=h,color_mode=mode,dpi_metadata=dpi_values,
                   file_bytes=path.stat().st_size,non_white_ratio=round(ink,4),border_dark_px=border)
    matrix=arr.astype(np.float32)
    luma=.299*matrix[:,:,0]+.587*matrix[:,:,1]+.114*matrix[:,:,2]
    fg=luma[luma<245]
    if fg.size<100:
        return raster,checked(False,"Too few non-white pixels for grayscale contrast audit.")
    low,mid,high=map(float,np.percentile(fg,[5,50,95]))
    spread=round(high-low,1)
    dark_part=float(np.mean(fg<115))
    ok=spread>=75 and dark_part>=.01
    detail=(f"Grayscale print legible (fg luma p05={low:.1f}, p95={high:.1f}, range={spread}, dark_ink={dark_part:.1%})." if ok
            else f"Low grayscale contrast (range={spread}, dark_ink={dark_part:.1%}); strengthen stroke/text contrast.")
    gray=checked(ok,detail,fg_luma_p05=round(low,1),
                 fg_luma_p50=round(mid,1),fg_luma_p95=round(high,1),dynamic_range=spread,
                 dark_ink_fraction=round(dark_part,4))
    return raster,gray


def pdf_check(path,preset):
    if not path.is_file():
        return checked(False,f"PDF missing: {path}","FAIL")
    try:
        import fitz
        with fitz.open(path) as document:
            if not len(document):
                return checked(False,"PDF has 0 pages.","FAIL")
            p=document[0]
            width=round(p.rect.width*25.4/72,1)
            height=round(p.rect.height*25.4/72,1)
            text=p.get_text("text").strip()
            dims=width<=preset[0]+8 and height<=preset[1]+8
            bounds="" if dims else f" (exceeds preset {preset[0]}x{preset[1]} mm)"
            detail=f"{len(document)} page(s), {width}x{height} mm, {len(text)} selectable text chars{bounds}."
            result=checked(dims and bool(text),detail,
                           pages=len(document),width_mm=width,height_mm=height,within_journal_bounds=dims,
                           selectable_text_chars=len(text),file_bytes=path.stat().st_size)
            return result
    except ImportError:
        exe=shutil.which("pdftotext")
        if exe:
            try:
                result=subprocess.run([exe,str(path),"-"],check=True,capture_output=True,timeout=15)
                return checked(bool(result.stdout.strip()),"PDF text inspected, page bounds unavailable",
                               selectable_text_chars=len(result.stdout.decode("utf-8",errors="replace").strip()))
            except (OSError,subprocess.SubprocessError):
                pass
        return checked(False,"PDF page inspector unavailable")
    except (RuntimeError,ValueError,OSError) as exc:
        return checked(False,f"Invalid PDF: {exc}")


def main():
    p=argparse.ArgumentParser(description="Export SVG to PDF/PNG/TIFF/EPS and run 13-point publication & grayscale audit.")
    p.add_argument("--svg",required=True,type=Path,help="Input editable SVG path")
    for opt,description in (("out-pdf","Output PDF path (default: <svg>.pdf)"),("out-png","Output PNG path (default: <svg>.png)"),
                            ("out-tiff","Optional output LZW RGB TIFF path"),("out-eps","Optional output vector EPS path")):
        p.add_argument("--"+opt,type=Path,help=description)
    p.add_argument("--skip-export",action="store_true",help="Only audit existing SVG/PDF/PNG without re-exporting")
    p.add_argument("--dpi",type=int,default=300,help="Target PNG/TIFF DPI (default: 300)")
    p.add_argument("--preset",default="elsevier_ga",help="Journal preset key")
    p.add_argument("--out-audit",required=True,help="Output export_audit.json path")
    a=p.parse_args()
    if a.dpi<=0:
        p.error("--dpi must be positive")
    src=a.svg
    preset=PRESETS.get(a.preset,PRESETS["elsevier_ga"])
    pdf=a.out_pdf or src.with_suffix(".pdf")
    png=a.out_png or src.with_suffix(".png")
    methods={"skipped":a.skip_export}
    targets={"pdf":pdf,"png":png,"tiff":a.out_tiff,"eps":a.out_eps}
    passed_pdf=pdf if a.skip_export else None
    try:
        checks,metrics=audit_svg(src,preset)
    except (OSError,ValueError,RuntimeError,SyntaxError) as exc:
        message=str(exc)
        try:
            ET.parse(src)
        except (ET.ParseError,OSError) as parse_error:
            message=str(parse_error)
        checks={"svg_xml_valid":checked(False,message,"FAIL")}
        metrics={}
    if not a.skip_export:
        methods["pdf"]=export_one("pdf",src,pdf,a.dpi)
        passed_pdf=pdf if pdf.is_file() else None
        methods["png"]=export_one("png",src,png,a.dpi,pdf=passed_pdf)
    for kind,dest in (("tiff",a.out_tiff),("eps",a.out_eps)):
        if dest:
            methods[kind]=export_one(kind,src,dest,a.dpi,pdf=passed_pdf,png=png)
    pixels,gray=raster_checks(png,preset[2])
    checks.update(png_visual_sanity=pixels,grayscale_contrast_sanity=gray,
                  pdf_vector_sanity=pdf_check(pdf,preset))
    statuses={c["status"] for c in checks.values()}
    status="FAIL" if "FAIL" in statuses else "PASS_WITH_WARNINGS" if "WARN" in statuses else "PASS"
    present={kind:str(path) if path and path.is_file() else None for kind,path in targets.items()}
    data=dict(schema_version="1.1.0",overall_status=status,journal_preset=a.preset,files=dict(svg=str(src),**present),
              export_backends=methods,svg_metrics=metrics,checks=checks)
    print(report(data,a.out_audit))
    return int(status=="FAIL")


if __name__=="__main__":
    raise SystemExit(main())
