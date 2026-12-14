#!/usr/bin/env python3
"""Check editable vector structure, approved edit scope, and final previews."""
import argparse
import ast
import math
from pathlib import Path
import re
import struct
import sys
import zlib
from xml.etree import ElementTree as ET

from chart_tool import (
    ToolError, link_diagnostics, load_json, numeric_canvas, parse_svg,
    pdf_audit, png_audit, require, sha256_file, strict_real, tree_signature,
    view_dimensions,
)
from validate_mapping import validate as validate_mapping


def review_edit(original, change_file, final, final_root, final_ids):
    require(original and change_file, "--original-svg and --change-log are required together")
    root, before, duplicates = parse_svg(original.read_bytes())
    require(not duplicates, f"original SVG has duplicate IDs: {sorted(duplicates)}")
    report = load_json(change_file)
    require(isinstance(report, dict), "change log must be an object")
    errors = []
    for field, path in (("source_sha256", original), ("output_sha256", final)):
        if report.get(field) != sha256_file(path):
            errors.append(f"edit log {field} differs from actual {path.name}")
    changed_canvas = report.get("canvas_changed")
    if type(changed_canvas) is not bool:
        errors.append("canvas_changed must be boolean")
    elif not changed_canvas:
        for attr in ("width", "height", "viewBox"):
            if root.get(attr) != final_root.get(attr):
                errors.append(f"canvas {attr} changed without authorization in the log")
    declarations = {}
    entries = report.get("changes")
    if not isinstance(entries, list):
        return errors + ["edit log changes must be an array"]
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("edit log change must be an object")
            continue
        uid, op = entry.get("element_id"), entry.get("operation")
        if not isinstance(uid, str) or not uid or uid in declarations:
            errors.append("each edit requires a unique element ID")
            continue
        declarations[uid] = op
        if (not {"before", "after"} <= entry.keys() or
                not isinstance(entry.get("source_locators"), list) or not entry["source_locators"]
                or any(not isinstance(s,dict) or not s.get("source_id") or not s.get("locator")
                       for s in entry["source_locators"]) or
                entry.get("confirmation") not in {"required", "not_required"}):
            errors.append(f"{uid}: log must retain before/after, locators and confirmation")
        expected = {"add": (False, True), "remove": (True, False), "update": (True, True)}.get(op)
        if expected != (uid in before, uid in final_ids):
            errors.append(f"{uid}: edit operation is inconsistent with before/after SVG")
    for uid in sorted(before.keys() | final_ids.keys()):
        if uid in declarations:
            continue
        if (uid not in before or uid not in final_ids or
                tree_signature(before[uid]) != tree_signature(final_ids[uid])):
            errors.append(f"unlogged change to original SVG element {uid}")
    return errors


def check_report(report_file, svg, root, supplied, actual):
    report = load_json(report_file)
    require(isinstance(report,dict) and str(report.get("status","")).startswith("pass"),
            "export report does not record a passing render")
    errors = []
    if report.get("svg_sha256") != sha256_file(svg):
        errors.append("export report is stale: SVG SHA-256 differs")
    kinds = report.get("requested_formats")
    require(isinstance(kinds,list) and kinds and all(k in ("png","pdf") for k in kinds) and
            len(set(kinds))==len(kinds), "export report must list unique PNG/PDF formats")
    artifacts = report.get("artifacts")
    require(isinstance(artifacts,dict) and artifacts.keys()==set(kinds),
            "export report artifacts differ from requested formats")
    for kind in sorted(set(kinds) | supplied.keys()):
        row=artifacts.get(kind)
        path=supplied.get(kind)
        name=kind.upper()
        if kind not in kinds or path is None or not isinstance(row,dict):
            errors.append(f"{name}: artifact must be supplied and listed in the export report")
            continue
        if not row.get("path") or Path(row["path"]).resolve()!=path.resolve():
            errors.append(f"{name}: export report references a different file path")
        if row.get("sha256")!=sha256_file(path):
            errors.append(f"{name}: export report is stale, sha256 was changed")
        info=actual.get(kind)
        if info is None:
            continue
        audit=row.get("audit", {})
        if not isinstance(audit,dict):
            errors.append(f"{name}: invalid audit in export report")
            continue
        if kind=="png":
            dimensions=(info["width"],info["height"])
            if dimensions!=(audit.get("width"),audit.get("height")):
                errors.append("PNG dimensions differ from the export report")
            if (canvas:=numeric_canvas(root)) and canvas!=dimensions:
                errors.append("PNG dimensions differ from the final numeric SVG canvas")
        else:
            box=info.get("media_box")
            if box!=audit.get("media_box"):
                errors.append("PDF MediaBox dimensions differ from the export report")
            if box:
                w,h=view_dimensions(root)
                if not math.isclose(w/h,box["width_pt"]/box["height_pt"],rel_tol=1e-6):
                    errors.append("PDF aspect ratio differs from the SVG viewBox")
    return errors


