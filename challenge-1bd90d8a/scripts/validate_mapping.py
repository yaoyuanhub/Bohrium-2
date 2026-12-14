#!/usr/bin/env python3
"""Validate the complete mapping ledger before rendering."""
import argparse
from collections import Counter, defaultdict
import sys

from chart_tool import (
    CATEGORIES, CHANNELS, MARKS, ToolError, chart_sources, coverage_for, endpoints, finite,
    gathered, geometry, is_text, load_json, scale_shape, table_cells, valid_id,
)


def validate(mapping, verify_source_hashes=False):
    """Validate ledger joins, field coverage and numeric encodings without the compiler."""
    errors, warnings = [], []
    if not isinstance(mapping, dict):
        return ["mapping must be an object"], []
    if not is_text(mapping.get("case_id")) or not isinstance(mapping.get("schema_version"), str):
        errors.append("case_id and schema_version are required")
    definitions = {
        "sources": "source_id", "tables": "table_id", "scales": "scale_id", "series": "series_id",
        "marks": "mark_id", "legend_entries": "legend_id", "mappings": "mapping_id",
    }
    registry = {section: gathered(mapping.get(section), key, section, errors)
                for section, key in definitions.items()}
    sources, table_records, scales, series, marks, legends, links = registry.values()
    chart_sources(sources, verify_source_hashes, errors)
    tables = {name: table_cells(name, item, sources, errors) for name, item in table_records.items()}
    for section in ("scales", "series", "marks", "legend_entries", "mappings"):
        for key, item in registry[section].items():
            locators = item.get("source_locators")
            if not isinstance(locators, list) or not locators or any(
                not isinstance(loc, dict) or loc.get("source_id") not in sources or not is_text(loc.get("locator"))
                for loc in locators
            ):
                errors.append(f"{key}: source locators are required for all linked records")
    for key, scale in scales.items():
        scale_shape(key, scale, errors, ledger=True)
    required = set()
    for sid, item in series.items():
        cols, rows = tables.get(item.get("table_id"), ({}, {}))
        selection = item.get("row_ids")
        if (not isinstance(selection, list) or not selection or not all(isinstance(r, str) and r in rows for r in selection)
                or len(selection) != len(set(selection))):
            errors.append(f"{sid}: invalid or duplicate series rows")
            continue
        if not is_text(item.get("label")) or not isinstance(item.get("style"), dict):
            errors.append(f"{sid}: series needs label and style")
        error = item.get("error")
        if error is not None and (not isinstance(error, dict) or not is_text(error.get("kind"))
                or error.get("representation") not in {"symmetric", "bounds", "magnitudes"}):
            errors.append(f"{sid}: invalid error declaration")
        for channel, field in coverage_for(item).items():
            if not isinstance(field, str) or field not in cols:
                errors.append(f"{sid}: undeclared {channel} column")
                continue
            if channel.startswith("error") and cols[field].get("unit") != cols.get(item.get("y_field"), {}).get("unit"):
                errors.append(f"{sid}: error unit differs from the y column")
            required.update((sid, row, channel, field) for row in selection)
    for key, mark in marks.items():
        owner = series.get(mark.get("series_id"), {})
        if (not valid_id(mark.get("svg_id")) or mark.get("mark_type") not in MARKS
                or mark.get("row_id") not in (owner.get("row_ids") or [])):
            errors.append(f"{key}: invalid mark type, row or SVG ID")
    if Counter(item.get("series_id") for item in legends.values()) != Counter(series.keys()):
        errors.append("each series requires one legend")
    for key, entry in legends.items():
        owner = series.get(entry.get("series_id"), {})
        if not valid_id(entry.get("svg_id")) or any(entry.get(k) != owner.get(k) for k in ("label", "style")):
            errors.append(f"{key}: legend ID, label or style differs from its series")
    for kind, index in (("mark", marks), ("legend", legends)):
        ids = [item.get("svg_id") for item in index.values() if valid_id(item.get("svg_id"))]
        if len(ids) != len(set(ids)):
            errors.append(f"duplicate {kind} SVG IDs")
    uncertainties = mapping.get("uncertainties")
    if not isinstance(uncertainties, list) or any(
        not isinstance(item, dict) or not valid_id(item.get("id"))
        or item.get("status") not in {"open", "resolved"} or not isinstance(item.get("affected_ids"), list)
        or any(not is_text(item.get(field)) for field in ("issue", "impact")) for item in uncertainties
    ):
        errors.append("invalid uncertainty list")
    if errors:
        return errors, warnings

    counts, groups, forward, reverse = Counter(), defaultdict(dict), defaultdict(list), defaultdict(list)
    band_values = defaultdict(list)
    for key, link in links.items():
        tid, row, field, mid, sid, channel = (link.get(k) for k in
            ("table_id", "row_id", "field", "mark_id", "series_id", "channel"))
        mark, owner, scale = marks.get(mid), series.get(sid), scales.get(link.get("scale_id"))
        cell = tables.get(tid, ({}, {}))[1].get(row, {}).get("cells", {}).get(field)
        if (channel not in CHANNELS or not all((mark, owner, scale, cell))
                or (sid, row, tid) != (mark["series_id"], mark["row_id"], owner["table_id"])):
            errors.append(f"{key}: invalid channel, scale, table, or row/mark join")
            continue
        if cell["status"] != "present":
            errors.append(f"{key}: missing or not_applicable cell cannot be plotted")
        if any(link.get(k) != cell[k] for k in ("raw", "value", "unit")) or scale["unit"] != cell["unit"]:
            errors.append(f"{key}: mapped raw/value/unit differs from the cell or scale")
        tolerance = link.get("tolerance", 1e-6)
        if not finite(tolerance) or tolerance < 0:
            errors.append(f"{key}: invalid scale tolerance")
        if channel in groups[mid]:
            errors.append(f"{key}: duplicate mark channel {channel}")
        groups[mid][channel] = link
        counts[sid, row, channel, field] += 1
        forward[f"{tid}|{row}|{field}"].append(key)
        reverse[mid].append(key)
        if channel == "x" and scale["type"] == "band":
            band_values[sid, link["scale_id"]].append(link.get("value"))
    for sid, row, channel, field in sorted(required):
        if counts[sid, row, channel, field] != 1:
            errors.append(f"{sid}/{row}: expected one {channel} link for {field}")
    for (sid, axis), values in band_values.items():
        if Counter(values) != Counter(scales[axis]["domain"]):
            errors.append(f"{sid}/{axis}: categories must cover the axis domain once")
    for key, index in (("cell_to_marks", forward), ("mark_to_cells", reverse)):
        if mapping.get(key) != {value: sorted(ids) for value, ids in index.items()}:
            errors.append(f"{key}: backlinks differ from the mapping records")
    if errors:
        return errors, warnings

    for mid, mark in marks.items():
        channels = groups[mid]
        if not channels:
            errors.append(f"{mid}: mark has no cell mappings")
        for channel, item in channels.items():
            scale = scales[item["scale_id"]]
            value, key = item["value"], item["mapping_id"]
            if scale["type"] in CATEGORIES:
                if value not in scale["domain"]:
                    errors.append(f"{key}: category outside the scale domain")
                continue
            try:
                slot = "expected_coordinate"
                if channel.startswith("error"):
                    center = channels["y"]
                    if center["scale_id"] != item["scale_id"]:
                        raise ToolError("error and y value require the same scale")
                    representation = series[mark["series_id"]]["error"]["representation"]
                    low, high = endpoints(channels, representation)
                    edges = tuple(geometry(scale, v) for v in (low, high))
                    target = edges[channel == "error_high"]
                    if representation != "bounds":
                        slot = "expected_length"
                        origin = geometry(scale, center["value"])
                        if scale["type"] == "linear":
                            target = abs(geometry(scale, value) - geometry(scale, 0))
                        elif channel == "error":
                            target = abs(edges[1] - edges[0])
                        else:
                            target = abs(origin - target)
                    elif not min(scale["domain"]) <= value <= max(scale["domain"]):
                        warnings.append(f"{key}: value outside scale domain")
                else:
                    target = geometry(scale, value)
                    if channel == "color":
                        continue
                    if not min(scale["domain"]) <= value <= max(scale["domain"]):
                        warnings.append(f"{key}: value outside scale domain")
                observed = item.get(slot)
                if not finite(observed) or abs(observed-target) > item.get("tolerance", 1e-6):
                    errors.append(f"{key}: {slot} differs from the scale geometry")
            except (TypeError, ValueError, KeyError, ZeroDivisionError) as exc:
                errors.append(f"{key}: {exc}")
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mapping")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--verify-source-hashes", action="store_true")
    args = parser.parse_args(argv)
    try:
        mapping = load_json(args.mapping)
    except ToolError as exc:
        print("INPUT ERROR: " + str(exc), file=sys.stderr)
        return 2
    try:
        errors, warnings = validate(mapping, args.verify_source_hashes)
    except (ToolError, TypeError, KeyError) as exc:
        errors, warnings = [str(exc)], []
    for warning in warnings:
        print("WARNING: " + warning, file=sys.stderr)
    for error in errors:
        print("ERROR: " + error, file=sys.stderr)
    if errors or (args.strict and warnings):
        print(f"FAIL: {len(errors)} errors, {len(warnings)} warnings", file=sys.stderr)
        return 1
    print(f"PASS: exact source-cell/mark mapping; 0 errors, {len(warnings)} warnings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
