"""File and SVG primitives used by the command-line tools."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2)
    Path(path).write_text(data + "\n", encoding="utf-8")


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def local_name(element):
    if isinstance(element.tag, str):
        return element.tag.rsplit("}", 1)[-1]
    return ""


def elements_by_id(root):
    index = {}
    for element in root.iter():
        identifier = element.get("id")
        if identifier:
            if identifier in index:
                raise ValueError(f"Ambiguous SVG ID {identifier!r}")
            index[identifier] = element
    return index


def parse_svg(path):
    tree = ET.parse(path)
    if local_name(tree.getroot()) != "svg":
        raise ValueError(f"Expected an SVG document at {path}")
    return tree


def run_script(name, *args):
    script = Path(__file__).with_name(name)
    subprocess.run([sys.executable, "-B", str(script), *map(str, args)], check=True)
