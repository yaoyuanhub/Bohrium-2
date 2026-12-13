"""Apply a provenance-bearing edit plan without overwriting the input SVG."""

import argparse
import hashlib
import math
import re
from pathlib import Path

from lxml import etree

from _common import elements_by_id, file_hash, local_name, read_json, write_json

EDITABLE_ATTRIBUTES = frozenset({
    "fill", "stroke", "stroke-dasharray", "stroke-width", "style", "d", "points",
    "marker-start", "marker-end", "transform", "x", "y", "cx", "cy",
    "x1", "y1", "x2", "y2", "width", "height",
})


def fingerprint(element):
    canonical = etree.tostring(element, method="c14n", with_comments=True)
    return hashlib.sha256(canonical).hexdigest()


def change_attribute(element, name, previous, replacement, index):
    if name == "text":
        if len(element) or element.text != previous:
            raise ValueError("Select the original leaf text or its tspan")
        element.text = replacement
        return
    if name not in EDITABLE_ATTRIBUTES:
        raise ValueError(f"Unsupported SVG field {name!r}")
    if element.get(name) != previous:
        raise ValueError(f"Old value differs for {name!r}")
    if name in ("marker-start", "marker-end") and replacement != "none":
        marker = re.fullmatch(r"url\(#([^)]+)\)", replacement)
        target = index.get(marker.group(1)) if marker else None
        if target is None or local_name(target) != "marker":
            raise ValueError(f"Unresolved SVG marker {replacement!r}")
    element.set(name, replacement)


def bar_dimensions(calibration):
    (value_a, y_a), (value_b, y_b) = calibration["ticks"]
    value = float(calibration["value"])
    baseline = float(calibration["baseline"])
    if value_a == value_b or y_a == y_b or not all(
        math.isfinite(v) for v in (value_a, y_a, value_b, y_b, value, baseline)
    ):
        raise ValueError("Cannot calibrate the vertical scale")
    slope = (y_b - y_a) / (value_b - value_a)
    data_end = y_a + (value - value_a) * slope
    bottom_end = y_a + (baseline - value_a) * slope
    return {"y": f"{min(data_end, bottom_end):.10g}", "height": f"{abs(bottom_end - data_end):.10g}"}


def edit(source, plan, destination):
    if source.resolve() == destination.resolve():
        raise ValueError("Choose an output different from the original")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
    tree = etree.parse(str(source), parser)
    if local_name(tree.getroot()) != "svg":
        raise ValueError("Input is not SVG")
    index = elements_by_id(tree.getroot())
    locked = {identifier: fingerprint(index[identifier]) for identifier in plan.get("protected", [])}
    applied = []
    for operation in plan["edits"]:
        identifier = operation["id"]
        if not (operation["source"].strip() and operation["reason"].strip()):
            raise ValueError(f"Edit {identifier!r} needs a source and a reason")
        target = index[identifier]
        if "bar" in operation:
            if local_name(target) != "rect":
                raise ValueError("Bar calibration needs a rect")
            for name, new_value in bar_dimensions(operation["bar"]).items():
                change_attribute(target, name, operation["old"][name], new_value, index)
        else:
            change_attribute(target, operation["field"], operation.get("old"), operation["new"], index)
        applied.append({**operation, "after": fingerprint(target)})
    changed = [identifier for identifier, original in locked.items() if fingerprint(index[identifier]) != original]
    if changed:
        raise ValueError("Protected groups changed: " + ", ".join(changed))
    source_digest = file_hash(source)
    tree.write(str(destination), encoding="UTF-8", xml_declaration=True)
    write_json(destination.with_suffix(".edit-log.json"), {
        "source_sha256": source_digest, "edits": applied, "protected": locked,
    })


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("plan", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    edit(args.source, read_json(args.plan), args.out)


if __name__ == "__main__":
    main()
