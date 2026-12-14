#!/usr/bin/env python3
"""Source-linked scientific chart compiler and independent SVG readback."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
import copy
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import importlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr
import zipfile
import zlib

TOOL_VERSION = "1.2.0"
ID_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*\Z")
HEX_RE = re.compile(r"[0-9a-f]{64}\Z")
COLOR_RE = re.compile(r"#[\da-fA-F]{6}\Z")
MARKS = {"bar", "point", "line", "area", "errorbar", "text", "heatmap_cell"}
CATEGORIES = {"band", "categorical"}
CHANNELS = {"x", "y", "color", "error", "error_low", "error_high"}
NUMERIC = {"linear", "log"}
LAYERS = ("layer-data", "layer-axes", "layer-labels", "layer-legend")
SVG_NS = "http://www.w3.org/2000/svg"


class ToolError(ValueError):
    """Invalid evidence, incompatible geometry, or an undeliverable artifact."""


def require(condition, reason):
    if not condition:
        raise ToolError(reason)


def unique_json(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, f"duplicate JSON key {key!r}")
        value[key] = item
    return value


def finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def strict_real(text):
    value = float(text)
    require(finite(value), f"non-finite or overflowing number {text}")
    return value


def invalid_constant(token):
    raise ToolError(f"unsupported numeric constant {token}")


def decode_json(text):
    value = json.loads(text, object_pairs_hook=unique_json, parse_float=strict_real,
                       parse_constant=invalid_constant)
    # Integers parsed by JSON may also exceed the renderer's numeric range.
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif type(item) in (int, float):
            require(finite(item), "JSON contains a number outside the supported range")
    return value


def load_json(path):
    try:
        return decode_json(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ToolError(f"cannot read JSON {path}: {exc}") from exc


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_bytes(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def atomic_json(path, value):
    atomic_bytes(path, json_bytes(value))


def snapshot(paths):
    return {p: p.read_bytes() if p.is_file() else None for p in paths}


def restore(entries):
    for path, content in entries.items():
        if content is None:
            path.unlink(missing_ok=True)
        else:
            atomic_bytes(path, content)


@contextmanager
def output_guard(directory):
    """Serialize writers of a directory without adding a file to the deliverables."""
    canonical = os.path.normcase(str(Path(directory).resolve()))
    lock_dir = Path(tempfile.gettempdir())/"source-value-chart-writers"
    lock_dir.mkdir(exist_ok=True)
    lock_file = lock_dir/sha256_bytes(os.fsencode(canonical))
    with lock_file.open("a+b") as handle:
        if os.name=="nt":
            import msvcrt
            if handle.tell()==0:
                handle.write(b"\0")
                handle.flush()

            def acquire():
                handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)

            def release():
                handle.seek(0)
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)

            def release():
                fcntl.flock(handle,fcntl.LOCK_UN)

        deadline=time.monotonic()+15
        while True:
            try:
                acquire()
                break
            except OSError as exc:
                if time.monotonic()>=deadline:
                    raise ToolError(f"another writer is active for {directory}") from exc
                time.sleep(.05)
        try:
            yield
        finally:
            release()


def schema_value(spec):
    if not isinstance(spec, dict):
        if isinstance(spec, list):
            return []
        return "" if isinstance(spec, str) else None
    for key in ("const", "default"):
        if key in spec:
            return copy.deepcopy(spec[key])
    if isinstance(spec.get("enum"), list) and spec["enum"]:
        return copy.deepcopy(spec["enum"][0])
    kind = spec.get("type")
    if isinstance(kind, list):
        kind = next((part for part in kind if part != "null"), "null")
    if kind == "object":
        return {key: schema_value(value) for key, value in spec.get("properties", {}).items()}
    if isinstance(kind, str):
        return {"string": "", "boolean": False, "number": 0, "integer": 0,
                "array": [], "null": None}.get(kind)
    return {key: schema_value(value) for key, value in spec.items()}


def init_result(case_path, output, contract_snapshot=None):
    case = load_json(case_path)
    require(isinstance(case, dict) and type(case.get("case_id")) in (str, int),
            "case.json must provide case_id")
    contract = case.get("output_contract")
    require(isinstance(contract, dict), "output_contract must be an object")
    properties = contract.get("properties")
    fields = properties if contract.get("type") == "object" and isinstance(properties, dict) else contract
    initial = {name: schema_value(value) for name, value in fields.items()}
    initial.update(case_id=case["case_id"], status="partial", failures=[],
                   uncertainties=[{"kind": "initialization",
                                   "message": "Result initialized before extraction/rendering; sources and artifacts are not yet validated."}],
                   provenance={"state": "initialized_before_extraction", "tool_version": TOOL_VERSION,
                               "case_path": str(case_path)})
    atomic_json(output, initial)
    if contract_snapshot:
        atomic_json(contract_snapshot, contract)
    return initial


def local_name(value):
    return value.rsplit("}", 1)[-1]


def column_number(letters):
    require(isinstance(letters, str) and re.fullmatch(r"[A-Za-z]+", letters),
            f"source_column must be a spreadsheet column letter: {letters!r}")
    result = 0
    for ch in letters.upper():
        result = result * 26 + ord(ch) - 64
    return result


def xml_members(root, name):
    return [child for child in root.iter() if local_name(child.tag) == name]


def spreadsheet_text(node):
    return "".join(part.text or "" for part in xml_members(node, "t"))


def xlsx_cells(path, descriptor):
    with zipfile.ZipFile(path) as archive:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = {s.get("name"): next((v for k, v in s.attrib.items() if local_name(k) == "id"), None)
                  for s in xml_members(workbook, "sheet")}
        name = descriptor.get("sheet")
        if not name:
            hint = re.search(r"""(?i)\bsheet\s+['"]([^'"]+)['"]""", descriptor.get("locator", ""))
            name = hint.group(1) if hint else next(iter(sheets)) if len(sheets) == 1 else None
        require(name in sheets, "XLSX worksheet must be specified and exist")
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        rel = next((v for v in relationships if v.get("Id") == sheets[name]), None)
        require(rel is not None and rel.get("TargetMode") != "External", "worksheet relationship missing")
        target = rel.get("Target", "")
        target = target.lstrip("/") if target.startswith("/") else str(PurePosixPath("xl", target))
        require(target.startswith("xl/") and ".." not in PurePosixPath(target).parts, "invalid worksheet path")
        worksheet = ET.fromstring(archive.read(target))
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [spreadsheet_text(si) for si in xml_members(
                ET.fromstring(archive.read("xl/sharedStrings.xml")), "si")]
        rows = {}
        for row_node in xml_members(worksheet, "row"):
            row_number = int(row_node.get("r") or 0)
            require(row_number > 0, "XLSX row requires a positive physical index")
            require(row_number not in rows, f"duplicate XLSX row {row_number}")
            cells = rows[row_number] = {}
            for cell in row_node:
                if local_name(cell.tag) != "c":
                    continue
                address = re.fullmatch(r"([A-Za-z]+)[1-9][0-9]*", cell.get("r", ""))
                require(address, "XLSX cell requires an A1 reference")
                column = column_number(address[1])
                raw_node = next((item for item in cell if local_name(item.tag) == "v"), None)
                raw = raw_node.text if raw_node is not None else None
                kind = cell.get("t")
                if kind == "inlineStr":
                    inline = next((item for item in cell if local_name(item.tag) == "is"), None)
                    raw = "".join(inline.itertext()) if inline is not None else ""
                elif kind == "s" and raw is not None:
                    try:
                        raw = strings[int(raw)]
                    except (ValueError, IndexError) as exc:
                        raise ToolError(f"invalid XLSX shared string at {cell.get('r')}") from exc
                cells[column] = raw if raw is not None else ""
        header_row = descriptor.get("header_row", 1)
        require(type(header_row) is int and header_row > 0, "XLSX header_row must be a positive integer")
        header_cells = rows.get(header_row, {})
        header = [header_cells.get(index, "") for index in range(1, max(header_cells, default=0) + 1)]
        return {"header": header, "rows": rows, "xlsx_sparse": True,
                "row_convention": "one-based physical worksheet row"}


def read_source_table(path, descriptor):
    path = Path(path)
    try:
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.reader(handle))
            require(bool(rows), "CSV has no header")
            return {"rows": rows[1:], "header": rows[0],
                    "row_convention": "one-based data record excluding header"}
        if path.suffix.lower() == ".xlsx":
            return xlsx_cells(path, descriptor)
        raise ToolError("mechanical raw-cell audit supports CSV/XLSX; review other sources from their evidence")
    except (ValueError, OSError, UnicodeError, zipfile.BadZipFile, ET.ParseError, csv.Error, KeyError) as exc:
        raise ToolError(f"cannot read {path}: {exc}") from exc


def actual_cell(table, row, column):
    source_row = row.get("source_row")
    require(re.fullmatch(r"[1-9][0-9]*", str(source_row).strip()),
            f"invalid physical source row {source_row!r}")
    r, c = int(source_row), column_number(column.get("source_column"))
    if table.get("xlsx_sparse"):
        return table["rows"].get(r, {}).get(c, "")
    values = table["rows"][r - 1] if r <= len(table["rows"]) else []
    return values[c - 1] if c <= len(values) else ""


def decimal_literal(raw):
    try:
        return Decimal(raw.strip())
    except (AttributeError, InvalidOperation):
        return None


def invalid_numeric_literal(raw):
    value = decimal_literal(raw)
    return value is not None and (not value.is_finite() or not math.isfinite(float(value)))


def raw_matches(raw, value):
    if isinstance(value, str):
        return raw == value
    actual = decimal_literal(raw)
    return finite(value) and actual is not None and actual.is_finite() and actual == Decimal(str(value))


def cell_key(value):
    return "|".join(value[key] for key in ("table_id", "row_id", "field"))


def keyed(records, key):
    return {entry[key]: entry for entry in records}


def geometry(scale, value):
    start, finish = scale["range"]
    domain = scale["domain"]
    if scale["type"] in CATEGORIES:
        require(value in domain, f"{value!r} is absent from {scale['scale_id']}")
        return start + (domain.index(value) + 0.5) * ((finish - start) / len(domain))
    else:
        require(finite(value), "numeric scale requires a finite value")
        lo, hi = domain
        if scale["type"] == "log":
            require(value > 0 and lo > 0 and hi > 0, "log-scale values must be positive")
            lo, hi, value = map(math.log10, (lo, hi, value))
        fraction = (value - lo) / (hi - lo)
    return start + (finish - start) * fraction


def from_geometry(scale, position):
    start, finish = scale["range"]
    lo, hi = scale["domain"]
    fraction = (position - start) / (finish - start)
    if scale["type"] == "log":
        return 10 ** (math.log10(lo) + (math.log10(hi) - math.log10(lo)) * fraction)
    return lo + (hi - lo) * fraction


def group_links(mapping):
    by_mark = defaultdict(dict)
    for item in mapping["mappings"]:
        channels = by_mark[item["mark_id"]]
        require(item["channel"] not in channels, f"duplicate channel for {item['mark_id']}: {item['channel']}")
        channels[item["channel"]] = item
    return by_mark


def make_indexes(mappings):
    cells, marks = defaultdict(list), defaultdict(list)
    for item in mappings:
        cells[cell_key(item)].append(item["mapping_id"])
        marks[item["mark_id"]].append(item["mapping_id"])
    return {key: sorted(ids) for key, ids in cells.items()}, {key: sorted(ids) for key, ids in marks.items()}


def endpoints(maps, representation):
    center = maps["y"]["value"]
    if representation == "symmetric":
        error = maps["error"]["value"]
        require(error >= 0, "negative supplied uncertainty")
        return center - error, center + error
    low, high = maps["error_low"]["value"], maps["error_high"]["value"]
    if representation == "bounds":
        require(low <= high, "reported bounds are reversed")
        return low, high
    require(low >= 0 and high >= 0, "negative supplied uncertainty")
    return center - low, center + high


def expected_amount(channel, scale, maps, representation):
    value = maps[channel]["value"]
    if representation == "bounds":
        return "expected_coordinate", geometry(scale, value)
    if scale["type"] == "linear":
        return "expected_length", abs(geometry(scale, value) - geometry(scale, 0))
    center = maps["y"]["value"]
    start = center if channel == "error_high" else center - value
    end = center if channel == "error_low" else center + value
    require(min(start, end, center) > 0, "log-scale error endpoint is not positive")
    return "expected_length", abs(geometry(scale, end) - geometry(scale, start))


def regenerate_geometry(mapping):
    scales = keyed(mapping["scales"], "scale_id")
    series = keyed(mapping["series"], "series_id")
    by_mark = group_links(mapping)
    for item in mapping["mappings"]:
        channel = item["channel"]
        scale = scales[item["scale_id"]]
        if scale["type"] in CATEGORIES:
            item.pop("expected_coordinate", None)
            item.pop("expected_length", None)
            continue
        if channel.startswith("error"):
            error = series[item["series_id"]]["error"]["representation"]
            key, expected = expected_amount(channel, scale, by_mark[item["mark_id"]], error)
        elif channel in {"x", "y"}:
            key, expected = "expected_coordinate", geometry(scale, item["value"])
        else:
            continue
        other = "expected_length" if key == "expected_coordinate" else "expected_coordinate"
        item.pop(other, None)
        previous = item.get(key)
        if not finite(previous) or abs(previous - expected) > item.get("tolerance", 1e-6):
            item[key] = expected
    mapping["cell_to_marks"], mapping["mark_to_cells"] = make_indexes(mapping["mappings"])
    return mapping


def is_text(s):
    return isinstance(s, str) and bool(s.strip())


def valid_id(s):
    return isinstance(s, str) and bool(ID_RE.fullmatch(s))


def pair(value):
    return isinstance(value, list) and len(value) == 2 and all(map(finite, value))


def gathered(items, id_field, area, errors):
    if not isinstance(items, list):
        errors.append(f"{area}: expected an array")
        return {}
    index = {}
    for item in items:
        if not isinstance(item, dict) or not valid_id(item.get(id_field)):
            errors.append(f"{area}: invalid {id_field}")
        elif item[id_field] in index:
            errors.append(f"{area}: duplicate {id_field}: {item[id_field]}")
        else:
            index[item[id_field]] = item
    return index


def chart_sources(sources, verify, errors):
    for sid, record in sources.items():
        path, digest = record.get("path"), record.get("sha256")
        if not is_text(path) or not is_text(record.get("kind")):
            errors.append(f"{sid}: source path and kind are required")
            continue
        synthetic = path.startswith("synthetic://")
        if (not synthetic or digest is not None) and not (isinstance(digest, str) and HEX_RE.fullmatch(digest)):
            errors.append(f"{sid}: missing or invalid sha256")
        if verify:
            if synthetic:
                errors.append(f"{sid}: synthetic sources cannot pass physical hash verification")
                continue
            try:
                if sha256_file(path) != digest:
                    errors.append(f"{sid}: actual source SHA-256 differs")
            except OSError as exc:
                errors.append(f"{sid}: cannot hash source: {exc}")


def table_cells(table_id, table, sources, errors):
    if table.get("source_id") not in sources or not is_text(table.get("locator")):
        errors.append(f"{table_id}: source and table locator are required")
    cols = gathered(table.get("columns"), "name", f"{table_id}.columns", errors)
    rows = gathered(table.get("rows"), "row_id", f"{table_id}.rows", errors)
    if not cols:
        errors.append(f"{table_id}: no table columns")
    for field, col in cols.items():
        if any(not is_text(col.get(key)) for key in ("label", "unit", "source_column")):
            errors.append(f"{table_id}.{field}: label, unit and source_column required")
    for values, field, upper in ((cols, "source_column", True), (rows, "source_row", False)):
        locations = [str(item.get(field)).strip() for item in values.values()]
        if upper:
            locations = [name.upper() for name in locations]
        for locator, count in Counter(locations).items():
            if count > 1:
                errors.append(f"{table_id}: duplicate {field} {locator}")
    for rid, row in rows.items():
        if not (is_text(row.get("source_row")) or type(row.get("source_row")) is int):
            errors.append(f"{table_id}.{rid}: invalid source_row")
        cells = row.get("cells")
        if not isinstance(cells, dict) or cells.keys() != cols.keys():
            errors.append(f"{table_id}.{rid}: cells must equal declared columns")
            continue
        for field, cell in cells.items():
            where = f"{table_id}|{rid}|{field}"
            if not isinstance(cell, dict):
                errors.append(f"{where}: cell is not an object")
                continue
            status, value = cell.get("status"), cell.get("value")
            if cell.get("unit") != cols[field].get("unit") or "raw" not in cell:
                errors.append(f"{where}: raw literal and matching column unit required")
            if status == "present":
                if not (isinstance(value, str) or finite(value)):
                    errors.append(f"{where}: present value must be finite or textual")
            elif status not in ("missing", "not_applicable") or value is not None:
                errors.append(f"{where}: missing/not_applicable must carry null")
    return cols, rows


def scale_shape(sid, scale, errors, *, ledger=False):
    kind, domain = scale.get("type"), scale.get("domain")
    label, unit = scale.get("label"), scale.get("unit")
    good = pair(scale.get("range"))
    good = good and is_text(label) and is_text(unit) and is_text(scale.get("axis"))
    good = good and (unit == "unitless" or unit in label) and valid_id(scale.get("label_svg_id"))
    if kind in NUMERIC:
        good = good and pair(domain) and domain[0] != domain[1] and (kind != "log" or min(domain) > 0)
    elif kind in CATEGORIES:
        good = good and isinstance(domain, list) and bool(domain) and all(map(is_text, domain))
        good = good and len(set(domain)) == len(domain)
        ids = scale.get("tick_svg_ids")
        if kind == "band" and ledger:
            good = good and isinstance(ids, dict) and set(ids) == set(domain)
        if ids is not None and kind == "band":
            good = good and isinstance(ids, dict) and all(map(valid_id, ids.values()))
    else:
        good = False
    if not good:
        errors.append(f"{sid}: invalid scale domain/range, tick IDs or label/unit")


def coverage_for(ser):
    required = {"x": ser.get("x_field"), "y": ser.get("y_field")}
    err = ser.get("error")
    if isinstance(err, dict):
        if err.get("representation") == "symmetric":
            required["error"] = err.get("field")
        else:
            required.update(error_low=err.get("low_field"), error_high=err.get("high_field"))
    return required


def validate_mapping(mapping, verify_source_hashes=False):
    errors, warnings = [], []
    if not isinstance(mapping, dict):
        return ["mapping must be an object"], []
    if not is_text(mapping.get("case_id")) or not is_text(mapping.get("schema_version")):
        errors.append("mapping case_id and schema_version are required")
    specs = (("sources", "source_id"), ("tables", "table_id"), ("series", "series_id"),
             ("scales", "scale_id"), ("marks", "mark_id"), ("mappings", "mapping_id"),
             ("legend_entries", "legend_id"))
    sources, tables, series, scales, marks, mappings, legends = [
        gathered(mapping.get(name), key, name, errors) for name, key in specs]
    chart_sources(sources, verify_source_hashes, errors)
    table_index = {tid: table_cells(tid, table, sources, errors) for tid, table in tables.items()}

    def locators(index):
        for key, item in index.items():
            locs = item.get("source_locators")
            if not isinstance(locs, list) or not locs or any(
                not isinstance(loc, dict) or loc.get("source_id") not in sources or
                not is_text(loc.get("locator")) for loc in locs
            ):
                errors.append(f"{key}: valid source_locators are required")

    for index in (series, scales, marks, mappings, legends):
        locators(index)
    for sid, ser in series.items():
        cols, rows = table_index.get(ser.get("table_id"), ({}, {}))
        row_ids = ser.get("row_ids")
        if (not isinstance(row_ids, list) or not row_ids or not all(isinstance(r, str) and r in rows for r in row_ids)
                or len(set(row_ids)) != len(row_ids)):
            errors.append(f"{sid}: invalid or duplicate row_ids")
        fields = coverage_for(ser)
        if any(not isinstance(field, str) or field not in cols for field in fields.values()):
            errors.append(f"{sid}: x/y/error fields must be declared table columns")
        if not is_text(ser.get("label")) or not isinstance(ser.get("style"), dict):
            errors.append(f"{sid}: series label and style required")
        err = ser.get("error")
        if err is not None and (not isinstance(err, dict) or not is_text(err.get("kind"))
                                or err.get("representation") not in ("symmetric", "bounds", "magnitudes")):
            errors.append(f"{sid}: invalid error representation or kind")
        elif err:
            unit = cols.get(fields["y"], {}).get("unit")
            if any(cols.get(field, {}).get("unit") != unit for k, field in fields.items() if k.startswith("error")):
                errors.append(f"{sid}: error and y units differ")
    for sid, scale in scales.items():
        scale_shape(sid, scale, errors)
    svg_ids = []
    for mid, mark in marks.items():
        ser = series.get(mark.get("series_id"))
        if not ser or mark.get("row_id") not in (ser.get("row_ids") or []):
            errors.append(f"{mid}: mark must reference a series row")
        if mark.get("mark_type") not in MARKS or not valid_id(mark.get("svg_id")):
            errors.append(f"{mid}: invalid mark type or SVG ID")
        svg_ids.append(mark.get("svg_id"))
    legend_series = []
    for lid, entry in legends.items():
        sid = entry.get("series_id")
        legend_series.append(sid)
        ser = series.get(sid)
        if not ser or any(ser.get(key) != entry.get(key) for key in ("label", "style")):
            errors.append(f"{lid}: legend must match its series label and style")
        if not valid_id(entry.get("svg_id")):
            errors.append(f"{lid}: invalid legend SVG ID")
        svg_ids.append(entry.get("svg_id"))
    if Counter(legend_series) != Counter(series.keys()):
        errors.append("each series requires exactly one legend entry")
    for scale in scales.values():
        svg_ids.append(scale.get("label_svg_id"))
        if isinstance(scale.get("tick_svg_ids"), dict):
            svg_ids.extend(scale["tick_svg_ids"].values())
    valid_svg_ids = [item for item in svg_ids if valid_id(item)]
    if len(set(valid_svg_ids)) != len(valid_svg_ids):
        errors.append("duplicate declared SVG IDs")

    observed = defaultdict(dict)
    coverage = defaultdict(Counter)
    for mid, item in mappings.items():
        sid, mark_id, rid = (item.get(k) for k in ("series_id", "mark_id", "row_id"))
        channel, field = item.get("channel"), item.get("field")
        scale = scales.get(item.get("scale_id"))
        mark, ser = marks.get(mark_id), series.get(sid)
        tid = item.get("table_id")
        _, rows = table_index.get(tid, ({}, {}))
        raw_cells = rows.get(rid, {}).get("cells", {})
        cell = raw_cells.get(field) if isinstance(raw_cells, dict) else None
        if channel not in CHANNELS or not scale or not mark or not ser or not isinstance(cell, dict):
            errors.append(f"{mid}: invalid channel, scale, mark, series, table/row or cell reference")
            continue
        if (mark.get("series_id"), mark.get("row_id"), ser.get("table_id")) != (sid, rid, tid):
            errors.append(f"{mid}: table/series/row/mark references disagree")
        if cell.get("status") != "present":
            errors.append(f"{mid}: missing/not_applicable cell cannot be plotted")
        if any(key not in item or item[key] != cell.get(key) for key in ("raw", "value", "unit")):
            errors.append(f"{mid}: raw/value/unit differs from frozen cell")
        if item.get("unit") != scale.get("unit"):
            errors.append(f"{mid}: mapping and scale units differ")
        axis = "y" if channel.startswith("error") else channel
        if scale.get("axis") != axis:
            errors.append(f"{mid}: channel uses a different scale axis")
        tolerance = item.get("tolerance", 1e-6)
        if not finite(tolerance) or tolerance < 0:
            errors.append(f"{mid}: invalid tolerance")
        if channel in observed[mark_id]:
            errors.append(f"{mid}: duplicate mapped channel {channel} for {mark_id}")
        observed[mark_id][channel] = item
        coverage[(sid, rid)][(channel, field)] += 1

    uncertainties = mapping.get("uncertainties")
    if not isinstance(uncertainties, list):
        errors.append("uncertainties must be an array")
    else:
        seen = set()
        for uncertainty in uncertainties:
            if (not isinstance(uncertainty, dict) or not valid_id(uncertainty.get("id"))
                    or any(not is_text(uncertainty.get(k)) for k in ("issue", "impact"))
                    or uncertainty.get("status") not in ("open", "resolved")
                    or not isinstance(uncertainty.get("affected_ids"), list)):
                errors.append("invalid uncertainty entry")
            elif uncertainty["id"] in seen:
                errors.append(f"duplicate uncertainty ID: {uncertainty['id']}")
            else:
                seen.add(uncertainty["id"])
    if errors:
        return errors, warnings

    for sid, ser in series.items():
        expected = coverage_for(ser)
        for row in ser["row_ids"]:
            row_coverage = coverage[(sid, row)]
            for channel, field in expected.items():
                if row_coverage[(channel, field)] != 1:
                    errors.append(f"{sid}/{row}: exactly one {channel} mapping required for {field}")
    grouped_categories, heatmap_cells = defaultdict(list), set()
    for mark_id, mark in marks.items():
        channels = observed[mark_id]
        ser = series[mark["series_id"]]
        required = set(coverage_for(ser))
        if mark["mark_type"] == "heatmap_cell":
            required.add("color")
        if not required <= channels.keys():
            errors.append(f"{mark_id}: missing mark channels {sorted(required-channels.keys())}")
            continue
        if set(channels) - (required | {"color"}):
            errors.append(f"{mark_id}: error channels not declared by the series")
        if "color" in channels and mark["mark_type"] != "heatmap_cell":
            errors.append(f"{mark_id}: the standalone builder renders color-scale values on heatmap cells")
        if mark["mark_type"] == "heatmap_cell":
            x, y = channels["x"], channels["y"]
            position = (x["scale_id"], x["value"], y["scale_id"], y["value"])
            if position in heatmap_cells:
                errors.append(f"{mark_id}: duplicate heatmap position")
            heatmap_cells.add(position)
        error_rep = ser.get("error", {}).get("representation") if ser.get("error") else None
        for channel, item in channels.items():
            scale = scales[item["scale_id"]]
            kind = scale["type"]
            value = item["value"]
            try:
                if channel.startswith("error"):
                    y_scale = scales[channels["y"]["scale_id"]]
                    require(error_rep and y_scale == scale and kind in NUMERIC,
                            "error scale must be the same numeric y scale")
                    low, high = endpoints(channels, error_rep)
                    if low < min(scale["domain"]) or high > max(scale["domain"]):
                        warnings.append(f"{item['mapping_id']}: error endpoint outside declared scale domain")
                    key, expected_value = expected_amount(channel, scale, channels, error_rep)
                elif kind in CATEGORIES:
                    geometry(scale, value)
                    if channel == "x" and kind == "band" and mark["mark_type"] != "heatmap_cell":
                        grouped_categories[(mark["series_id"], item["scale_id"])].append(value)
                    continue
                else:
                    require(finite(value), "expected finite number")
                    expected_value = geometry(scale, value)
                    if not min(scale["domain"]) <= value <= max(scale["domain"]):
                        warnings.append(f"{item['mapping_id']}: value outside declared scale domain")
                    key = "expected_coordinate"
                claimed = item.get(key)
                if channel == "color" and claimed is None:
                    continue
                if not finite(claimed) or abs(claimed - expected_value) > item.get("tolerance", 1e-6):
                    errors.append(f"{item['mapping_id']}: {key} differs from scale geometry ({expected_value:.12g})")
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as exc:
                errors.append(f"{item['mapping_id']}: {exc}")
    for (sid, scale_id), labels in grouped_categories.items():
        if Counter(labels) != Counter(scales[scale_id]["domain"]):
            errors.append(f"{sid} {scale_id}: categories must cover each label exactly once")
    cells, rev = make_indexes(list(mappings.values()))
    if mapping.get("cell_to_marks") != cells:
        errors.append("cell_to_marks differs from the sorted cell-to-mapping index")
    if mapping.get("mark_to_cells") != rev:
        errors.append("mark_to_cells differs from the sorted mark-to-mapping index")
    return errors, warnings


def audit_source_mapping(mapping, verify_hashes=True):
    require(isinstance(mapping, dict), "mapping must be an object")
    sources = {item.get("source_id"): item for item in mapping.get("sources", []) if isinstance(item, dict)}
    audits, issues = [], []

    def issue(code, message):
        issues.append({"severity": "error", "code": code, "message": message})

    for descriptor in mapping.get("tables", []):
        tid = descriptor.get("table_id", "<unknown>")
        source = sources.get(descriptor.get("source_id"))
        if source is None:
            issue("unknown_source", f"{tid}: source_id is unknown")
            continue
        if str(source.get("path", "")).startswith("synthetic://"):
            audits.append({"table_id": tid, "status": "synthetic_not_case_evidence"})
            continue
        path = Path(source.get("path", ""))
        count_before = len(issues)
        if verify_hashes and (not path.is_file() or sha256_file(path) != source.get("sha256")):
            issue("source_hash", f"{tid}: actual source hash/path differs from frozen record")
            continue
        try:
            table = read_source_table(path, descriptor)
        except (OSError, ToolError) as exc:
            issue("source_read", f"{tid}: {exc}")
            continue
        headers = sorted(name for name, qty in Counter(table["header"]).items() if name and qty > 1)
        for name in headers:
            issue("duplicate_source_header", f"{tid}: duplicate header {name!r}")
        row_frequency = Counter(row.get("source_row") for row in descriptor.get("rows", []))
        for location in sorted((key for key, n in row_frequency.items() if n > 1), key=str):
            issue("duplicate_source_row", f"{tid}: multiple frozen rows reference source row {location!r}")
        col_frequency = Counter(str(col.get("source_column", "")).upper() for col in descriptor.get("columns", []))
        for location in sorted(key for key, n in col_frequency.items() if n > 1):
            issue("duplicate_source_column", f"{tid}: multiple frozen columns reference {location}")
        counts = dict(cells=0, zero=0, missing=0, nonfinite=0)
        for row in descriptor.get("rows", []):
            for col in descriptor.get("columns", []):
                field = col.get("name")
                cell = row.get("cells", {}).get(field, {})
                label = (f"{tid}|{row.get('row_id')}|{field} "
                         f"(source row {row.get('source_row')}, column {col.get('source_column')})")
                counts["cells"] += 1
                try:
                    raw = actual_cell(table, row, col)
                except ToolError as exc:
                    issue("source_locator", f"{label}: {exc}")
                    continue
                if raw != cell.get("raw"):
                    issue("raw_literal", f"{label}: frozen raw {cell.get('raw')!r} != actual {raw!r}")
                if invalid_numeric_literal(raw):
                    counts["nonfinite"] += 1
                    issue("nonfinite_source", f"{label}: non-finite source literal {raw!r} must not be plotted")
                if cell.get("status") != "present":
                    counts["missing"] += 1
                    if raw == "" and cell.get("value") is not None:
                        issue("missing_value", f"{label}: blank/missing cell must have value null")
                elif not raw.strip():
                    counts["missing"] += 1
                    issue("unexpected_missing", f"{label}: present frozen cell is blank in actual source")
                elif not raw_matches(raw, cell.get("value")):
                    issue("typed_value", f"{label}: frozen typed value does not equal actual literal")
                elif finite(cell.get("value")) and cell["value"] == 0:
                    counts["zero"] += 1
        audits.append({"table_id": tid, "source_id": source.get("source_id"), "path": str(path),
                       "sha256": sha256_file(path), "status": "pass" if len(issues) == count_before else "fail",
                       "header": table["header"], "row_convention": table["row_convention"],
                       "counts": counts, "duplicate_headers": headers})
    return {"schema_version": "1.1", "status": "fail" if issues else "pass", "tables": audits,
            "issues": issues, "note": "Exact CSV/XLSX cell reread; units and scientific meaning still require the mapping ledger and human review."}


def freeze_agreement(data, mapping):
    require(isinstance(data, dict) and isinstance(mapping, dict), "data and mapping must be objects")
    for field in ("case_id", "tables", "sources"):
        require(field in data and data[field] == mapping.get(field), f"frozen {field} differs from the mapping")


def update_cell(data_path, mapping_path, table_id, row_id, field, raw, value, unit,
                source_path, source_sha256, out_data, out_mapping):
    data, mapping = load_json(data_path), load_json(mapping_path)
    require(isinstance(raw, str) and is_text(unit) and (isinstance(value, str) or finite(value)),
            "updated raw/unit and a finite typed value are required")
    out_data, out_mapping, source_path = map(Path, (out_data, out_mapping, source_path))
    require(out_data.resolve() != out_mapping.resolve() and
            source_path.resolve() not in {out_data.resolve(), out_mapping.resolve()},
            "frozen outputs must be distinct and may not replace a source file")
    require(isinstance(source_sha256, str) and HEX_RE.fullmatch(source_sha256) and
            source_path.is_file() and sha256_file(source_path) == source_sha256,
            "source path/hash does not match actual updated source bytes")
    descriptor = keyed(data["tables"], "table_id").get(table_id)
    require(descriptor is not None, f"unknown table {table_id}")
    row = keyed(descriptor["rows"], "row_id").get(row_id)
    col = keyed(descriptor["columns"], "name").get(field)
    require(row is not None and col is not None and col["unit"] == unit,
            "unknown source cell or changed unit; review the mapping before updating")
    table = read_source_table(source_path, descriptor)
    repeated = sorted(name for name, count in Counter(table["header"]).items() if name and count > 1)
    require(not repeated, f"duplicate source header(s): {', '.join(repeated)}")
    observed = actual_cell(table, row, col)
    require(observed.strip(),
            f"actual source cell is missing/blank at row {row['source_row']}, column {col['source_column']}")
    require(observed == raw, f"updated raw literal {raw!r} differs from actual source literal {observed!r}")
    require(raw_matches(observed, value), "updated typed value differs from the actual source literal or is non-finite")
    require(sha256_file(source_path) == source_sha256, "source changed during the update")
    before = copy.deepcopy(row["cells"][field])
    after = {**before, "raw": raw, "value": value, "unit": unit, "status": "present"}
    row["cells"][field] = after
    source = keyed(data["sources"], "source_id")[descriptor["source_id"]]
    source.update(path=str(source_path), sha256=source_sha256)
    mapping.update(tables=copy.deepcopy(data["tables"]), sources=copy.deepcopy(data["sources"]))
    changed = [item for item in mapping["mappings"] if cell_key(item) == f"{table_id}|{row_id}|{field}"]
    require(changed, "no mapping references the updated cell")
    for item in changed:
        item.update(raw=raw, value=value, unit=unit)
    regenerate_geometry(mapping)
    with ExitStack() as stack:
        for directory in sorted({out_data.resolve().parent,out_mapping.resolve().parent}):
            stack.enter_context(output_guard(directory))
        previous = snapshot((out_data, out_mapping))
        try:
            atomic_json(out_data, data)
            atomic_json(out_mapping, mapping)
        except Exception:
            restore(previous)
            raise
    return {"status": "updated_from_hashed_source", "table_id": table_id, "row_id": row_id, "field": field,
            "before": before, "after": after, "source_path": str(source_path), "source_sha256": source_sha256,
            "affected_mapping_ids": [item["mapping_id"] for item in changed],
            "unchanged_cell_count": sum(len(r["cells"]) for t in data["tables"] for r in t["rows"]) - 1,
            "note": "Caller must have reread the actual cell and reviewed locators; this command does not infer scientific data."}


def source_cell_detail(mapping, item):
    table = keyed(mapping["tables"], "table_id")[item["table_id"]]
    column = keyed(table["columns"], "name")[item["field"]]
    row = keyed(table["rows"], "row_id")[item["row_id"]]
    return {"table_id": table["table_id"], "row_id": row["row_id"], "field": item["field"],
            "source_column": column["source_column"], "source_row": row["source_row"],
            "source_locators": item["source_locators"],
            **{key: item[key] for key in ("raw", "value", "unit")}}


def reverse_lookup(mapping, query_kind, query):
    all_items = keyed(mapping["mappings"], "mapping_id")
    require(len(all_items) == len(mapping["mappings"]), "duplicate mapping IDs")
    selections, rows = [], set()
    if query_kind == "mark":
        require(any(mark["mark_id"] == query for mark in mapping["marks"]), f"unknown mark {query}")
        selections = mapping.get("mark_to_cells", {}).get(query, [])
        require(selections and all(key in all_items for key in selections),
                f"mark {query} has no valid reverse index")
    elif query_kind in ("cell", "row"):
        parts = query.split("|")
        require(len(parts) == (3 if query_kind == "cell" else 2) and all(parts), "invalid cell/row key")
        rows.add(tuple(parts[:2]))
        if query_kind == "cell":
            selections = mapping.get("cell_to_marks", {}).get(query, [])
            require(selections and all(key in all_items for key in selections),
                    f"cell {query} has no plotted mapping")
        else:
            selections = sorted(item["mapping_id"] for item in all_items.values()
                                if (item["table_id"], item["row_id"]) == tuple(parts))
    else:
        raise ToolError(f"unsupported reverse query {query_kind}")
    links = []
    for iid in sorted(selections):
        item = all_items[iid]
        rows.add((item["table_id"], item["row_id"]))
        links.append({**{key: item[key] for key in ("mapping_id", "mark_id", "series_id", "channel", "scale_id")},
                      **source_cell_detail(mapping, item)})
    tables = keyed(mapping["tables"], "table_id")
    result_rows = []
    for tid, rid in sorted(rows):
        row = keyed(tables.get(tid, {}).get("rows", []), "row_id").get(rid)
        require(row is not None, f"unknown frozen row {tid}|{rid}")
        if any(link["table_id"] == tid and link["row_id"] == rid for link in links):
            result_rows.append({"table_id": tid, **{key: row[key] for key in ("row_id", "source_row", "cells")}})
    return {"schema_version": "1.1", "status": "pass", "query": {"kind": query_kind, "value": query},
            "case_id": mapping.get("case_id"), "tool_version": TOOL_VERSION,
            "sources": copy.deepcopy(mapping.get("sources", [])),
            "reverse_links": links, "frozen_rows": result_rows,
            "note": "Locators identify the original source cells; re-read the actual source and verify its SHA-256 before scientific use or revision."}


STYLE_DEFAULTS = {
    "schema_version": "1.0", "background": "#FFFFFF", "font_family": "Arial, Helvetica, DejaVu Sans, sans-serif",
    "font_size": 12, "axis_color": "#263238", "axis_stroke_width": 1.2, "grid": True,
    "grid_color": "#CFD8DC", "grid_stroke_width": 0.7, "tick_count": 5, "bar_width_fraction": 0.64,
    "bar_baseline": 0, "error_stroke_width": 1.2, "error_cap_width": 8, "point_radius": 5,
    "line_stroke_width": 1.8, "legend_visible": True, "title": None,
    "heatmap_low": "#F7FBFF", "heatmap_high": "#08306B",
}
INK = "#263238"
SERIES_COLOR = "#2166AC"
SYMBOLS = {"circle", "square", "triangle", "diamond"}
DASH = re.compile(r"[0-9]+(?:\.[0-9]+)?(?: [0-9]+(?:\.[0-9]+)?)*\Z")


def resolved_style(value):
    require(isinstance(value, dict), "style must be an object")
    style = {**STYLE_DEFAULTS, **value}
    positive = ("width", "height", "font_size", "axis_stroke_width", "grid_stroke_width",
                "error_stroke_width", "error_cap_width", "point_radius", "line_stroke_width")
    for name in positive:
        require(finite(style.get(name)) and style[name] > 0, f"positive style {name} required")
    require(style["width"] >= 200 and style["height"] >= 160, "style canvas must be at least 200×160")
    require(type(style["tick_count"]) is int and style["tick_count"] >= 2,
            "tick_count must be an integer of at least 2")
    fraction = style["bar_width_fraction"]
    require(finite(fraction) and 0 < fraction <= 1 and finite(style["bar_baseline"]),
            "invalid bar width fraction or baseline")
    for name in ("background", "axis_color", "grid_color", "heatmap_low", "heatmap_high"):
        require(isinstance(style[name], str) and COLOR_RE.fullmatch(style[name]), f"invalid color {name}")
    require(is_text(style["font_family"]) and type(style["grid"]) is bool and type(style["legend_visible"]) is bool,
            "invalid font, grid or legend settings")
    require(style["title"] is None or isinstance(style["title"], str), "title must be textual or null")
    return style


def series_style(series):
    visual = series.get("style", {})
    color = visual.get("color", SERIES_COLOR)
    symbol = visual.get("symbol", "circle")
    dash = visual.get("line_dash", "solid")
    subject = f"series {series['series_id']}"
    require(isinstance(color, str) and COLOR_RE.fullmatch(color), f"{subject} color must be six-digit hex")
    require(symbol in SYMBOLS, f"{subject} has unsupported symbol")
    require(isinstance(dash, str) and (dash == "solid" or
            (DASH.fullmatch(dash) and any(float(part) > 0 for part in dash.split()))),
            f"{subject} has invalid line_dash")
    return color, symbol, dash


def chart_axes(data, mapping):
    freeze_agreement(data, mapping)
    require(all(mapping.get(key) for key in ("series", "marks", "mappings")),
            "mapping requires series, marks, and mappings")
    tables = keyed(data["tables"], "table_id")
    require(len(tables) == len(data["tables"]), "duplicate table IDs")
    cells = {}
    for table_id, table in tables.items():
        require(valid_id(table_id), f"invalid table ID {table_id!r}")
        columns, rows = table.get("columns", []), table.get("rows", [])
        for records, key, label, convert in (
            (columns, "name", "column names", lambda value: value),
            (rows, "row_id", "row IDs", lambda value: value),
            (columns, "source_column", "source columns", lambda value: str(value).upper()),
            (rows, "source_row", "source rows", str),
        ):
            require(len({convert(item.get(key)) for item in records}) == len(records), f"duplicate {label} in {table_id}")
        for row in rows:
            for name, cell in row["cells"].items():
                cells[table_id, row["row_id"], name] = cell
    series = keyed(mapping["series"], "series_id")
    for records, key, label in ((mapping["series"], "series_id", "series"),
                                (mapping["mappings"], "mapping_id", "mapping"),
                                (mapping["marks"], "mark_id", "mark"),
                                (mapping["marks"], "svg_id", "mark SVG")):
        ids = [item.get(key) for item in records]
        require(all(map(valid_id, ids)) and len(set(ids)) == len(ids), f"{label} IDs must be valid and unique")
    for entry in series.values():
        series_style(entry)
    marks = keyed(mapping["marks"], "mark_id")
    require(all(mark.get("mark_type") in MARKS for mark in marks.values()), "unsupported mark type")
    scales = keyed(mapping["scales"], "scale_id")
    require(len(scales) == len(mapping["scales"]), "duplicate scale IDs")
    for scale_id, scale in scales.items():
        kind, domain = scale["type"], scale.get("domain")
        require(kind in NUMERIC | CATEGORIES, f"invalid scale type {kind}")
        require(pair(scale.get("range")), f"invalid range for {scale_id}")
        if kind in NUMERIC:
            require(pair(domain) and domain[0] != domain[1], f"invalid numeric domain for {scale_id}")
        else:
            require(domain and len(set(domain)) == len(domain), f"invalid categorical domain for {scale_id}")
    by_row = defaultdict(list)
    for item in mapping["mappings"]:
        by_row[item["series_id"], item["row_id"]].append(item)
    for item in mapping["mappings"]:
        key, channel = item["mapping_id"], item.get("channel")
        require(channel in CHANNELS, f"mapping {key} has invalid channel")
        cell = cells[item["table_id"], item["row_id"], item["field"]]
        require(cell.get("status") == "present", f"missing cell cannot be plotted: {key}")
        for name in ("raw", "value", "unit"):
            require(item.get(name) == cell.get(name), f"mapping {key} {name} differs from frozen cell")
        require(item["mark_id"] in marks and item["scale_id"] in scales, f"mapping {key} has unknown mark/scale")
        mark = marks[item["mark_id"]]
        require((mark["series_id"], mark["row_id"]) == (item["series_id"], item["row_id"]),
                f"mapping {key} mark/series/row references disagree")
        require(item["series_id"] in series, f"mapping {key} has unknown series")
        scale, value = scales[item["scale_id"]], item["value"]
        require(item["unit"] == scale["unit"], f"mapping/scale unit mismatch: {key}")
        tolerance = item.get("tolerance", 1e-6)
        require(finite(tolerance) and tolerance >= 0, f"mapping {key} tolerance must be finite and nonnegative")
        linked = by_row[item["series_id"], item["row_id"]]
        if channel.startswith("error"):
            center = next((row for row in linked if row["channel"] == "y"), None)
            require(center is not None and center["scale_id"] == item["scale_id"], f"error and y scales differ: {key}")
        representation = (series[item["series_id"]].get("error") or {}).get("representation")
        if scale["type"] in CATEGORIES:
            require(value in scale["domain"], f"category outside domain: {key}")
            continue
        if channel in {"x", "y"} or (channel in {"error_low","error_high"} and representation == "bounds"):
            target, expected = "expected_coordinate", geometry(scale, value)
            require(min(scale["domain"]) <= value <= max(scale["domain"]), f"value outside declared domain: {key}")
        elif channel.startswith("error"):
            target, expected = expected_amount(channel, scale, {"y": center, channel: item}, representation)
        else:
            continue
        stated = item.get(target)
        require(finite(stated) and abs(stated-expected) <= tolerance, f"{target} mismatch: {key}; expected {expected}")
    forward, backward = make_indexes(mapping["mappings"])
    require(mapping.get("cell_to_marks") == forward, "cell_to_marks is stale")
    require(mapping.get("mark_to_cells") == backward, "mark_to_cells is stale")
    for series_id, entry in series.items():
        require(entry.get("source_locators"), f"series {series_id} lacks source locators")
        for row in entry["row_ids"]:
            registered = Counter((item["channel"], item["field"]) for item in by_row[series_id, row])
            for channel, field in coverage_for(entry).items():
                require(registered[channel, field] == 1, f"{series_id} {row} requires one {channel} mapping")
    legends = mapping.get("legend_entries", [])
    require(len(legends) == len(series), "exactly one legend entry per series is required")
    for legend in legends:
        owner = series[legend["series_id"]]
        require(all(legend[key] == owner[key] for key in ("label","style")), f"legend mismatch for {owner['series_id']}")
    axes = [{item["scale_id"] for item in mapping["mappings"] if item["channel"] == direction}
            for direction in ("x", "y")]
    require(all(len(axis) == 1 for axis in axes),
            "builder supports one x and one y scale per chart; use separate panels for more")
    return scales[next(iter(axes[0]))], scales[next(iter(axes[1]))], scales


def number_text(value):
    return "0" if abs(value) < 5e-13 else format(value, ".12g")


def node(parent, name, attrs=None, content=None, **opt):
    options = {**(attrs or {}), **{k.replace("_", "-"): v for k, v in opt.items()}}
    options = {k: number_text(v) if finite(v) else str(v) for k, v in options.items() if v is not None}
    child = ET.Element(name, options) if parent is None else ET.SubElement(parent, name, options)
    child.text = content
    return child


def svg_text(parent, style, content, x, y, **attrs):
    options = {"id": attrs.pop("id", None), "x": x, "y": y,
               "text_anchor": attrs.pop("text_anchor", None), "transform": attrs.pop("transform", None),
               "font_family": style["font_family"], "font_size": attrs.pop("font_size", style["font_size"]),
               **attrs, "fill": attrs.get("fill", style["axis_color"])}
    return node(parent, "text", content=str(content), **options)


def segment(parent, x1, y1, x2, y2, stroke, width, **attrs):
    return node(parent, "line", id=attrs.pop("id", None),
                data_legend_role=attrs.pop("data_legend_role", None),
                x1=x1, y1=y1, x2=x2, y2=y2, stroke=stroke, stroke_width=width, **attrs)


def xy_path(corners):
    return " ".join(("M" if index == 0 else "L") + " " + number_text(x) + " " + number_text(y)
                    for index, (x, y) in enumerate(corners)) + " Z"


def symbol_node(parent, name, x, y, radius, fill, **attrs):
    prefix = {"id": attrs.pop("id", None), "data-legend-role": attrs.pop("data_legend_role", None)}
    attrs = {"fill": fill, "stroke": INK, "stroke_width": 0.7, **attrs}
    if name == "circle":
        return node(parent, "circle", prefix, cx=x, cy=y, r=radius, **attrs)
    if name == "square":
        return node(parent, "rect", prefix, x=x-radius, y=y-radius, width=2*radius, height=2*radius, **attrs)
    vertices = [(x, y-radius), (x+radius, y+radius), (x-radius, y+radius)]
    if name == "diamond":
        vertices = [(x, y-radius), (x+radius, y), (x, y+radius), (x-radius, y)]
    return node(parent, "path", prefix, d=xy_path(vertices), **attrs)


def component_color(value):
    return [int(value[start:start+2], 16) for start in (1, 3, 5)]


def heat_fill(style, value, scale):
    low, high = scale["domain"]
    fraction = max(0.0, min(1.0, (value - low) / (high - low)))
    a, b = (component_color(style[key]) for key in ("heatmap_low", "heatmap_high"))
    return "#" + "".join(f"{round(x+(y-x)*fraction):02X}" for x, y in zip(a, b))


def source_ids(mark, links):
    locators = [mark["source_locators"], *(item["source_locators"] for item in links)]
    return " ".join(sorted({entry["source_id"] for group in locators for entry in group}))


def draw_axes(root, xscale, yscale, style):
    axes = node(root, "g", id="layer-axes", data_layer="axes")
    xa, xb = xscale["range"]
    ya, yb = yscale["range"]
    axis, stroke = style["axis_color"], style["axis_stroke_width"]
    segment(axes, xa, ya, xb, ya, axis, stroke, id="axis-line-x")
    segment(axes, xa, ya, xa, yb, axis, stroke, id="axis-line-y")
    if style["grid"] and yscale["type"] in NUMERIC:
        for index in range(style["tick_count"]):
            position = ya + (index / (style["tick_count"] - 1)) * (yb - ya)
            segment(axes, xa, position, xb, position, style["grid_color"],
                    style["grid_stroke_width"], id=f"grid-y-{index}")
    labels = node(root, "g", id="layer-labels", data_layer="labels")
    for direction, scale in (("x", xscale), ("y", yscale)):
        horizontal = direction == "x"
        domain = scale["domain"]
        categorical = scale["type"] in CATEGORIES
        if categorical:
            values = domain
        else:
            start, end = domain
            logarithmic = scale["type"] == "log"
            low, high = (math.log10(start), math.log10(end)) if logarithmic else (start, end)
            values = [low + (i / (style["tick_count"] - 1)) * (high - low)
                      for i in range(style["tick_count"])]
            if logarithmic:
                values = [10 ** value for value in values]
        for index, value in enumerate(values):
            pos = geometry(scale, value)
            tick_id = f"tick-{scale['scale_id']}-{index}"
            if horizontal:
                tick_id = scale.get("tick_svg_ids", {}).get(value, tick_id)
            text = value if categorical else format(0.0 if abs(value) < 5e-13 else value, ".4g")
            if horizontal:
                segment(labels, pos, ya, pos, ya+5, axis, stroke)
                svg_text(labels, style, text, pos, ya+20, id=tick_id, text_anchor="middle")
            else:
                segment(labels, xa-5, pos, xa, pos, axis, stroke)
                svg_text(labels, style, text, xa-9, pos+4, id=tick_id, text_anchor="end")
    label_font = style["font_size"] + 1
    svg_text(labels, style, xscale["label"], (xa+xb)/2, style["height"]-16,
             id=xscale["label_svg_id"], font_size=label_font, font_weight="bold", text_anchor="middle")
    mid_y = (ya+yb)/2
    svg_text(labels, style, yscale["label"], 22, mid_y, id=yscale["label_svg_id"], font_size=label_font,
             font_weight="bold", text_anchor="middle", transform=f"rotate(-90 22 {number_text(mid_y)})")
    if style["title"]:
        svg_text(labels, style, style["title"], style["width"]/2, 24, id="chart-title",
                 text_anchor="middle", font_weight="bold", font_size=style["font_size"]+3)


def band_size(scale):
    return abs(scale["range"][1]-scale["range"][0]) / len(scale["domain"])


def active_series_count(mapping, xscale):
    return max(1, len({item["series_id"] for item in mapping["mappings"]
                       if item["channel"] == "x" and item["scale_id"] == xscale["scale_id"]}))


def bar_placement(x, xscale, series_index, series_count, style):
    width = ((band_size(xscale) if xscale["type"] in CATEGORIES else 20)
             * style["bar_width_fraction"] / series_count)
    return x + (series_index - (series_count-1)/2)*width, width


def bar_fill(series, index):
    return series_style(series)[0] if index == 0 else f"url(#hatch-{series['series_id']})"


def draw_interval(group, key, x, yscale, style, maps, error):
    kind = error["representation"]
    low, high = endpoints(maps, kind)
    require(min(yscale["domain"]) <= low <= high <= max(yscale["domain"]),
            f"error endpoint outside declared domain for {group.get('data-mark-id')}; revise the sourced scale explicitly")
    bottom, top = geometry(yscale, low), geometry(yscale, high)
    interval = node(group, "g", id=key+"-error", data_error_kind=error["kind"],
                    data_error_representation=kind, data_low_value=low, data_high_value=high)
    stroke = style["error_stroke_width"]
    cap = style["error_cap_width"]/2
    segment(interval, x, bottom, x, top, INK, stroke)
    for position in (bottom, top):
        segment(interval, x-cap, position, x+cap, position, INK, stroke)


def width_estimate(text, font_size):
    return font_size * sum(1.0 if ord(character) > 0x2E80 else 0.6 for character in text)


def draw_legend(root, mapping, chart_kinds, xscale, yscale, style):
    layer = node(root, "g", id="layer-legend", data_layer="legend")
    if not style["legend_visible"]:
        return
    left = min(xscale["range"])
    x, y = left, 48 if style["title"] else 18
    series_order = {item["series_id"]: (i, item) for i, item in enumerate(mapping["series"])}
    for entry in mapping["legend_entries"]:
        series_id = entry["series_id"]
        index, series = series_order[series_id]
        size = 30 + width_estimate(entry["label"], style["font_size"])
        if x + size > style["width"]-12:
            x, y = left, y+22
        require(y < min(yscale["range"])-8, "legend does not fit above the plot")
        eid = entry["svg_id"]
        group = node(layer, "g", id=eid, data_series_id=series_id, data_legend_id=entry["legend_id"])
        color, marker, dash = series_style(series)
        kinds = chart_kinds[series_id]
        if kinds == {"bar"}:
            node(group, "rect", id=eid+"-bar", data_legend_role="fill", x=x, y=y-11,
                 width=12, height=10, fill=bar_fill(series, index), stroke=INK, stroke_width=0.7)
        else:
            if kinds & {"line", "area"}:
                segment(group, x, y-4, x+12, y-4, color, style["line_stroke_width"], id=eid+"-line",
                        data_legend_role="line", fill="none",
                        stroke_dasharray=None if dash == "solid" else dash)
            symbol_node(group, marker, x+6, y-4, 4, color, id=eid+"-symbol", data_legend_role="symbol")
        svg_text(group, style, entry["label"], x+18, y)
        x += size


def svg_lines(element):
    """Serialize one editable object per line, with compact pattern definitions."""
    name = element.tag
    attributes = "".join(f" {key}={quoteattr(value)}" for key, value in element.attrib.items())
    opening = f"<{name}{attributes}"
    closing = f"</{name}>"
    if name == "pattern":
        yield opening + ">" + "".join(line for item in element for line in svg_lines(item)) + closing
    elif len(element) or name in {"svg", "g", "defs"}:
        yield opening + ">"
        for child in element:
            yield from svg_lines(child)
        yield closing
    elif element.text is not None:
        yield opening + ">" + escape(element.text) + closing
    else:
        yield opening + "/>"


def render_svg(data, mapping, input_style):
    style = resolved_style(input_style)
    xscale, yscale, scales = chart_axes(data, mapping)
    w, h = style["width"], style["height"]
    hashes = {"data_"+field+"_sha256": sha256_bytes(json_bytes(value)) for field, value in
              (("data", data), ("mapping", mapping), ("style", style))}
    root = node(None, "svg", xmlns=SVG_NS, width=w, height=h,
                viewBox=f"0 0 {number_text(w)} {number_text(h)}", data_schema_version="1.0",
                data_tool_version=TOOL_VERSION, data_case_id=str(data["case_id"]), **hashes)
    node(root, "title", content=str(data["case_id"])+" source-value chart")
    node(root, "desc", content="Editable chart generated only from frozen source cells and declared mappings.")
    patterns = node(root, "defs")
    ranked_series = {}
    hatches = ("M 0 6 L 6 0", "M 0 0 L 6 6", "M 0 3 L 6 3 M 3 0 L 3 6")
    for i, series in enumerate(mapping["series"]):
        sid = series["series_id"]
        ranked_series[sid] = (i, series)
        if i:
            pattern = node(patterns, "pattern", id=f"hatch-{sid}", width=6, height=6, patternUnits="userSpaceOnUse")
            node(pattern, "rect", width=6, height=6, fill=series_style(series)[0])
            node(pattern, "path", d=hatches[(i-1)%len(hatches)], stroke=INK, stroke_width=0.8, opacity=0.55)
    node(root, "rect", id="chart-background", x=0, y=0, width=w, height=h, fill=style["background"])
    draw_axes(root, xscale, yscale, style)
    layer = node(root, "g", id="layer-data", data_layer="data")
    links = group_links(mapping)
    marks_by_row = {(m["series_id"], m["row_id"]): m for m in mapping["marks"]}
    chart_kinds = defaultdict(set)
    bar_series = active_series_count(mapping, xscale)
    for sid, (index, series) in ranked_series.items():
        color, marker, dash = series_style(series)
        sequence = series["row_ids"]
        for row_index, row in enumerate(sequence):
            mark = marks_by_row[(sid, row)]
            maps = links[mark["mark_id"]]
            kind, key = mark["mark_type"], mark["svg_id"]
            chart_kinds[sid].add(kind)
            value = maps["y"]["value"]
            x = geometry(xscale, maps["x"]["value"])
            y = geometry(yscale, value)
            group = node(layer, "g", id=key, data_mark_id=mark["mark_id"],
                         data_mapping_ids=" ".join(mapping["mark_to_cells"][mark["mark_id"]]),
                         data_table_id=series["table_id"], data_row_id=row, data_series_id=sid,
                         data_source_ids=source_ids(mark, maps.values()), data_value=str(value),
                         data_raw=str(maps["y"]["raw"]), data_unit=maps["y"]["unit"])
            if kind == "bar":
                require(yscale["type"] == "linear" and min(yscale["domain"]) <= style["bar_baseline"] <= max(yscale["domain"]),
                        "bar baseline must lie within a linear y domain")
                x, bar_width = bar_placement(x, xscale, index, bar_series, style)
                base = geometry(yscale, style["bar_baseline"])
                node(group, "rect", id=key+"-bar", x=x-bar_width/2, y=min(base,y),
                     width=bar_width, height=abs(y-base), fill=bar_fill(series, index),
                     stroke=INK, stroke_width=0.7, data_scale_y=yscale["scale_id"])
            elif kind in {"point", "line", "area", "errorbar"}:
                symbol_node(group, marker, x, y, style["point_radius"], color, id=key+"-symbol", data_legend_role="mark-symbol")
                if kind in {"line", "area"} and row_index+1 < len(sequence):
                    target = marks_by_row[(sid, sequence[row_index+1])]
                    nxt = links[target["mark_id"]]
                    px, py = geometry(xscale, nxt["x"]["value"]), geometry(yscale, nxt["y"]["value"])
                    segment(group, x, y, px, py, color, style["line_stroke_width"], id=key+"-segment",
                            fill="none", stroke_dasharray=None if dash=="solid" else dash)
                    if kind == "area":
                        baseline = geometry(yscale, style["bar_baseline"])
                        node(group, "path", id=key+"-area", d=xy_path([(x, baseline),(x,y),(px,py),(px,baseline)]),
                             fill=color, fill_opacity=0.2, stroke="none")
            elif kind == "text":
                svg_text(group, style, maps["y"]["raw"], x, y, id=key+"-text", text_anchor="middle", fill=color)
            elif kind == "heatmap_cell":
                require(xscale["type"] in CATEGORIES and yscale["type"] in CATEGORIES, "heatmap axes must be categorical")
                color_map = maps["color"]
                cs = scales[color_map["scale_id"]]
                dx, dy = band_size(xscale), band_size(yscale)
                node(group, "rect", id=key+"-cell", x=x-dx/2, y=y-dy/2, width=dx, height=dy,
                     fill=heat_fill(style, color_map["value"], cs), stroke=INK, stroke_width=0.5,
                     data_color_value=color_map["value"])
            if series.get("error"):
                draw_interval(group, key, x, yscale, style, maps, series["error"])
    draw_legend(root, mapping, chart_kinds, xscale, yscale, style)
    return ("\n".join(svg_lines(root)) + "\n").encode("utf-8")


def parse_svg(content):
    require(not re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", content, re.I), "SVG DTD/entity declarations are unsupported")
    root = ET.fromstring(content)
    require(local_name(root.tag) == "svg", "expected an SVG root")
    ids, duplicates = svg_index(root, keep_first=False)
    return root, ids, set(duplicates)


def svg_index(root, *, keep_first):
    ids, duplicates = {}, []
    for element in root.iter():
        uid = element.get("id")
        if not uid:
            continue
        if uid in ids:
            duplicates.append(uid)
            if keep_first:
                continue
        ids[uid] = element
    return ids, duplicates


def attribute_numbers(element, *keys):
    require(element is not None, "expected SVG primitive is missing")
    return tuple(strict_real(element.attrib[key]) for key in keys)


def svg_number(element, name, default=0.0):
    try:
        value = float(element.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) else default


def symbol_center(element):
    tag = local_name(element.tag)
    if tag == "circle":
        return svg_number(element, "cx"), svg_number(element, "cy")
    if tag == "rect":
        x, y, width, height = (svg_number(element, name) for name in ("x", "y", "width", "height"))
        return x + width / 2, y + height / 2
    if tag == "text":
        return svg_number(element, "x"), svg_number(element, "y")
    if tag == "path":
        token = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
        values = [float(value) for value in re.findall(token, element.get("d", ""))]
        require(len(values) >= 6 and len(values) % 2 == 0,
                f"cannot recover path center from {element.get('id')}")
        xs, ys = values[::2], values[1::2]
        return (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    raise ToolError(f"cannot recover coordinates from SVG element {tag}")


def mark_attributes(mark, links):
    y = links["y"]
    return {"data-mark-id": mark["mark_id"],
            "data-mapping-ids": " ".join(sorted(m["mapping_id"] for m in links.values())),
            "data-table-id": y["table_id"], "data-row-id": mark["row_id"],
            "data-series-id": mark["series_id"], "data-source-ids": source_ids(mark, links.values()),
            "data-value": str(y["value"]), "data-raw": str(y["raw"]), "data-unit": y["unit"]}


def exact_text(element):
    return "".join(element.itertext()).strip() if element is not None else None


def link_diagnostics(root, ids, mapping, *, allow_images=False):
    errors = []
    for uid in LAYERS:
        if uid not in ids or local_name(ids[uid].tag) != "g":
            errors.append(("layer", f"missing named group {uid}"))
    for element in root.iter():
        tag = local_name(element.tag)
        if tag in {"script", "foreignObject"} or any(local_name(a).lower().startswith("on") for a in element.attrib):
            errors.append(("nonportable_svg", f"unsupported active SVG element {tag}"))
        if tag == "image" and not allow_images:
            errors.append(("noneditable", "a new chart may not use embedded raster image elements"))
        for attr, val in element.attrib.items():
            if local_name(attr) == "href":
                if val and not val.startswith(("#", "data:")):
                    errors.append(("external_href", "source must not contain external SVG references"))
            if re.search(r"url\s*\(\s*['\"]?(?!#)[^#\s'\"]", val):
                errors.append(("external_href", "source must not contain external style resources"))
    if not any(local_name(item.tag) == "text" and exact_text(item) for item in root.iter()):
        errors.append(("editable_text", "no editable visible text was found"))
    links = group_links(mapping)
    for m in mapping["marks"]:
        group = ids.get(m["svg_id"])
        if group is None or local_name(group.tag) != "g":
            errors.append(("missing_mark", f"missing group {m['svg_id']}"))
            continue
        expected = mark_attributes(m, links[m["mark_id"]])
        uid, mid = m["svg_id"], m["mark_id"]
        actual_mappings = set(filter(None, re.split(r"[\s,]+", group.get("data-mapping-ids", ""))))
        if actual_mappings != set(expected["data-mapping-ids"].split()):
            errors.append(("mark_metadata", f"{uid}: data-mapping-ids does not exactly match mapping records"))
        for name in ("data-table-id", "data-row-id", "data-series-id"):
            if group.get(name) != expected[name]:
                errors.append(("mark_metadata", f"{uid}: {name} must be {expected[name]!r}"))
        actual_sources = set(filter(None, re.split(r"[\s,]+", group.get("data-source-ids", ""))))
        if actual_sources != set(expected["data-source-ids"].split()):
            errors.append(("mark_metadata", f"{uid}: data-source-ids must exactly match the mapping sources"))
        for name in ("data-value", "data-raw", "data-unit"):
            if group.get(name) != expected[name]:
                errors.append(("mark_metadata", f"{uid}: {name} must exactly preserve the mapped y cell {expected[name]!r}"))
    for scale in mapping["scales"]:
        labels = {scale["label_svg_id"]: scale["label"]}
        if scale["type"] == "band":
            labels.update({tag: value for value, tag in scale["tick_svg_ids"].items()})
        for uid, value in labels.items():
            target = ids.get(uid)
            if target is None or local_name(target.tag) != "text" or exact_text(target) != value:
                errors.append(("axis_label" if uid == scale["label_svg_id"] else "category_tick",
                               f"{uid}: visible scale label does not equal source text {value!r}"))
    for entry in mapping["legend_entries"]:
        group = ids.get(entry["svg_id"])
        if group is None or group.get("data-series-id") != entry["series_id"] or exact_text(group) != entry["label"]:
            errors.append(("legend_mapping", f"{entry['legend_id']}: legend text or series ID differs"))
    return errors


def position_tolerance(link, position):
    return link.get("tolerance", 1e-6) + 6e-12 * max(1, abs(position)) + 1e-12


def interval_primitives(group):
    lines = [tuple(svg_number(line, name) for name in ("x1", "y1", "x2", "y2")) for line in group
             if local_name(line.tag) == "line"]
    stems = [(x, y, y2) for x, y, x2, y2 in lines if abs(x - x2) <= 1e-9]
    caps = [(x + x2) / 2 for x, y, x2, y2 in lines if abs(x - x2) > 1e-9 and abs(y - y2) <= 1e-9]
    require(len(stems) == 1 and len(caps) == 2, "one stem and two caps are required")
    return stems[0], caps


def recover_svg(data, mapping, input_style, svg_bytes):
    xscale, yscale, scale_index = chart_axes(data, mapping)
    require(isinstance(input_style.get("background"), str) and COLOR_RE.fullmatch(input_style["background"]),
            "style background must be six-digit hex")
    style = resolved_style(input_style)
    root, _, _ = parse_svg(svg_bytes)
    ids, duplicates = svg_index(root, keep_first=True)
    issues = [{"severity": "error", "code": "duplicate_id", "message": f"duplicate SVG ID {uid}"}
              for uid in duplicates]
    values, mark_reports = [], []
    by_mark = group_links(mapping)
    series_order = {entry["series_id"]: (i, entry) for i, entry in enumerate(mapping["series"])}
    bar_series = active_series_count(mapping, xscale)
    series_kinds = defaultdict(set)
    for mark in mapping["marks"]:
        series_kinds[mark["series_id"]].add(mark["mark_type"])

    def linked_value(item, observed, passed, **geometry_fields):
        return {"mapping_id": item["mapping_id"], "mark_id": item["mark_id"], "channel": item["channel"],
                "source_value": item["value"], "recovered_value": observed,
                "source_cell": source_cell_detail(mapping, item), "scale_id": item["scale_id"],
                "status": "pass" if passed else "fail", **geometry_fields}

    def issue(code, message, mark_id=None, link=None):
        entry = {"code": code, "message": message, "severity": "error"}
        if mark_id:
            entry["mark_id"] = mark_id
        if link:
            entry["mapping_id"] = link["mapping_id"]
        issues.append(entry)

    for mark in mapping["marks"]:
        mid, uid, kind = mark["mark_id"], mark["svg_id"], mark["mark_type"]
        index, series = series_order[mark["series_id"]]
        color, _, dash = series_style(series)
        links = by_mark[mid]
        group = ids.get(uid)
        if group is None:
            issue("missing_mark", f"missing mark group {uid}", mid)
            mark_reports.append({"mark_id": mid, "svg_id": uid, "mapping_ids": [], "status": "fail"})
            continue
        for name, expected in mark_attributes(mark, links).items():
            if group.get(name) != expected:
                issue("mark_metadata", f"{uid} {name}={group.get(name)!r}, expected {expected!r}", mid)
        report = {"mark_id": mid, "svg_id": uid,
                  "mapping_ids": sorted(entry["mapping_id"] for entry in links.values()), "status": "pass"}
        mark_reports.append(report)
        suffix, primitive_name = {
            "bar": ("-bar", "bar primitive"),
            "text": ("-text", "text primitive"),
            "heatmap_cell": ("-cell", "heatmap primitive"),
        }.get(kind, ("-symbol", "independently recoverable symbol"))
        if uid + suffix not in ids:
            issue("missing_primitive", f"missing {primitive_name} for {mid}", mid)
            report["status"] = "fail"
            continue
        expected_x, expected_y = geometry(xscale, links["x"]["value"]), geometry(yscale, links["y"]["value"])
        element = ids[uid + suffix]
        if kind == "bar":
            x, y, width, height = (svg_number(element, name) for name in ("x", "y", "width", "height"))
            expected_x, _ = bar_placement(expected_x, xscale, index, bar_series, style)
            base = geometry(yscale, style["bar_baseline"])
            expected_height, expected_top = abs(expected_y-base), min(expected_y,base)
            ylink = links["y"]
            if (height < 0 or abs(height-expected_height) > position_tolerance(ylink, expected_height)
                    or abs(y-expected_top) > position_tolerance(ylink, expected_top)):
                issue("coordinate_recovery", f"{mid} bar baseline/height differs from the mapped value", mid, ylink)
            drawn_x, drawn_y = x + width/2, y if expected_y <= base else y + height
            if abs(height) <= position_tolerance(ylink, base):
                drawn_y = base
            if element.get("data-scale-y") != yscale["scale_id"]:
                issue("bar_scale", f"{uid}-bar has wrong data-scale-y", mid, ylink)
        else:
            drawn_x, drawn_y = symbol_center(element)
            if kind == "text" and "".join(element.itertext()) != str(links["y"]["raw"]):
                issue("text_value", f"{uid}-text does not preserve the raw source value", mid, links["y"])
        for key, scale, drawn, expected in (("x",xscale,drawn_x,expected_x),("y",yscale,drawn_y,expected_y)):
            item = links[key]
            tolerance = position_tolerance(item, expected)
            matched = abs(drawn-expected) <= tolerance
            if not matched:
                issue("coordinate_recovery",
                      f"{item['mapping_id']} recovered coordinate {drawn!r}, expected {expected!r} ± {tolerance:.3g}",
                      mid, item)
            result = from_geometry(scale, drawn) if scale["type"] in NUMERIC else item["value"]
            values.append(linked_value(item, result, matched,
                                       expected_coordinate=expected, recovered_coordinate=drawn, tolerance=tolerance))
        if kind == "bar" and element.get("fill") != bar_fill(series, index):
            issue("series_fill", f"{mid} fill differs from series/legend mapping", mid)
        if kind in {"point", "line", "area", "errorbar"} and element.get("fill") != color:
            issue("series_color", f"{mid} symbol color differs from series/legend mapping", mid)
        line = ids.get(uid + "-segment")
        if kind in {"line", "area"} and line is not None and (
                line.get("stroke") != color or line.get("stroke-dasharray", "solid") != dash):
            issue("line_style", f"{mid} segment color/dash differs from series mapping", mid)
        if kind == "heatmap_cell":
            item = links["color"]
            fill = heat_fill(style, item["value"], scale_index[item["scale_id"]])
            if element.get("fill") != fill:
                issue("color_scale", f"{mid} heatmap fill differs from its color mapping", mid, item)
            observed = svg_number(element, "data-color-value", float("nan"))
            tolerance = item.get("tolerance", 1e-6)
            matched = finite(observed) and abs(observed-item["value"]) <= tolerance
            values.append(linked_value(item, observed, matched, tolerance=tolerance))
            if not matched:
                issue("color_recovery", f"{item['mapping_id']} color value cannot be recovered", mid, item)
        if series.get("error"):
            err = series["error"]
            representation = err["representation"]
            channels = ("error",) if representation=="symmetric" else ("error_low","error_high")
            if uid+"-error" not in ids:
                issue("missing_error", f"missing error group for {mid}", mid)
                report["status"] = "fail"
                continue
            low, high = endpoints(links, representation)
            low_px, high_px = geometry(yscale,low), geometry(yscale,high)
            group = ids[uid+"-error"]
            if group.get("data-error-kind") != err["kind"] or group.get("data-error-representation") != representation:
                issue("error_semantics", f"{mid} error kind/representation differs from source declaration", mid)
            if group.get("data-low-value") != number_text(low) or group.get("data-high-value") != number_text(high):
                issue("error_metadata", f"{mid} serialized error endpoints differ", mid)
            try:
                (stem_x, start, end), caps = interval_primitives(group)
            except (ValueError, KeyError, TypeError):
                issue("error_geometry", f"{mid} requires one vertical error line and two caps", mid)
                report["status"] = "fail"
                continue
            y_link = links["y"]
            if any(abs(x-expected_x) > position_tolerance(y_link, expected_x) for x in (stem_x, *caps)):
                issue("error_alignment", f"{mid} error stem/caps are not aligned with the mark", mid)
            observed = sorted((start, end))
            comparisons = tuple(zip(observed, sorted((low_px, high_px))))
            for actual, expected in comparisons:
                if abs(actual-expected) > position_tolerance(y_link, expected):
                    issue("error_endpoint", f"{mid} error endpoint {actual!r}, expected {expected!r}", mid)
            lo, hi = (from_geometry(yscale, min(observed, key=lambda pos: abs(pos - expected)))
                      for expected in (low_px, high_px))
            center_y = from_geometry(yscale, drawn_y)
            if representation == "bounds":
                recovered = {"error_low": lo, "error_high": hi}
            elif representation == "magnitudes":
                recovered = {"error_low": center_y-lo, "error_high": hi-center_y}
            else:
                recovered = {"error": ((center_y-lo)+(hi-center_y))/2}
            for name in channels:
                item = links[name]
                expected = item["expected_length"] if name == "error" else (high_px if name == "error_high" else low_px)
                okay = finite(recovered[name]) and all(
                    abs(actual-pos) <= position_tolerance(item, pos) for actual,pos in comparisons)
                values.append(linked_value(item, recovered[name], okay,
                                           expected_length=item.get("expected_length"),
                                           tolerance=position_tolerance(item, expected)))
    for entry in mapping["legend_entries"]:
        sid, uid = entry["series_id"], entry["svg_id"]
        if uid not in ids:
            issue("missing_legend", f"missing legend {entry['legend_id']}")
            continue
        index, series = series_order[sid]
        color, _, dash = series_style(series)
        bars = series_kinds[sid] == {"bar"}
        swatch = ids.get(uid + ("-bar" if bars else "-symbol"))
        fill = bar_fill(series, index) if bars else color
        if swatch is None or swatch.get("fill") != fill:
            label = "fill" if bars else "color"
            issue("legend_" + label, f"legend {label} mismatch for {sid}")
        if series_kinds[sid] & {"line", "area"}:
            line = ids.get(uid + "-line")
            if line is None or line.get("stroke") != color or line.get("stroke-dasharray", "solid") != dash:
                issue("legend_line_style", f"legend line color/dash mismatch for {sid}")
    problem_marks = {issue.get("mark_id") for issue in issues}
    problem_marks.update(item["mark_id"] for item in values if item["status"] == "fail")
    for report in mark_reports:
        if report["mark_id"] in problem_marks:
            report["status"] = "fail"
    expected = sum(finite(item["value"]) for item in mapping["mappings"])
    recovered_count = sum(item["status"]=="pass" and finite(item["source_value"]) for item in values)
    return {"schema_version":"1.1","tool_version":TOOL_VERSION,
            "status":"pass" if not issues and expected==recovered_count else "fail",
            "svg_sha256":sha256_bytes(svg_bytes),"expected_numeric_values":expected,
            "recovered_numeric_values":recovered_count,"marks":mark_reports,"values":values,"issues":issues,
            "limits":"Recovery verifies serialized vector geometry and source links; it does not establish scientific truth, font fidelity, or rendered-pixel fidelity."}


def tree_signature(element):
    return (element.tag, tuple(sorted(element.attrib.items())), (element.text or "").strip(),
            (element.tail or "").strip(), tuple(map(tree_signature, element)))


def numeric_signature(group):
    geometry_fields = {"x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r",
                       "width", "height", "d", "points", "transform"}
    return [(node.get("id"), node.tag,
             tuple(sorted((key, val) for key, val in node.attrib.items()
                          if key in geometry_fields or key.startswith("data-"))),
             (node.text or "") if local_name(node.tag) == "text" else "") for node in group.iter()]


def flat_cells(mapping):
    return {f"{t['table_id']}|{row['row_id']}|{field}":cell for t in mapping["tables"]
            for row in t["rows"] for field,cell in row["cells"].items()}


def differences(before,after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key)!=after.get(key))


def check_revision(before_mapping, after_mapping, before_svg_bytes, after_svg_bytes,
                   allowed_cells=(),allowed_elements=()):
    allowed_cells, allowed_elements = set(allowed_cells), set(allowed_elements)
    cb, ca = flat_cells(before_mapping), flat_cells(after_mapping)
    cells = differences(cb,ca)
    issues = [f"unapproved source-cell change: {name}" for name in cells if name not in allowed_cells]
    before_items,after_items = [keyed(mapping["mappings"],"mapping_id") for mapping in (before_mapping,after_mapping)]
    if len(before_items)!=len(before_mapping["mappings"]) or len(after_items)!=len(after_mapping["mappings"]):
        issues.append("duplicate mapping IDs in revision input")
    affected = {item["mark_id"] for index in (before_items,after_items) for item in index.values()
                if cell_key(item) in allowed_cells}
    changes = differences(before_items,after_items)
    for key in changes:
        first,last = before_items.get(key),after_items.get(key)
        link = last if last is not None else first
        if cell_key(link) in allowed_cells:
            continue
        if link["mark_id"] not in affected:
            issues.append(f"mapping changed without an allowed affected mark: {key}")
            continue
        geom = {"expected_coordinate","expected_length"}
        if {k:v for k,v in (first or {}).items() if k not in geom}!={k:v for k,v in (last or {}).items() if k not in geom}:
            issues.append(f"unapproved mapping content change on affected mark: {key}")
    _, before_ids, bdup = parse_svg(before_svg_bytes)
    _, after_ids, adup = parse_svg(after_svg_bytes)
    if bdup or adup:
        issues.append("duplicate SVG IDs in revision input")
    bm,am = [keyed(mapping["marks"],"mark_id") for mapping in (before_mapping,after_mapping)]
    own_ids = {entry["svg_id"] for mark in affected if (entry:=am.get(mark) or bm.get(mark)) is not None}
    allowed = own_ids | allowed_elements
    if affected:
        allowed.add("layer-data")
    changed_elements = differences({uid:tree_signature(el) for uid,el in before_ids.items()},
                                   {uid:tree_signature(el) for uid,el in after_ids.items()})
    for uid in changed_elements:
        if uid not in allowed and not any(uid.startswith(parent+"-") for parent in own_ids):
            issues.append(f"unapproved SVG element change: {uid}")
    if "layer-data" in changed_elements and not affected and "layer-data" not in allowed_elements:
        issues.append("layer-data changed without an allowed numeric edit")
    unrelated = sorted((bm.keys() & am.keys())-affected)
    checked = 0
    for mid in unrelated:
        a, b = before_ids.get(bm[mid]["svg_id"]), after_ids.get(am[mid]["svg_id"])
        if a is None or b is None:
            issues.append(f"unrelated mark is missing after revision: {mid}")
            continue
        checked += 1
        if numeric_signature(a) != numeric_signature(b):
            issues.append(f"unrelated numeric geometry/data changed for {mid}; presentation permission does not authorize numeric edits")
        for name in ("data-value", "data-raw", "data-unit", "data-mapping-ids"):
            if a.get(name) != b.get(name):
                issues.append(f"unrelated numeric metadata changed for {mid}: {name}")
    return {"schema_version":"1.1","tool_version":TOOL_VERSION,"status":"fail" if issues else "pass",
            "allowed_cells":sorted(allowed_cells),"changed_cells":cells,"changed_mapping_ids":changes,
            "affected_mark_ids":sorted(affected),"changed_svg_ids":changed_elements,
            "unchanged_numeric_marks_checked":checked,"before_svg_sha256":sha256_bytes(before_svg_bytes),
            "after_svg_sha256":sha256_bytes(after_svg_bytes),"issues":issues,
            "note":"This is a localization invariant, not approval of the scientific or visual change. Validate the revised mapping and exports separately."}


def lightness(hex_color):
    values = [code/255 for code in component_color(hex_color)]
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in values]
    return sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))


def contrast(a,b):
    low,high=sorted((lightness(a),lightness(b)))
    return (high+.05)/(low+.05)


def text_bounds(element):
    x, y = (svg_number(element, key) for key in ("x", "y"))
    size = max(0.1, svg_number(element, "font-size", 12))
    text = "".join(element.itertext())
    width = sum(size * (1 if ord(char) > 0x2E80 else .34 if char.isspace() else .60) for char in text)
    rotation = re.fullmatch(r"rotate\(-90\s+([-\d.]+)\s+([-\d.]+)\)", element.get("transform", ""))
    if rotation:
        cx, cy = map(float, rotation.groups())
        return cx-size, cy-width/2, cx+size*.25, cy+width/2
    start = x - {"middle": width/2, "end": width}.get(element.get("text-anchor"), 0)
    return start, y-size, start+width, y+size*.25


def overlap_area(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))


def design_audit(data,mapping,style,svg_bytes,final_scale=1.0,min_font=7.0,min_stroke=.5,strict=False):
    require(finite(final_scale) and final_scale > 0, "final_scale must be positive")
    reference = render_svg(data,mapping,style)
    style=resolved_style(style)
    try:
        root, ids, _ = parse_svg(svg_bytes)
    except ET.ParseError as exc:
        raise ToolError(f"SVG is not XML: {exc}") from exc
    issues=[]

    def issue(code, message, severity="error"):
        issues.append({"severity":severity,"code":code,"message":message})

    texts=[]
    seen_ids = set()
    for element in root.iter():
        uid = element.get("id")
        if uid in seen_ids:
            issue("duplicate_id", f"duplicate SVG ID {uid}")
        if uid:
            seen_ids.add(uid)
        stroke=element.get("stroke")
        if stroke and stroke!="none":
            if svg_number(element, "stroke-width", 1)*final_scale < min_stroke:
                issue("minimum_stroke", f"stroke below final-size minimum on {uid or element.tag}")
            if COLOR_RE.fullmatch(stroke) and not (uid or "").startswith("grid-") and contrast(stroke,style["background"])<3:
                issue("stroke_contrast", f"low-contrast stroke {stroke}; verify non-color cues", "warning")
    for element in root.iter():
        if local_name(element.tag)=="text" and exact_text(element):
            label = "".join(element.itertext())
            size = svg_number(element, "font-size", 12)
            if size*final_scale<min_font:
                issue("minimum_font",f"text {label!r} is below final-size minimum")
            box=text_bounds(element)
            texts.append((label,box))
            if box[0]<-.5 or box[1]<-.5 or box[2]>style["width"]+.5 or box[3]>style["height"]+.5:
                issue("text_overflow",f"text overflows canvas: {label!r}")
            color=element.get("fill","#000000")
            if COLOR_RE.fullmatch(color) and contrast(color,style["background"])<4.5:
                issue("text_contrast",f"text contrast below 4.5:1: {label!r}")
    for i,(label,a) in enumerate(texts):
        for other,b in texts[i+1:]:
            if overlap_area(a,b)>1:
                issue("text_collision",f"labels collide: {label!r} / {other!r}")
    links = group_links(mapping)
    for mark in mapping["marks"]:
        group = ids.get(mark["svg_id"])
        if group is None:
            issue("missing_mark", f"missing mark group {mark['svg_id']}")
            continue
        expected = {item["mapping_id"] for item in links[mark["mark_id"]].values()}
        if set(group.get("data-mapping-ids", "").split()) != expected:
            issue("mapping_links", f"mark {mark['mark_id']} mapping IDs differ")
    for scale in mapping["scales"]:
        if exact_text(ids.get(scale["label_svg_id"])) != scale["label"]:
            issue("axis_label", f"axis/unit label mismatch for {scale['scale_id']}")
        if scale["type"] == "band":
            for category, tick_id in scale["tick_svg_ids"].items():
                if exact_text(ids.get(tick_id)) != category:
                    issue("category_tick", f"category mismatch {category!r}")
    for legend in mapping["legend_entries"]:
        entry = ids.get(legend["svg_id"])
        if exact_text(entry) != legend["label"] or entry.get("data-series-id") != legend["series_id"]:
            issue("legend_mapping", f"legend mapping mismatch for {legend['legend_id']}")
    identical = reference == svg_bytes
    if not identical:
        issue("deterministic_rerender","SVG differs from a fresh render of frozen inputs")
    try:
        recovery = recover_svg(data,mapping,style,svg_bytes)
        for item in recovery["issues"]:
            issue("recovery_"+item["code"],item["message"])
        expected, recovered = recovery["expected_numeric_values"], recovery["recovered_numeric_values"]
        recovery_status = recovery["status"]
        if expected != recovered:
            issue("recovery_incomplete", f"recovered {recovered} of {expected} numeric mappings")
    except (ValueError, KeyError, StopIteration) as exc:
        recovery_status, expected, recovered = "fail", None, 0
        issue("recovery_failure", f"numeric mark recovery could not complete: {exc}")
    counts=Counter(item["severity"] for item in issues)
    return {"schema_version":"1.1","tool_version":TOOL_VERSION,
            "status":"fail" if counts["error"] or (strict and issues) else "pass_with_warnings" if issues else "pass",
            "issue_counts":{"error":counts["error"],"warning":counts["warning"]},"issues":issues,
            "final_scale":final_scale,"min_font_size":min_font,"min_stroke":min_stroke,
            "deterministic_rerender":identical,"svg_sha256":sha256_bytes(svg_bytes),
            "numeric_mark_recovery":{"status":recovery_status,"expected":expected,"recovered":recovered},
            "limits":"Text bounds are conservative estimates; actual renderer font substitution, exports, scientific correctness, and statistical validity still require inspection."}


def png_audit(path, expected_width=None, expected_height=None, *, verify_pixels=True):
    source = Path(path).read_bytes()
    require(source[:8]==b"\x89PNG\r\n\x1a\n","PNG signature is invalid")
    pos, chunks, end = 8, [], False
    size = None
    dpi = None
    while pos<len(source):
        require(len(source)-pos>=12,"truncated PNG chunk")
        length, kind = struct.unpack_from(">I4s",source,pos)
        boundary=pos+8+length
        require(boundary+4<=len(source),"truncated PNG payload")
        payload=source[pos+8:boundary]
        require(zlib.crc32(source[pos+4:boundary]) & 0xffffffff == struct.unpack_from(">I",source,boundary)[0],
                f"PNG CRC mismatch in {kind!r}")
        if pos==8:
            require(kind==b"IHDR" and length==13,"PNG IHDR is missing")
            w,h,depth,color,compression,filtering,interlace=struct.unpack(">IIBBBBB",payload)
            require(w > 0 and h > 0, "PNG dimensions must be positive")
            if verify_pixels:
                require(depth==8 and color in (2,6) and compression==filtering==interlace==0,
                        "PNG must use non-interlaced 8-bit RGB or RGBA")
            size=(w,h)
        elif kind==b"IHDR":
            raise ToolError("duplicate PNG header")
        if kind==b"IDAT":
            chunks.append(payload)
        elif kind==b"pHYs":
            require(length == 9, "invalid PNG pHYs")
            x,y,unit=struct.unpack(">IIB",payload)
            if x and y and unit==1:
                dpi=[x*.0254,y*.0254]
        elif kind==b"IEND":
            require(length==0 and (not verify_pixels or boundary+4==len(source)),
                    "invalid PNG IEND or trailing bytes")
            end=True
            break
        pos=boundary+4
    require(end and size and chunks,"PNG has no data or terminator")
    w,h=size
    if not verify_pixels:
        return {"width": w, "height": h, "dpi": dpi}
    stride=1+w*(3 if color==2 else 4)
    require(stride*h<=512*1024*1024,"PNG raster exceeds verification memory limit")
    decompressor=zlib.decompressobj()
    rows=decompressor.decompress(b"".join(chunks),stride*h+1)
    require(decompressor.eof and not decompressor.unused_data and len(rows)==stride*h and
            all(byte<5 for byte in rows[::stride]),"invalid PNG pixel scanlines")
    if expected_width is not None:
        require(size==(expected_width, expected_height),
                f"PNG dimensions {size} differ from {(expected_width,expected_height)}")
    return {"width":w,"height":h,"bit_depth":depth,"color_type":"RGB" if color==2 else "RGBA",
            "crc_zlib":"pass"}


PDF_NUM=rb"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


def pdf_audit(path, *, verify_xref=True):
    content=Path(path).read_bytes()
    hdr=re.match(rb"%PDF-(\d\.\d)",content)
    tail=re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$",content)
    if verify_xref:
        require(hdr is not None and tail is not None,"PDF header, startxref or EOF missing")
        offset=int(tail[1])
        require(0<=offset<len(content) and re.match(rb"(?:xref|\d+\s+\d+\s+obj\b)",content[offset:]),
                "invalid PDF xref reference")
    else:
        require(len(content) >= 100 and content.startswith(b"%PDF-"), "PDF header missing or file is too small")
        require(b"%%EOF" in content[-2048:], "PDF EOF marker is missing near end of file")
        require(b"/Root" in content or b"/Pages" in content, "PDF has no visible Root/Pages objects")
    raw_boxes=list(re.finditer(rb"/MediaBox\s*\[\s*("+rb")\s+(".join([PDF_NUM]*4)+rb")\s*\]",content))
    box=None
    if raw_boxes:
        x,y,right,top=map(float,raw_boxes[-1].groups())
        require(all(map(finite,(x,y,right,top))) and right>x and top>y,"invalid PDF MediaBox")
        box={"x0":x,"y0":y,"width_pt":right-x,"height_pt":top-y}
    if not verify_xref:
        return {"media_box": box}
    return {"header":"PDF-"+hdr[1].decode(),"xref_eof":"pass","media_box":box,
            "page_dimensions":"points" if box else "unknown; inspect rendered PDF",
            "font_embedding":"unknown; inspect renderer output"}


def numeric_canvas(root):
    try:
        return tuple(round(strict_real(root.attrib[key])) for key in ("width","height"))
    except (ValueError,KeyError):
        return None


def view_dimensions(root):
    values=list(map(strict_real,re.split(r"[\s,]+",root.get("viewBox","").strip())))
    require(len(values)==4 and min(values[2:])>0,"viewBox must have four finite entries and positive extent")
    return values[2],values[3]


def program_version(executable):
    try:
        output=subprocess.run([executable,"--version"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              text=True,check=False,timeout=20)
        first=output.stdout.strip().splitlines()
        return first[0] if first else "version unavailable"
    except (OSError,subprocess.SubprocessError):
        return "version unavailable"


RENDERERS=("cairosvg","vl-convert","rsvg-convert","inkscape")


def discover_renderer(requested="auto"):
    attempted=[]
    for name in RENDERERS if requested=="auto" else (requested,):
        if name == "cairosvg":
            try:
                module=importlib.import_module(name)
                version=getattr(module,"__version__","unknown")
                return {"name":name,"module":module,"version":version}
            except (ImportError,OSError) as exc:
                attempted.append(f"{name}: {exc}")
        else:
            program=shutil.which(name)
            if program:
                return {"name":name,"executable":program,"version":program_version(program)}
            attempted.append(f"{name}: executable not found")
    return {"name":None,"attempted":attempted}


def run_renderer(backend,svg_path,png_path=None,pdf_path=None):
    engine=backend["name"]
    commands=[]
    if engine=="cairosvg":
        module=backend["module"]
        root,_,_=parse_svg(Path(svg_path).read_bytes())
        width, height = (round(float(root.get(axis))) for axis in ("width", "height"))
        if png_path:
            module.svg2png(url=str(svg_path),write_to=str(png_path),output_width=width,output_height=height)
            commands.append(f"cairosvg.svg2png(url=SVG, output_width={width}, output_height={height})")
        if pdf_path:
            module.svg2pdf(url=str(svg_path),write_to=str(pdf_path))
            commands.append("cairosvg.svg2pdf(url=SVG)")
    else:
        exe=backend["executable"]
        for kind,path in (("png",png_path),("pdf",pdf_path)):
            if path is None:
                continue
            argv={
                "vl-convert":[exe,"svg2"+kind,"--input",str(svg_path),"--output",str(path)],
                "rsvg-convert":[exe,"-f",kind,"-o",str(path),str(svg_path)],
                "inkscape":[exe,str(svg_path),"--export-type="+kind,"--export-filename="+str(path)],
            }[engine]
            process=subprocess.run(argv,capture_output=True,text=True,check=False,timeout=120)
            require(process.returncode==0,
                    f"renderer exited {process.returncode}: {argv!r}: {process.stderr.strip() or process.stdout.strip()}")
            commands.append(argv)
    return commands


def export_svg(svg_path,formats,renderer="auto",out_dir=None,audit_path=None):
    directory = Path(out_dir) if out_dir is not None else Path(svg_path).parent
    with output_guard(directory):
        return export_locked(svg_path,formats,renderer,directory,audit_path)


def export_locked(svg_path,formats,renderer,out_dir,audit_path):
    svg_path=Path(svg_path)
    out_dir.mkdir(parents=True,exist_ok=True)
    kinds=[part.strip() for part in formats.split(",") if part.strip()] if isinstance(formats,str) else list(formats)
    require(kinds and len(set(kinds))==len(kinds) and set(kinds)<={"png","pdf"},
            "formats must contain unique png and/or pdf")
    paths={kind:out_dir/(svg_path.stem+"."+kind) for kind in ("png", "pdf") if kind in kinds}
    before=snapshot(paths.values())
    source = svg_path.read_bytes()
    backend=discover_renderer(renderer)
    report={"schema_version":"1.1","tool_version":TOOL_VERSION,"svg":str(svg_path),
            "svg_sha256":sha256_bytes(source),"requested_formats":kinds,
            "renderer":{k:v for k,v in backend.items() if k!="module"},"artifacts":{},"errors":[]}
    preserved = [{"path": str(p), "sha256": sha256_bytes(b)} for p,b in before.items() if b is not None]
    if not backend.get("name"):
        message = ("No requested SVG renderer is available. Searched: " + "; ".join(backend["attempted"])
                   + ". SVG retained; any prior exports were retained; no new preview claimed.")
        report.update(status="failed", errors=[message], preserved_previous_artifacts=preserved)
        if audit_path:
            atomic_json(audit_path,report)
        raise ToolError(message)
    try:
        root,_,duplicates=parse_svg(source)
        require(not duplicates,"duplicate SVG IDs")
        for element in root.iter():
            require(local_name(element.tag) not in {"foreignObject","script"},
                    "active SVG content cannot be exported")
            require(not any(local_name(attr)=="href" and not (val.startswith("#") or val.startswith("data:image/"))
                            for attr,val in element.attrib.items()),"external references cannot be exported")
        with tempfile.TemporaryDirectory(prefix=svg_path.stem+".export.",dir=out_dir) as temporary:
            staged_dir=Path(temporary)
            stage={kind:staged_dir/path.name for kind,path in paths.items()}
            report["renderer"]["commands"]=run_renderer(backend,svg_path,stage.get("png"),stage.get("pdf"))
            require(sha256_file(svg_path)==report["svg_sha256"],"SVG changed during export; refusing mixed-version previews")
            expected_size = tuple(round(float(root.get(name))) for name in ("width","height"))
            checked={}
            for kind,staged_path in stage.items():
                if kind=="png":
                    check=png_audit(staged_path,*expected_size)
                else:
                    check=pdf_audit(staged_path)
                content=staged_path.read_bytes()
                checked[kind]=content
                report["artifacts"][kind]={"path":str(paths[kind]),"sha256":sha256_bytes(content),
                                          "bytes":len(content),"audit":check}
            for kind,content in checked.items():
                atomic_bytes(paths[kind],content)
        report["status"]="pass_with_unconfirmed_visual_review"
    except Exception as exc:
        restore(before)
        report.update(status="failed",artifacts={})
        report["errors"].append(str(exc))
        report["preserved_previous_artifacts"] = preserved
        if audit_path:
            atomic_json(audit_path,report)
        raise ToolError(f"export failed; SVG and prior exports retained transactionally: {exc}") from exc
    if audit_path:
        try:
            atomic_json(audit_path,report)
        except OSError:
            restore(before)
            raise
    return report


def build(data_path,mapping_path,style_path,out_dir,stem="figure",export_formats=None,renderer="auto",
          final_scale=1.0,min_font=7.0,min_stroke=.5,strict=False):
    directory=Path(out_dir)
    with output_guard(directory):
        return build_locked(data_path,mapping_path,style_path,directory,stem,export_formats,renderer,
                            final_scale,min_font,min_stroke,strict)


def build_locked(data_path,mapping_path,style_path,out_dir,stem,export_formats,renderer,
                 final_scale,min_font,min_stroke,strict):
    require(valid_id(stem),"invalid stem")
    data,mapping,style=[load_json(path) for path in (data_path,mapping_path,style_path)]
    content=render_svg(data,mapping,style)
    design=design_audit(data,mapping,style,content,final_scale,min_font,min_stroke,strict)
    source_script=Path(__file__).read_bytes()
    paths={key:out_dir/name for key,name in {
        "svg":stem+".svg","png":stem+".png","pdf":stem+".pdf","plot_script":"plot_chart.py",
        "design":"design_audit.json","export":"export_checks.json","build":"build_audit.json"}.items()}
    out_dir.mkdir(parents=True,exist_ok=True)
    pre=snapshot(paths.values())
    old_build=pre[paths["svg"]] is not None and pre[paths["build"]] is not None
    log={"schema_version":"1.1","tool_version":TOOL_VERSION,"case_id":data["case_id"],
         "inputs":{name:{"path":str(path),"sha256":sha256_bytes(json_bytes(obj))}
                   for name,path,obj in zip(("data","mapping","style"),(data_path,mapping_path,style_path),(data,mapping,style))},
         "outputs":{"svg":{"path":str(paths["svg"]),"sha256":sha256_bytes(content)},
                    "plot_script":{"path":str(paths["plot_script"]),"sha256":sha256_bytes(source_script)},
                    "design_audit":str(paths["design"])},
         "design_status":design["status"],"numeric_mark_recovery":design["numeric_mark_recovery"],
         "deterministic_svg":design["deterministic_rerender"],"export_status":"not_requested",
         "scientific_and_visual_review":"still required","status":"pass_with_unconfirmed_visual_review",
         "export_error":None}
    committed_log = False
    export_error = None
    try:
        atomic_bytes(paths["svg"],content)
        atomic_bytes(paths["plot_script"],source_script)
        atomic_json(paths["design"],design)
        if export_formats and design["status"] != "fail":
            try:
                exported = export_locked(paths["svg"],export_formats,renderer,out_dir,paths["export"])
                log["export_status"] = exported["status"]
            except ToolError as exc:
                export_error = str(exc)
                log["export_status"] = "failed"
        elif not export_formats and pre[paths["svg"]] != content:
            removed = []
            for kind in ("png", "pdf"):
                path=paths[kind]
                if pre[path] is not None:
                    removed.append({"path":str(path),"sha256":sha256_bytes(pre[path])})
                    path.unlink(missing_ok=True)
            atomic_json(paths["export"],{"schema_version":"1.1","tool_version":TOOL_VERSION,
                        "status":"not_requested","svg":str(paths["svg"]),"svg_sha256":sha256_bytes(content),
                        "artifacts":{},"errors":[],"stale_outputs_removed":removed})
        if export_error or design["status"] == "fail":
            log.update(status="failed", export_error=export_error)
        committed_log = True
        atomic_json(paths["build"],log)
        if export_error:
            raise ToolError(export_error)
        require(design["status"] != "fail", "design audit failed; see design_audit.json")
    except Exception as exc:
        try:
            failure = load_json(paths["export"]) if paths["export"].is_file() else None
        except ToolError:
            failure = None
        restore(pre)
        if not committed_log:
            log = {key: log[key] for key in ("schema_version","tool_version","case_id","design_status",
                                            "numeric_mark_recovery","scientific_and_visual_review","export_status")}
            log.update(status="failed", export_error=export_error or str(exc))
        atomic_json(out_dir/("build_failure.json" if old_build else paths["build"].name),log)
        atomic_json(out_dir/("design_failure.json" if old_build else paths["design"].name),design)
        if failure:
            atomic_json(out_dir/("export_failure.json" if old_build else paths["export"].name),failure)
        if isinstance(exc,ToolError):
            raise
        raise ToolError(f"build failed; previous complete outputs restored: {exc}") from exc
    return log


def verify_rerender(data_path,mapping_path,style_path,svg,output=None):
    expected=render_svg(load_json(data_path),load_json(mapping_path),load_json(style_path))
    actual=Path(svg).read_bytes()
    report={"tool_version":TOOL_VERSION,
            "status":"pass" if expected==actual else "fail","byte_identical":expected==actual,
            "expected_svg_sha256":sha256_bytes(expected),"actual_svg_sha256":sha256_bytes(actual)}
    if output:
        atomic_json(output,report)
    return report


def frozen_flags(parser):
    for name in ("data","mapping","style"):
        parser.add_argument("--"+name,type=Path,required=True)


def quality_flags(parser):
    parser.add_argument("--final-scale",type=float,default=1.0)
    parser.add_argument("--min-font-size",type=float,default=7.0)
    parser.add_argument("--min-stroke",type=float,default=.5)
    parser.add_argument("--strict",action="store_true")


def renderer_flag(parser):
    parser.add_argument("--renderer",default="auto",choices=("auto",*RENDERERS))


def named_paths(parser,*fields):
    for field in fields:
        parser.add_argument("--"+field,type=Path,required=True)


def parser_for_tool():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version",action="version",version=TOOL_VERSION)
    subs=cli.add_subparsers(dest="command",required=True)
    init=subs.add_parser("init-result",help="initialize the original case contract")
    named_paths(init,"case","output")
    init.add_argument("--contract-snapshot",type=Path)
    compiler=subs.add_parser("build",help="build editable SVG, plot script and real previews")
    frozen_flags(compiler)
    named_paths(compiler,"out-dir")
    compiler.add_argument("--stem",default="figure")
    compiler.add_argument("--export",dest="formats")
    quality_flags(compiler)
    renderer_flag(compiler)
    exporter=subs.add_parser("export",help="render SVG to PNG and PDF with installed tools")
    named_paths(exporter,"svg")
    exporter.add_argument("--formats",required=True)
    exporter.add_argument("--out-dir",type=Path)
    exporter.add_argument("--audit",type=Path)
    renderer_flag(exporter)
    for name in ("verify-rerender","audit-design","recover-marks"):
        parser=subs.add_parser(name)
        frozen_flags(parser)
        named_paths(parser,"svg")
        parser.add_argument("--output",type=Path,required=name!="verify-rerender")
        if name=="audit-design":
            quality_flags(parser)
    lookup=subs.add_parser("reverse-lookup",help="trace mark, cell, or row")
    named_paths(lookup,"mapping","output")
    select=lookup.add_mutually_exclusive_group(required=True)
    for flag in ("mark","cell","row"):
        select.add_argument("--"+flag)
    audit=subs.add_parser("audit-source",help="confirm source hashes, cells and original typed values")
    named_paths(audit,"mapping","output")
    revision=subs.add_parser("check-revision",help="compare frozen sources and SVGs under an edit scope")
    named_paths(revision,"before-mapping","after-mapping","before-svg","after-svg","output")
    for name in ("allow-cell","allow-element"):
        revision.add_argument("--"+name,action="append",default=[])
    update=subs.add_parser("update-cell",help="refresh an evidenced cell and all affected mappings")
    named_paths(update,"data","mapping","source","out-data","out-mapping","record")
    for name in ("table","row","field","raw","value","unit","source-sha256"):
        update.add_argument("--"+name,required=True)
    return cli


def run_plot(argv):
    parser=argparse.ArgumentParser(description="Replot a frozen source-value chart")
    frozen_flags(parser)
    named_paths(parser,"output")
    parser.add_argument("--png",type=Path)
    parser.add_argument("--pdf",type=Path)
    parser.add_argument("--renderer", default="auto")
    args=parser.parse_args(argv)
    svg=render_svg(*(load_json(path) for path in (args.data,args.mapping,args.style)))
    requested={fmt:getattr(args,fmt) for fmt in ("png","pdf") if getattr(args,fmt)}
    report_path = args.output.parent / "export_checks.json"
    targets = [args.output]
    if requested:
        targets.extend([args.output.with_suffix(".png"), args.output.with_suffix(".pdf"), report_path])
        reserved = {args.output.resolve(), report_path.resolve(),
                    *(getattr(args, field).resolve() for field in ("data", "mapping", "style"))}
        for kind, path in requested.items():
            other = "pdf" if kind == "png" else "png"
            require(path.resolve() not in reserved | {args.output.with_suffix("." + other).resolve()},
                    "preview destinations must not replace the SVG, its inputs or another artifact")
        require(len({path.resolve() for path in requested.values()}) == len(requested),
                "distinct preview formats require different destinations")
        targets.extend(requested.values())
    with ExitStack() as locks:
        for parent in sorted({path.resolve().parent for path in targets}):
            locks.enter_context(output_guard(parent))
        before = snapshot(targets)
        try:
            atomic_bytes(args.output,svg)
            if requested:
                report = export_locked(args.output, list(requested), args.renderer, args.output.parent, report_path)
                for kind, path in requested.items():
                    canonical = Path(report["artifacts"][kind]["path"])
                    if canonical.resolve() != path.resolve():
                        atomic_bytes(path, canonical.read_bytes())
        except Exception:
            restore(before)
            raise
    print(f"plotted {args.output}")
    return 0


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0].startswith("--") and argv[0] != "--version":
            return run_plot(argv)
        args=parser_for_tool().parse_args(argv)
        command=args.command
        if command=="init-result":
            report=init_result(args.case,args.output,args.contract_snapshot)
            print(f"initialized early partial result: {args.output}; status={report['status']}")
        elif command=="build":
            report=build(args.data,args.mapping,args.style,args.out_dir,args.stem,args.formats,args.renderer,
                         args.final_scale,args.min_font_size,args.min_stroke,args.strict)
            print(f"built {args.out_dir / (args.stem + '.svg')}; deterministic SVG; "
                  f"design {report['design_status']}; exports {report['export_status']}")
        elif command=="export":
            report=export_svg(args.svg,args.formats,args.renderer,args.out_dir,args.audit)
            print(f"exports {report['status']}: {', '.join(report['artifacts'])}")
        elif command=="verify-rerender":
            report=verify_rerender(args.data,args.mapping,args.style,args.svg,args.output)
            require(report["status"] == "pass", "deterministic rerender mismatch")
            print(f"rerender pass: {report['actual_svg_sha256']}")
        elif command=="update-cell":
            try:
                value = json.loads(args.value, parse_constant=invalid_constant)
            except ValueError as exc:
                raise ToolError(f"--value must be typed JSON: {exc}") from exc
            report=update_cell(args.data,args.mapping,args.table,args.row,args.field,args.raw,value,
                               args.unit,args.source,args.source_sha256,args.out_data,args.out_mapping)
            atomic_json(args.record,report)
            print(f"updated {len(report['affected_mapping_ids'])} mapping(s); regenerate the SVG and change log")
        else:
            if command=="reverse-lookup":
                name=next(key for key in ("mark","cell","row") if getattr(args,key) is not None)
                report=reverse_lookup(load_json(args.mapping),name,getattr(args,name))
            elif command=="audit-source":
                report=audit_source_mapping(load_json(args.mapping))
            elif command=="check-revision":
                report=check_revision(load_json(args.before_mapping),load_json(args.after_mapping),
                                      args.before_svg.read_bytes(),args.after_svg.read_bytes(),
                                      args.allow_cell,args.allow_element)
            else:
                inputs=[load_json(path) for path in (args.data,args.mapping,args.style)]
                if command=="recover-marks":
                    report=recover_svg(*inputs,args.svg.read_bytes())
                else:
                    report=design_audit(*inputs,args.svg.read_bytes(),args.final_scale,args.min_font_size,
                                        args.min_stroke,args.strict)
            atomic_json(args.output,report)
            status = report["status"]
            if command == "reverse-lookup":
                print(f"reverse lookup: {len(report['reverse_links'])} mapping link(s), "
                      f"{len(report['frozen_rows'])} frozen row(s)")
            elif command == "audit-source":
                print(f"source audit {status}: {len(report['issues'])} issue(s)")
            elif command == "check-revision":
                print(f"revision {status}: {len(report['changed_cells'])} cell(s), "
                      f"{report['unchanged_numeric_marks_checked']} unrelated numeric mark(s) checked")
            elif command == "recover-marks":
                print(f"numeric recovery {status}: {report['recovered_numeric_values']}/{report['expected_numeric_values']}")
            else:
                print(f"design {status}: {report['issue_counts']}")
            return int(status == "fail")
        return 0
    except ToolError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, StopIteration, ET.ParseError, zlib.error) as exc:
        print(f"RUNTIME/INPUT FAILURE: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"RUNTIME FAILURE: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__=="__main__":
    sys.exit(main())
