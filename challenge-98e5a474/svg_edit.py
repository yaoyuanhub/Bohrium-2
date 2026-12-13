"""Make simple text or style edits to a copy of an SVG."""

import argparse
from pathlib import Path
from xml.etree import ElementTree as ET

from _common import SVG_NS, parse_svg, read_json

FIELDS = {"x", "y", "transform", "fill", "stroke", "stroke-width", "d", "style", "width", "height"}


def edit(source, edits, output):
    if source.resolve() == output.resolve():
        raise ValueError("The output must be a new file")
    ET.register_namespace("", SVG_NS)
    tree = parse_svg(source)
    for operation in edits:
        identifier, field = operation["id"], operation["field"]
        candidates = [item for item in tree.iter() if item.get("id") == identifier]
        if len(candidates) != 1:
            raise ValueError(f"{identifier!r} does not identify a single SVG object")
        item = candidates[0]
        old, new = operation["old"], operation["new"]
        if field == "text":
            if len(item) or item.text != old:
                raise ValueError("Target one unmodified leaf text element")
            item.text = new
        elif field in FIELDS and item.get(field) == old:
            item.set(field, new)
        else:
            raise ValueError(f"Field {field!r} is unsupported or has a different old value")
    tree.write(output, encoding="utf-8", xml_declaration=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("plan", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    edit(args.source, read_json(args.plan), args.out)


if __name__ == "__main__":
    main()
