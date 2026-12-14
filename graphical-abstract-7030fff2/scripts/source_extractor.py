"""Extract inspectable evidence from PDFs, tables, SVGs and text sources."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import redirect_stdout
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from ga_common import number, read_json, report, rows_from
from edit_ga_svg import name, parse_svg

UNIT = re.compile(r"(?<!\w)[+−-]?\d+(?:\.\d+)?(?:\s*[×x]\s*10\^?[+-]?\d+)?\s*"
                  r"(?:ng/mL|[µμu]g/mL|mg/mL|mg/kg|g/L|mol/L|mM|[µμu]M|nM|M|%|°C|K|"
                  r"hrs?|min|ms|days?|weeks?|wk|h|s|d|nm|[µμu]m|mm|cm|kDa|bp|kb|Mb|"
                  r"kHz|Hz|mV|V|mW|W|MPa|kPa|Pa|rpm|LMH|fold|×|x)(?!\w)")

REPORT_UNITS="nM uM µM mM M ng/mL ug/mL µg/mL mg/mL mg/kg g/L % °C K min h hr hrs s ms d days wk weeks nm um µm mm cm kDa bp kb Mb Hz kHz V mV W mW Pa kPa MPa rpm fold x".split()
REPORT_QUANTITY=re.compile(r"\b\d+(?:\.\d+)?(?:\s*[×xX]\s*10\^?[+-]?\d+)?\s*(?:"+
                           "|".join(re.escape(v) for v in REPORT_UNITS)+r")\b")


def run(command,timeout=30):
    return subprocess.run(command,check=True,capture_output=True,timeout=timeout,
                          encoding="utf-8",errors="replace").stdout


def pdf_page(i,text,ocr=False):
    text=text or ""
    return dict(page=i,char_count=len(text.strip()),text=text,ocr_used=ocr)


def extract_pdf(pdf_path,render_pages_dir=None,max_pages_render=12,enable_ocr=True,extended=False):
    path,render_dir,max_render,ocr=Path(pdf_path),render_pages_dir,max_pages_render,enable_ocr
    payload=dict(file=str(path),kind="pdf",backend=None,page_count=0,pages=[],
                 tables=[],rendered_pages=[],warnings=[])
    if extended:
        payload["source_file"]=str(path)
    pages=payload["pages"]
    if not path.is_file():
        payload["warnings"].append(f"PDF not found: {path}")
        return payload
    ocr_exe=shutil.which("tesseract") if ocr else None
    with TemporaryDirectory() as temp:
        images=Path(render_dir) if render_dir else Path(temp)
        images.mkdir(parents=True,exist_ok=True)
        rendered={}
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            with fitz.open(path) as doc:
                for i,p in enumerate(doc,1):
                    row=pdf_page(i,p.get_text("text"))
                    if extended:
                        row["page_size_pt"]=[p.rect.width,p.rect.height]
                    pages.append(row)
                    if i<=max_render and (render_dir or extended and ocr_exe and row["char_count"]<20):
                        file=images/f"{path.stem}_p{i:02d}.png"
                        p.get_pixmap(dpi=150,alpha=False).save(file)
                        rendered[i]=file
            payload["backend"]="pymupdf"
        except (ImportError,OSError,RuntimeError,ValueError) as exc:
            pages.clear()
            payload["warnings"].append(f"pymupdf unavailable or failed: {exc}")
        try:
            import pdfplumber
            with pdfplumber.open(path) as doc:
                if not pages:
                    pages.extend(pdf_page(i,p.extract_text()) for i,p in enumerate(doc.pages,1))
                    payload["backend"]="pdfplumber"
                for i,p in enumerate(doc.pages,1):
                    for table_index,rows in enumerate(p.extract_tables(),1):
                        add_pdf_table(payload,i,table_index,rows,extended)
        except (ImportError,OSError,RuntimeError,ValueError) as exc:
            if extended and payload["backend"]=="pdfplumber":
                payload["warnings"].append(f"Structured PDF tables unavailable: {exc}")
        if not pages:
            exe=shutil.which("pdftotext")
            if exe:
                try:
                    text=run([exe,"-layout",str(path),"-"])
                    pieces=text.split("\f")
                    if pieces and not pieces[-1].strip():
                        pieces.pop()
                    pages.extend(pdf_page(i,p) for i,p in enumerate(pieces,1))
                    payload["backend"]="pdftotext"
                except (OSError,subprocess.SubprocessError) as exc:
                    payload["warnings"].append(f"pdftotext failed: {(getattr(exc,'stderr',None) or str(exc)).strip()}")
            else:
                payload["warnings"].append("No PDF text backend available (pymupdf/pdfplumber/pdftotext).")
        if extended and not payload["tables"] and payload["backend"]=="pymupdf":
            try:
                with fitz.open(path) as doc:
                    for i,p in enumerate(doc,1):
                        if hasattr(p,"find_tables"):
                            with redirect_stdout(sys.stderr):
                                tables=p.find_tables().tables
                            for j,t in enumerate(tables,1):
                                add_pdf_table(payload,i,j,t.extract(),extended)
            except (RuntimeError,ValueError,AttributeError) as exc:
                payload["warnings"].append(f"PDF table finder could not complete: {exc}")
        needed=[p["page"] for p in pages if p["page"]<=max_render and (render_dir or ocr_exe and p["char_count"]<20)]
        rasterizer=shutil.which("pdftoppm")
        if rasterizer and render_dir and not rendered and max_render>0:
            prefix=images/f"{path.stem}_page"
            try:
                run([rasterizer,"-r","150","-l",str(max_render),"-png",str(path),str(prefix)])
                for image in images.glob(prefix.name+"-*.png"):
                    suffix=image.stem[len(prefix.name)+1:]
                    if suffix.isdigit() and 0<int(suffix)<=max_render:
                        rendered[int(suffix)]=image
            except (OSError,subprocess.SubprocessError) as exc:
                if extended:
                    payload["warnings"].append(f"PDF preview fallback failed: {exc}")
        if rasterizer and extended:
            for i in set(needed)-rendered.keys():
                prefix=images/f"{path.stem}_p{i:02d}"
                try:
                    run([rasterizer,"-f",str(i),"-l",str(i),"-singlefile","-r","150","-png",str(path),str(prefix)])
                    if prefix.with_suffix(".png").is_file():
                        rendered[i]=prefix.with_suffix(".png")
                except (OSError,subprocess.SubprocessError) as exc:
                    payload["warnings"].append(f"PDF page {i} render failed: {exc}")
        low_text=[row for row in pages if row["char_count"]<20]
        if ocr_exe and low_text and not rendered and rasterizer and not extended:
            folder=Path(render_dir) if render_dir else path.parent/"_ocr_tmp"
            folder.mkdir(parents=True,exist_ok=True)
            prefix=folder/(path.stem+"_ocr")
            subprocess.run([rasterizer,"-png","-r","200",str(path),str(prefix)],capture_output=True,check=False)
            rendered=dict(enumerate(sorted(folder.glob(prefix.name+"*.png")),1))
        if ocr and low_text and not ocr_exe and not extended:
            payload["warnings"].append(f"{len(low_text)} page(s) have minimal selectable text and tesseract is not installed.")
        if ocr:
            for row in low_text:
                if row["char_count"]>=20:
                    continue
                idx=row["page"]
                if ocr_exe and idx in rendered:
                    try:
                        text=run([ocr_exe,str(rendered[idx]),"stdout"],timeout=45)
                        if text.strip():
                            row.update(pdf_page(idx,text,True))
                    except (OSError,subprocess.SubprocessError) as exc:
                        if extended:
                            payload["warnings"].append(f"Page {idx} OCR failed: {exc}")
                if extended and row["char_count"]<20:
                    payload["warnings"].append(f"Page {idx} has little readable text; inspect the original page")
        if render_dir or not extended:
            payload["rendered_pages"]=[str(rendered[i]) for i in sorted(rendered)]
    payload["page_count"]=len(pages)
    if extended:
        payload["full_text"]="\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages)
    if extended and not pages and not payload["warnings"]:
        payload["warnings"].append("No PDF pages could be read")
    return payload


def add_pdf_table(payload,page,index,rows,extended=False):
    nonempty=[[str(cell or "").strip() for cell in row] for row in rows if row and any(str(x or "").strip() for x in row)]
    if nonempty:
        entry=dict(page=page,table_index=index,rows=nonempty[:50],total_rows=len(nonempty))
        if extended:
            entry.update(n_rows=len(nonempty),n_cols=max(map(len,nonempty)))
        payload["tables"].append(entry)


def extract_table(path,expand_json=False,extended=False):
    result=dict(file=str(path),kind="table",format=path.suffix[1:].lower(),columns=[],row_count=0,
                column_profiles={},sample_rows=[],warnings=[])
    if extended:
        result["source_file"]=str(path)
    if not path.is_file():
        result["warnings"].append(f"Data file not found: {path}")
        return result
    if path.suffix.lower()==".json":
        raw=json.loads(path.read_text(encoding="utf-8-sig" if extended else "utf-8"))
        if isinstance(raw,dict) and (not expand_json or not {"rows","data"} & raw.keys()):
            result.update(kind="json_object",top_level_keys=list(raw),preview=raw)
            return result
        if not isinstance(raw,(list,dict)) or isinstance(raw,list) and not all(isinstance(r,dict) for r in raw):
            return result
    if not extended and path.suffix.lower()==".xls":
        try:
            import pandas as pd
            with pd.ExcelFile(path) as book:
                result["sheets"]=book.sheet_names
                sheet=book.parse(book.sheet_names[0])
                columns=list(map(str,sheet.columns))
                rows=sheet.where(sheet.notna(),None).to_dict(orient="records")
        except Exception as exc:
            result["warnings"].append(f"Failed to read Excel file: {exc}")
            return result
    elif path.suffix.lower()==".xls":
        import xlrd
        workbook=xlrd.open_workbook(path)
        sheet=workbook.sheet_by_index(0)
        columns=list(map(str,sheet.row_values(0))) if sheet.nrows else []
        rows=[dict(zip(columns,sheet.row_values(i))) for i in range(1,sheet.nrows)]
        result["sheets"]=workbook.sheet_names()
    elif path.suffix.lower() in {".xlsx",".xlsm"}:
        from openpyxl import load_workbook
        book=load_workbook(path,read_only=True,data_only=True)
        try:
            result["sheets"]=book.sheetnames
            values=book.worksheets[0].values
            columns=[str(v) if v is not None else "" for v in next(values,())]
            rows=[dict(zip(columns,row)) for row in values]
        finally:
            book.close()
    else:
        columns,rows=rows_from(path)
    result.update(columns=columns,row_count=len(rows),sample_rows=rows[:15])
    for key in columns:
        present=[r.get(key) for r in rows if r.get(key) is not None and str(r.get(key)).strip()]
        numeric=[]
        for value in present:
            try:
                numeric.append(number(value) if extended else float(str(value).strip()))
            except ValueError:
                numeric.append(None)
        profile=dict(dtype="numeric",non_null=len(present),missing=len(rows)-len(present))
        if not extended:
            if present and None not in numeric:
                profile.update(min=min(numeric),max=max(numeric),mean=round(sum(numeric)/len(numeric),6))
            else:
                unique=list(dict.fromkeys(str(v).strip() for v in present))
                profile.update(dtype="categorical_or_text",unique_count=len(unique),unique_values_preview=unique[:30])
            result["column_profiles"][key]=profile
        elif present and all(v is not None for v in numeric):
            result["column_profiles"][key]=dict(type="numeric",dtype="numeric",min=min(numeric),max=max(numeric),
                                                mean=round(sum(numeric)/len(numeric),6),count=len(numeric),
                                                non_null=len(present),missing=len(rows)-len(present),
                                                missing_count=len(rows)-len(present))
        else:
            frequencies=Counter(str(v).strip() for v in present)
            result["column_profiles"][key]=dict(type="categorical",dtype="categorical_or_text",unique_count=len(frequencies),
                                                top_values=dict(frequencies.most_common(12)),
                                                unique_values_preview=list(frequencies)[:30],non_null=len(present),
                                                missing=len(rows)-len(present),
                                                missing_count=len(rows)-len(present))
    return result


def extract_svg(path,extended=False):
    empty=dict(file=str(path),kind="svg",viewBox=None,width=None,height=None,layers=[],
               markers=[],texts=[],element_counts={},embedded_images=0,fonts_referenced=[],warnings=[])
    if not path.is_file():
        empty["warnings"].append(f"SVG not found: {path}")
        return empty
    try:
        root=(parse_svg(path) if extended else ElementTree.parse(path)).getroot()
    except (ValueError,OSError,SyntaxError) as exc:
        empty["warnings"].append(f"Invalid XML/SVG: {exc}")
        return empty
    items=[n for n in root.iter() if name(n)]
    counts=Counter(map(name,items))
    fonts=set()
    texts=[]
    for node in items:
        font=node.get("font-family")
        if font:
            fonts.add(font)
        inline=re.search(r"font-family\s*:\s*([^;]+)",node.get("style",""),re.I if extended else 0)
        if inline:
            fonts.add(inline[1].strip())
        if name(node)=="text":
            texts.append(dict(id=node.get("id"),data_entity_id=node.get("data-entity-id"),x=node.get("x"),y=node.get("y"),
                              font_size=node.get("font-size"),text="".join(node.itertext()).strip()))
    layers=[dict(id=n.get("id"),label=n.get("{http://www.inkscape.org/namespaces/inkscape}label") or n.get("data-layer"),
                 child_count=len(n)) for n in root if name(n)=="g"]
    empty.update(viewBox=root.get("viewBox"),width=root.get("width"),
                height=root.get("height"),layers=layers,texts=texts,element_counts=dict(counts),
                fonts_referenced=sorted(fonts),markers=[n.get("id") for n in items if name(n)=="marker"],
                embedded_images=counts["image"])
    if extended:
        empty.update(source_file=str(path),namespaces={k or "default":v for k,v in root.nsmap.items()})
    return empty


def extract_text(path,extended=False):
    enc="utf-8"
    if extended:
        with path.open("rb") as f:
            enc="utf-16" if f.read(2) in (b"\xff\xfe",b"\xfe\xff") else "utf-8-sig"
    content=path.read_text(encoding=enc,errors="replace")
    lines=content.splitlines()
    headings=[dict(line=i,heading=line.strip(),text=line.strip().lstrip("#").strip())
              for i,line in enumerate(lines,1) if re.match(r"^\s*#{1,6}\s+",line)]
    def amounts(pattern):
        return [dict(line=i,match=m.group(),context=line.strip()[:160])
                for i,line in enumerate(lines,1) for m in pattern.finditer(line)][:100]
    if not extended:
        for heading in headings:
            del heading["text"]
    result=dict(file=str(path),kind="text",line_count=len(lines),char_count=len(content),
                headings=headings[:50],quantitative_mentions=amounts(REPORT_QUANTITY),full_text=content)
    if extended:
        result.update(source_file=str(path),extended_quantitative_mentions=amounts(UNIT),warnings=[])
    return result


def extract_table_file(data_path):
    return extract_table(Path(data_path))


def extract_svg_structure(svg_path):
    return extract_svg(Path(svg_path))


def extract_text_file(text_path):
    return extract_text(Path(text_path))


def main():
    p=argparse.ArgumentParser(description="Extract structured, traceable content from source files.")
    p.add_argument("--file",required=True,type=Path,help="Input file (PDF, CSV, TSV, XLSX, JSON, SVG, MD, TXT)")
    p.add_argument("--out",default="",help="Output JSON path")
    p.add_argument("--render-pages-dir",default="",help="Optional directory to render PDF pages as PNG")
    p.add_argument("--no-ocr",action="store_true",help="Disable OCR fallback for scanned PDFs")
    a=p.parse_args()
    suffix=a.file.suffix.lower()
    if suffix==".pdf":
        value=extract_pdf(a.file,a.render_pages_dir or None,enable_ocr=not a.no_ocr)
    elif suffix in {".xlsx",".xls",".csv",".tsv",".json"}:
        value=extract_table(a.file)
    elif suffix==".svg":
        value=extract_svg(a.file)
    else:
        value=extract_text(a.file)
    if a.out:
        report(value,a.out)
    console={k:v for k,v in value.items() if k not in ("pages","full_text")}
    if "pages" in value:
        console["page_char_counts"]=[dict(page=p["page"],chars=p["char_count"],ocr=p["ocr_used"]) for p in value["pages"]]
    if "full_text" in value:
        console["text_preview"]=value["full_text"][:500]
    console["saved_to"]=a.out or None
    print(report(console))
    return int(value.get("status")=="failed")


if __name__=="__main__":
    raise SystemExit(main())