def parse_size(text):
    match=re.fullmatch(r"([1-9]\d*)[xX]([1-9]\d*)",text)
    if not match:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT with positive integers")
    return int(match[1]),int(match[2])


def positive_value(text):
    num=strict_real(text)
    if num<=0:
        raise argparse.ArgumentTypeError("must be positive")
    return num


def validate(args, parsed_svg, mapping):
    errors=[]
    root,ids,duplicate=parsed_svg
    if duplicate:
        errors.append(f"duplicate SVG IDs: {sorted(duplicate)}")
    try:
        view_dimensions(root)
    except (ToolError, ValueError) as exc:
        errors.append(f"invalid viewBox: {exc}")
    for axis,expected in (("width",args.expect_width),("height",args.expect_height)):
        if expected is not None and root.get(axis, "").strip() != expected.strip():
            errors.append(f"SVG {axis} must be exactly {expected!r}, found {root.get(axis)!r}")
    mapping_errors,mapping_warnings=validate_mapping(mapping)
    errors.extend(mapping_errors+mapping_warnings)
    if args.allow_images and not (args.original_svg and args.change_log):
        errors.append("--allow-images requires source-preserving edit mode")
    if not mapping_errors:
        errors.extend(message for _,message in link_diagnostics(root,ids,mapping,allow_images=args.allow_images))
    if args.plot_script:
        try:
            ast.parse(args.plot_script.read_text(encoding="utf-8"),filename=str(args.plot_script))
        except (OSError, SyntaxError) as exc:
            errors.append(f"plotting script is unreadable or has invalid Python syntax: {exc}")
    if args.original_svg or args.change_log:
        errors.extend(review_edit(args.original_svg,args.change_log,args.svg,root,ids))
    supplied={kind:getattr(args,kind) for kind in ("png","pdf") if getattr(args,kind)}
    actual={}
    for kind,file in supplied.items():
        try:
            actual[kind]=(png_audit(file, verify_pixels=False) if kind=="png"
                          else pdf_audit(file, verify_xref=False))
        except (ToolError,OSError,zlib.error,struct.error) as exc:
            errors.append(f"{kind.upper()}: {exc}")
    if args.png_size or args.expect_dpi:
        info=actual.get("png")
        if args.png is None:
            errors.append("--png-size/--expect-dpi require --png")
        elif info:
            if args.png_size and args.png_size!=(info["width"],info["height"]):
                errors.append(f"PNG dimensions differ from {args.png_size}")
            if args.expect_dpi and not (info["dpi"] and all(abs(v-args.expect_dpi)<=.5 for v in info["dpi"])):
                errors.append(f"PNG resolution does not confirm {args.expect_dpi} DPI")
    if args.export_checks:
        errors.extend(check_report(args.export_checks,args.svg,root,supplied,actual))
    return errors


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg",type=Path)
    parser.add_argument("--mapping",type=Path,required=True)
    for field in ("plot-script","png","pdf","original-svg","change-log","export-checks"):
        parser.add_argument("--"+field,type=Path)
    parser.add_argument("--expect-width")
    parser.add_argument("--expect-height")
    parser.add_argument("--png-size",type=parse_size)
    parser.add_argument("--expect-dpi",type=positive_value)
    parser.add_argument("--allow-images",action="store_true")
    args=parser.parse_args(argv)
    try:
        parsed_svg = parse_svg(args.svg.read_bytes())
    except (OSError, ToolError, ET.ParseError) as exc:
        print(f"INPUT ERROR: cannot parse SVG: {exc}", file=sys.stderr)
        return 2
    try:
        mapping = load_json(args.mapping)
    except ToolError as exc:
        print(f"INPUT ERROR: cannot read mapping: {exc}", file=sys.stderr)
        return 2
    try:
        errors=validate(args, parsed_svg, mapping)
    except (ToolError,OSError,ValueError,TypeError,KeyError,ET.ParseError,struct.error,SyntaxError) as exc:
        errors=[str(exc)]
    if errors:
        for item in errors:
            print("ERROR: "+item,file=sys.stderr)
        print(f"FAIL: {len(errors)} chart artifact error(s)", file=sys.stderr)
        return 1
    print("PASS: editable chart structure, mapping links, script syntax, and supplied preview containers")
    print("NOTE: visual, scientific, statistical, font-embedding, and renderer-fidelity review remain required")
    return 0


if __name__=="__main__":
    sys.exit(main())
