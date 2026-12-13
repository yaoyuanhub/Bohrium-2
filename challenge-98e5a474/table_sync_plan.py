"""Plan in-place SVG label, fill and legend edits from measured CSV values."""

import argparse
import csv
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from _common import elements_by_id, file_hash, local_name, parse_svg, read_json


def number(raw):
    try:
        value = Decimal(str(raw))
    except InvalidOperation as error:
        raise ValueError(f"Missing or invalid number: {raw!r}") from error
    if not value.is_finite():
        raise ValueError(f"Expected a finite number: {raw!r}")
    return value


def selected_rows(rows, spec):
    key_column, value_column, unit_column = spec["columns"]
    where = spec.get("where", {})
    wanted = {key_column, value_column, unit_column, *where}
    fields = rows.fieldnames or []
    if len({key_column, value_column, unit_column}) != 3:
        raise ValueError("The key, value and unit columns must be distinct")
    if len(fields) != len(set(fields)) or not wanted <= set(fields):
        raise ValueError("Missing or duplicate CSV columns")
    unit = spec["unit"].strip()
    if not unit:
        raise ValueError("An explicit expected unit is required")
    selected = {}
    for record, row in enumerate(rows, 1):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Malformed CSV record {record}")
        if any(row[column] != value for column, value in where.items()):
            continue
        key = row[key_column].strip()
        if not key or key in selected:
            raise ValueError(f"Empty or duplicate key in selected records: {key!r}")
        if row[unit_column].strip() != unit:
            raise ValueError(f"Unit mismatch at CSV record {record}")
        raw = row[value_column].strip()
        selected[key] = record, raw, number(raw)
    if not selected or selected.keys() != spec["targets"].keys():
        raise ValueError("The selected CSV keys and declared targets must match")
    return selected


def solid_fill(node, colour, stylesheet):
    style = node.get("style")
    if style is None and node.get("class") is None and not stylesheet:
        return "fill", node.get("fill"), colour
    style_text = style or ""
    if any(token in style_text for token in ("!", "{", "}", "/*", '"', "'", "data:")):
        raise ValueError(f"Complex inline style at {node.get('id')}; inspect manually")
    declarations = []
    for item in style_text.split(";"):
        if not item.strip():
            continue
        name, delimiter, value = item.partition(":")
        if not delimiter or not name.strip() or not value.strip():
            raise ValueError(f"Unsupported inline style at {node.get('id')}")
        if name.strip().lower() != "fill":
            declarations.append(item)
    declarations.append(f"fill:{colour}")
    return "style", style, ";".join(declarations)


def build_plan(root, rows, spec, csv_name):
    index = elements_by_id(root)
    stylesheet = any(local_name(node) == "style" for node in root.iter())
    protected = spec.get("protected", [])
    if any(identifier not in index for identifier in protected):
        raise ValueError("A protected SVG ID is missing")
    locked = {node for identifier in protected for node in index[identifier].iter()}
    basis = spec["basis"].strip()
    if not basis:
        raise ValueError("Give the source of the threshold and legend meanings")
    bands = spec["bands"]
    if len(bands) < 2 or "below" in bands[-1] or any("below" not in band for band in bands[:-1]):
        raise ValueError("Use increasing upper boundaries followed by an open last band")
    thresholds = [number(band["below"]) for band in bands[:-1]]
    if any(a >= b for a, b in zip(thresholds, thresholds[1:])):
        raise ValueError("Upper boundaries must strictly increase")
    codes = [band["code"].strip() for band in bands]
    colours = [band["color"].lower() for band in bands]
    if (not all(codes) or len(set(codes)) != len(bands)
            or len(set(colours)) != len(bands)
            or not all(re.fullmatch(r"#[0-9a-f]{6}", colour) for colour in colours)):
        raise ValueError("Use distinct visible codes and distinct six-digit colours")

    selected = selected_rows(rows, spec)
    edits, records = [], []
    used = set()
    counts = [0] * len(bands)

    def add_pair(pair, colour, label, source):
        shape_id, label_id = pair
        for identifier, allowed in (
            (shape_id, {"rect", "path", "circle", "ellipse", "polygon"}),
            (label_id, {"text", "tspan"}),
        ):
            item = index.get(identifier)
            if item is None or item in locked or identifier in used or local_name(item) not in allowed:
                raise ValueError(f"Invalid, protected or reused SVG target: {identifier!r}")
            used.add(identifier)
        shape, text = index[shape_id], index[label_id]
        if len(text):
            raise ValueError(f"Use an editable leaf text at {label_id!r}")
        field, old, new = solid_fill(shape, colour, stylesheet)
        for identifier, attribute, before, after in (
            (shape_id, field, old, new), (label_id, "text", text.text, label),
        ):
            if before != after:
                edits.append({"id": identifier, "field": attribute, "old": before, "new": after,
                              "source": source, "reason": "Synchronize this visible object from the declared CSV mapping"})

    column = spec["columns"][1]
    unit = spec["unit"].strip()
    for key, (record, raw, value) in selected.items():
        band = sum(value >= threshold for threshold in thresholds)
        counts[band] += 1
        instances = spec["targets"][key]
        if not instances:
            raise ValueError(f"No declared SVG target for {key!r}")
        source = f"{csv_name}, data record {record}, column {column}; {basis}"
        for pair in instances:
            add_pair(pair, colours[band], f"{raw} {unit} [{codes[band]}]", source)
        records.append({"key": key, "record": record, "column": column, "value": raw,
                        "unit": unit, "code": codes[band], "targets": instances})
    for i, band in enumerate(bands):
        lower = f"{thresholds[i - 1]} ≤ x" if i else "x"
        limit = f"{lower} < {thresholds[i]}" if i < len(thresholds) else f"x ≥ {thresholds[-1]}"
        add_pair(band["legend"], colours[i], f"[{codes[i]}] {limit} {unit} (n={counts[i]})",
                 f"{basis}; counts from the selected records of {csv_name}")
    return {"protected": protected, "edits": edits, "records": records,
            "counts_by_entity": dict(zip(codes, counts))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    parser.add_argument("csv", type=Path)
    parser.add_argument("spec", type=Path)
    args = parser.parse_args()
    try:
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            result = build_plan(parse_svg(args.svg).getroot(), csv.DictReader(stream, strict=True),
                                read_json(args.spec), args.csv.name)
        result.update(source_svg_sha256=file_hash(args.svg), source_csv_sha256=file_hash(args.csv))
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        parser.exit(1, f"Cannot build a table edit plan: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
