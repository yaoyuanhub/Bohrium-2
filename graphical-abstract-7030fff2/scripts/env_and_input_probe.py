"""Inventory inputs, runtime capabilities, export backends and fonts."""
import argparse
import importlib
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys

from ga_common import report

TOOLS="pdftotext pdftoppm pdfimages pdfinfo tesseract rsvg-convert inkscape cairosvg chromium chromium-browser google-chrome playwright soffice libreoffice xelatex pdflatex gs fc-list mutool magick convert".split()
MODULES="fitz pdfplumber pypdf matplotlib numpy pandas scipy PIL lxml cairosvg svgwrite reportlab openpyxl yaml weasyprint playwright pytesseract".split()
OTHER_TOOLS="msedge gswin64c gswin32c mgs pdftops fc-match latex".split()
OTHER_MODULES=["pymupdf","xlrd"]


def importable(name):
    try:
        importlib.import_module(name)
    except Exception:
        return False
    return True


def check_cli_tools(extended=False):
    return {name:shutil.which(name) for name in TOOLS+(OTHER_TOOLS if extended else [])}


def check_python_modules(extended=False):
    return {name:importable(name) for name in MODULES+(OTHER_MODULES if extended else [])}


def fonts_and_family(executable,extended=False):
    found=set()
    notes=[]
    if executable:
        try:
            proc=subprocess.run([executable,":","family"],text=True,encoding="utf-8",errors="replace",
                                capture_output=True,check=True,timeout=7)
            found.update(v.strip() for line in proc.stdout.splitlines() for v in line.split(",") if v.strip())
        except (OSError,subprocess.SubprocessError) as exc:
            notes.append(str(exc))
    method="fc-list" if executable else "none"
    if not executable and platform.system()=="Windows":
        method="windows_fonts_dir"
        folder=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
        if folder.is_dir():
            stems=[p.stem.lower() for p in folder.iterdir() if p.is_file()]
            families={"arial":"Arial","calibri":"Calibri","segoeui":"Segoe UI","msyh":"Microsoft YaHei",
                      "simhei":"SimHei","simsun":"SimSun"}
            found.update(family for prefix,family in families.items() if any(s.startswith(prefix) for s in stems))
    indexed={value.casefold():value for value in found}
    western=["Arial","Helvetica","Liberation Sans","DejaVu Sans","Noto Sans","FreeSans","Carlito","Calibri","Segoe UI"]
    eastern=["Noto Sans CJK SC","Noto Sans SC","WenQuanYi Micro Hei","WenQuanYi Zen Hei","Source Han Sans SC",
             "SimHei","Microsoft YaHei","PingFang SC","Droid Sans Fallback"]
    latin,cjk=([indexed[n.casefold()] for n in names if n.casefold() in indexed] for names in (western,eastern))
    installed=latin[:3]+cjk[:2]
    stack=dict.fromkeys(installed+western[:4]+["sans-serif"])
    result=dict(discovery_method=method,installed_count=len(found),matched_latin=latin,matched_cjk=cjk,
                recommended_svg_font_family=", ".join("'"+n+"'" if " " in n else n for n in stack),
                recommended_matplotlib_sans=installed+["DejaVu Sans","Arial"])
    if extended:
        result.update(font_count=len(found),families=sorted(found),available_font_families=sorted(found),
                      cjk_fonts=cjk,has_cjk_font=bool(cjk),warnings=notes)
    return result


def discover_fonts(extended=False):
    return fonts_and_family(shutil.which("fc-list"),extended)


def inputs(path):
    output=dict(input_dir=str(path),exists=path.exists(),files=[],case_json=None,case_id=None,
                output_contract=None,task_md_preview=None)
    if not path.is_dir():
        return output
    for item in sorted(path.rglob("*")):
        if item.is_file():
            output["files"].append(dict(relative_path=item.relative_to(path).as_posix(),absolute_path=str(item),
                                        extension=item.suffix.lower(),size_bytes=item.stat().st_size))
    case,task=path/"case.json",path/"task.md"
    if case.is_file():
        try:
            data=json.loads(case.read_text(encoding="utf-8"))
            output["case_json"]=data
            if isinstance(data,dict):
                output.update(case_id=data.get("case_id") or data.get("id"),output_contract=data.get("output_contract"))

        except (OSError,ValueError,AttributeError) as exc:
            output["case_json_error"]=str(exc)
    if task.is_file():
        value=task.read_text(encoding="utf-8",errors="replace")
        output.update(task_md_preview=value[:12000],task_md_chars=len(value))
    if isinstance(output["case_json"],dict):
        fields=("expected_outputs","required_files","output_files","deliverables","target_formats")
        output["requested_output_hints"]={k:output["case_json"][k] for k in fields if k in output["case_json"]}
    return output


def scan_input_dir(input_dir):
    return inputs(Path(input_dir))


def read_resources_yaml(candidates):
    for resource in candidates:
        if resource.is_file():
            return dict(found=True,path=str(resource),preview=resource.read_text(encoding="utf-8",errors="replace")[:4000])
    return dict(found=False,checked_paths=list(map(str,candidates)))


def main():
    p=argparse.ArgumentParser(description="Probe runtime environment and input files.")
    for option,default,description in (
        ("input-dir","/input","Input directory (default: /input)"),
        ("work-dir","/app/work","Working directory (default: /app/work)"),
        ("output-dir","/app/output","Output directory (default: /app/output)"),
        ("resources-file","","Optional explicit path to environment/resources.yaml"),
        ("out","","Optional JSON file path to save probe report"),
    ):
        p.add_argument("--"+option,default=default,help=description)
    a=p.parse_args()
    tools=check_cli_tools()
    modules=check_python_modules()
    available={name:path for name,path in tools.items() if path}
    candidates=[Path(s) for s in (a.resources_file,"environment/resources.yaml","/app/environment/resources.yaml",
                                   "/input/resources.yaml") if s]
    info=read_resources_yaml(candidates)
    backends=[x for x,present in (
        ("rsvg-convert",tools["rsvg-convert"]),("inkscape",tools["inkscape"]),
        ("cairosvg",modules["cairosvg"] or tools["cairosvg"]),("browser",any(tools.get(b) for b in
         ("chromium","chromium-browser","google-chrome","msedge")) or modules["playwright"]),
        ("weasyprint",modules["weasyprint"]),("pymupdf",modules["fitz"]),
        ("libreoffice",tools["soffice"] or tools["libreoffice"])) if present]
    incoming=inputs(Path(a.input_dir))
    fonts=discover_fonts()
    result=dict(platform=dict(system=platform.system(),release=platform.release(),python=sys.version.split()[0],cwd=os.getcwd()),
                directories=dict(input_dir=a.input_dir,work_dir=a.work_dir,output_dir=a.output_dir),
                cli_tools=available,missing_cli_tools=[n for n in tools if not tools[n]],python_modules=modules,
                recommended_svg_to_pdf_backends=backends,fonts=fonts,resources_yaml=info,input=incoming)
    if a.out:
        report(result,a.out)
    contract=incoming["output_contract"]
    print(report(dict(case_id=incoming["case_id"],input_files=[f["relative_path"] for f in incoming["files"]],
                      output_contract_keys=list(contract) if isinstance(contract,dict) else contract,
                      available_cli_tools=list(available),available_python_modules=[n for n in modules if modules[n]],
                      svg_to_pdf_backends=backends,recommended_svg_font_family=fonts["recommended_svg_font_family"],
                      resources_yaml_found=info["found"],report_saved_to=a.out or None)))


if __name__=="__main__":
    main()
