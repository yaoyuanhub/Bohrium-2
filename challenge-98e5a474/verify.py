"""Validate the output contract and install a successful draft atomically."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from PIL import Image

from _common import local_name, parse_svg, read_json

FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".tif": "TIFF", ".tiff": "TIFF",
}
OUTPUT_SUFFIXES = FORMATS.keys() | {".svg", ".pptx", ".pdf", ".eps"}
PATH_KEYS = {"path", "file", "filename", "files", "artifacts", "pdf", "png", "pptx", "svg", "preview"}
EDITABLE = {"text", "path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "use"}
COMPLETE = {"success", "completed", "complete", "ok", "成功", "完成"}
TYPES = {
    "string": (str,), "array": (list,), "object": (dict,), "null": (type(None),),
    "boolean": (bool,), "integer": (int,), "number": (int, float),
}


def accepts(value, kinds):
    requested = kinds if isinstance(kinds, list) else [kinds]
    return any(type(value) in TYPES.get(kind, ()) for kind in requested)


def paths(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in PATH_KEYS:
                yield from paths(item)
    elif isinstance(value, list):
        for item in value:
            yield from paths(item)


def pdf_pages(path):
    try:
        import fitz
    except ImportError:
        text = subprocess.check_output(["pdfinfo", str(path)], text=True)
        matched = re.search(r"(?m)^Pages:\s*(\d+)", text)
        if not matched:
            raise ValueError(f"Cannot read number of pages for {path}")
        return int(matched[1])
    with fitz.open(path) as pdf:
        if not pdf.is_pdf:
            raise ValueError(f"Wrong format for PDF at {path}")
        for page in pdf:
            page.get_displaylist()
        return len(pdf)


def verify_file(path):
    ext = path.suffix.casefold()
    if ext == ".svg":
        root = parse_svg(path).getroot()
        if not any(local_name(node) in EDITABLE for node in root.iter()):
            raise ValueError(f"No editable text or graphics found in {path}")
    elif ext == ".pptx":
        from pptx import Presentation

        with ZipFile(path) as package:
            if package.testzip():
                raise ValueError(f"Invalid ZIP entries in {path}")
        slides = Presentation(path).slides
        if not len(slides):
            raise ValueError(f"PPTX has no slides at {path}")
        for slide in slides:
            _ = slide.slide_layout.name, len(slide.shapes)
        return len(slides)
    elif ext == ".pdf":
        pages = pdf_pages(path)
        if pages < 1:
            raise ValueError(f"PDF has no pages at {path}")
        return pages
    elif ext in FORMATS:
        with Image.open(path) as image:
            if image.format != FORMATS[ext]:
                raise ValueError(f"File format contradicts extension at {path}")
            image.verify()
        with Image.open(path) as image:
            image.load()
    return None


def required_fields(contract):
    if isinstance(contract, list):
        return set(contract)
    if "required" in contract:
        return set(contract["required"])
    return set() if "properties" in contract else set(contract)


def validate(case, result, root, arguments):
    contract = case["output_contract"]
    required = required_fields(contract)
    if not isinstance(result, dict):
        raise ValueError("Case result must be a JSON object")
    missing = required - result.keys()
    if result.get("case_id") != case["case_id"] or missing:
        raise ValueError(f"Mismatched case or missing fields: {sorted(missing)}")
    rules = contract.get("properties", {}) if isinstance(contract, dict) else {}
    for name, rule in rules.items():
        if name in result and isinstance(rule, dict) and "type" in rule and not accepts(result[name], rule["type"]):
            raise ValueError(f"Incorrect field type: {name}")

    task_files = list(arguments)
    stated = {}
    complete = str(result.get("status", "")).casefold() in COMPLETE
    for name in ("editable_source", "export_artifact"):
        stated[name] = [
            (root / path).resolve() for path in paths(result.get(name))
            if Path(path).suffix.casefold() in OUTPUT_SUFFIXES
        ]
        if name in required and complete and not stated[name]:
            raise ValueError(f"A completed task must identify {name}")
        task_files.extend(stated[name])

    inspected = {}
    for name in task_files:
        artifact = (root / name).resolve()
        if not artifact.is_relative_to(root) or not artifact.is_file() or not artifact.stat().st_size:
            raise ValueError(f"Artifact is outside the output root, empty or missing: {artifact}")
        if artifact not in inspected:
            inspected[artifact] = verify_file(artifact)
    decks = [item for item in stated["editable_source"] if item.suffix.casefold() == ".pptx"]
    previews = [item for item in stated["export_artifact"] if item.suffix.casefold() == ".pdf"]
    if len(decks) == len(previews) == 1 and inspected[decks[0]] != inspected[previews[0]]:
        raise ValueError("The editable deck and the PDF have different page counts")
    return len(inspected)


def install_result(root, result):
    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(serialized)
        os.replace(temp_path, root / "result.json")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("files", nargs="*")
    parser.add_argument("--draft", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    result = read_json(args.draft or root / "result.json")
    count = validate(read_json(args.case), result, root, args.files)
    if args.draft is not None:
        install_result(root, result)
    print(f"Verified the case ID, required fields and {count} artifacts.")


if __name__ == "__main__":
    main()
