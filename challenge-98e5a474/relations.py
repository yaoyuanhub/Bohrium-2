"""Check declared element and connection IDs against the finished SVG."""

import argparse
from pathlib import Path

from _common import elements_by_id, local_name, parse_svg, read_json, write_json


def examine(index, topology):
    report = {"elements": [], "issues": []}
    rows, issues = report["elements"], report["issues"]
    declared = {obj["id"] for obj in topology["objects"]}
    for obj in topology["objects"]:
        identifier = obj["id"]
        if identifier not in index:
            issues.append([identifier, "object absent"])
            continue
        block = index[identifier]
        label = index.get(obj.get("label_id", identifier + "-label"), block)
        visible = " ".join(value.strip() for value in label.itertext() if value.strip())
        expected = obj.get("label")
        if not obj["source"] or (expected is not None and expected not in visible):
            issues.append([identifier, "check source or grouped label"])
        rows.append({**obj, "svg_tag": local_name(block), "observed": visible})
    for edge in topology["edges"]:
        identifier = edge["id"]
        ends_available = edge["from"] in declared and edge["to"] in declared
        if not ends_available or identifier not in index or not edge["source"]:
            issues.append([identifier, "missing endpoint, edge or evidence"])
            continue
        markers = []
        for element in index[identifier].iter():
            for name in ("marker-start", "marker-end", "style"):
                value = element.get(name, "")
                if "url(" in value:
                    markers.append(value)
        rows.append({
            **edge, "observed_markers": markers,
            "check_visually": "Compare actual endpoints, direction and figure legend with the source.",
        })
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("svg", type=Path)
    cli.add_argument("topology", type=Path)
    cli.add_argument("report", type=Path)
    args = cli.parse_args()
    index = elements_by_id(parse_svg(args.svg).getroot())
    report = examine(index, read_json(args.topology))
    write_json(args.report, report)
    if report["issues"]:
        raise SystemExit("Some declared objects or connections could not be verified")


if __name__ == "__main__":
    main()
