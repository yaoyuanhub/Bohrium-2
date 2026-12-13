"""Reconcile source locators and derived numeric labels with an editable artifact."""

import argparse
import csv
import json
import re
import subprocess
import unicodedata
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

from _common import elements_by_id, file_hash, parse_svg, read_json, write_json

NUMBER = re.compile(
    r"[+＋−-]?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)"
    r"(?:[eE][+−-]?[0-9]+)?"
)
READ_ERRORS = (KeyError, IndexError, TypeError, OSError, ValueError, subprocess.SubprocessError)


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split())


def has_phrase(needle, content):
    term, text = normalize(needle), normalize(content)
    if not term:
        return False
    numbers = [token.span() for token in NUMBER.finditer(text)]
    return any(
        not any(start < match.start() < stop or start < match.end() < stop for start, stop in numbers)
        for match in re.finditer(re.escape(term), text)
    )


def inside(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Evidence file lies outside the input directory")
    return path


@lru_cache(maxsize=32)
def load_json(path):
    return read_json(path)


@lru_cache(maxsize=32)
def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as rows:
        return list(csv.DictReader(rows))


@lru_cache(maxsize=64)
def page_text(path, number):
    if path.suffix.casefold() != ".pdf":
        return path.read_text(encoding="utf-8-sig")
    if not isinstance(number, int) or number < 1:
        raise ValueError("PDF references need a 1-based physical page")
    command = ["pdftotext", "-f", str(number), "-l", str(number), str(path), "-"]
    try:
        return subprocess.check_output(command, encoding="utf-8", stderr=subprocess.PIPE)
    except (FileNotFoundError, subprocess.CalledProcessError) as error:
        try:
            import fitz
        except ImportError:
            raise error from None
        with fitz.open(path) as document:
            if number > len(document):
                raise ValueError("Physical page is beyond the PDF") from error
            return document[number - 1].get_text()


def cell(path, record):
    if type(record) is not int or record < 1:
        raise ValueError("CSV record 1 follows the header")
    return load_csv(path)[record - 1]


def resolve_pointer(document, pointer):
    if pointer == "":
        return document
    if not pointer.startswith("/"):
        raise ValueError("A JSON pointer begins with /")
    for part in pointer[1:].split("/"):
        name = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", name):
                raise ValueError("Invalid index in JSON pointer")
            document = document[int(name)]
        else:
            document = document[name]
    return document


def excerpt(path, locator):
    if "pointer" in locator:
        value = resolve_pointer(load_json(path), locator["pointer"])
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if "record" in locator:
        return cell(path, locator["record"])[locator["column"]]
    return page_text(path, locator.get("page"))


def operand(root, locator):
    path = inside(root, locator["file"])
    if "record" in locator:
        row = cell(path, locator["record"])
        for name, value in locator.get("where", {}).items():
            if normalize(row[name]) != normalize(value):
                raise ValueError(f"Wrong source condition at {name}")
        if "unit_column" in locator and normalize(row[locator["unit_column"]]) != locator["unit"]:
            raise ValueError("CSV cell and declared unit differ")
    elif "pointer" in locator:
        if "unit_pointer" in locator and excerpt(path, {"pointer": locator["unit_pointer"]}) != locator["unit"]:
            raise ValueError("JSON value and declared unit differ")
    else:
        raise ValueError("Specify a CSV cell or JSON scalar for arithmetic")
    number = Decimal(normalize(excerpt(path, locator)).replace("−", "-"))
    if not number.is_finite():
        raise ValueError("Arithmetic requires a finite scalar")
    return number


def calculation(root, spec, displayed):
    current, baseline = spec["value"], spec["reference"]
    unit = current["unit"]
    if not unit or unit != baseline["unit"]:
        raise ValueError("The operands must have the same declared unit")
    first, second = operand(root, current), operand(root, baseline)
    operation = spec["operation"]
    delta = first - second
    if operation == "difference":
        if unit == "%":
            raise ValueError("State whether the result is in percentage points or relative percent")
        result, result_unit = delta, unit
    elif operation == "percentage_points":
        if unit != "%":
            raise ValueError("Percentage points require percentage-number inputs")
        result, result_unit = delta, "pp"
    else:
        if operation not in {"ratio", "relative_percent", "relative_decrease_percent"}:
            raise ValueError(f"Unknown calculation {operation!r}")
        if second == 0:
            raise ValueError("Zero reference cannot serve as a denominator")
        if operation == "ratio":
            result, result_unit = first / second, "ratio"
        else:
            signed_delta = delta if operation == "relative_percent" else -delta
            result, result_unit = 100 * signed_delta / second, "%"

    places = spec["places"]
    if type(places) is not int or not 0 <= places <= 12:
        raise ValueError("Display precision must be an integer between 0 and 12")
    rendered = result.quantize(Decimal(10) ** -places, rounding=ROUND_HALF_UP)
    if rendered.is_zero():
        rendered = rendered.copy_abs()
    template = spec["label_template"]
    if template.count("{value}") != 1 or not template.replace("{value}", "").strip():
        raise ValueError("Supply one value slot and surrounding label text")
    if result_unit == "%" and "%" not in template:
        raise ValueError("The display must identify percent")
    if result_unit == "pp" and not any(key in template.casefold() for key in ("pp", "百分点", "percentage point")):
        raise ValueError("The display must identify percentage points")
    label = template.replace("{value}", format(rendered, "f"))
    return {
        "operation": operation, "value": str(first), "reference": str(second),
        "unit": result_unit, "unrounded": str(result), "display": label,
        "display_found": has_phrase(label.replace("−", "-"), displayed.replace("−", "-")),
    }


def slide_text(shapes):
    for shape in shapes:
        if shape.has_text_frame:
            yield shape.text
        if shape.has_table:
            yield from (entry.text for entry in shape.table.iter_cells())
        if shape.has_chart:
            for series in shape.chart.series:
                yield str(series.name)
                yield from map(str, series.values)
        if hasattr(shape, "shapes"):
            yield from slide_text(shape.shapes)


def read_target(artifact):
    if artifact.suffix.casefold() == ".svg":
        index = elements_by_id(parse_svg(artifact).getroot())

        def svg_object(target):
            node = index.get(target["id"])
            if node is None:
                return "", "SVG target not found"
            return " ".join(node.itertext()), None

        return svg_object

    from pptx import Presentation

    slides = Presentation(artifact).slides

    def slide_object(target):
        page = target["page"]
        if type(page) is not int or not 1 <= page <= len(slides):
            return "", "missing slide"
        shapes = slides[page - 1].shapes
        if "shape_id" in target:
            shapes = [shape for shape in shapes if shape.shape_id == target["shape_id"]]
            if not shapes:
                return "", "missing shape"
        return "\n".join(slide_text(shapes)), None

    return slide_object


def audit(root, claims, artifact):
    if not claims:
        raise ValueError("Claim ledger is empty")
    get_target = read_target(artifact)
    seen = set()
    results = []
    for claim in claims:
        identifier = claim["id"]
        if identifier in seen:
            raise ValueError(f"Duplicate claim {identifier!r}")
        seen.add(identifier)
        source, target = claim["source"], claim["target"]
        path = inside(root, source["file"])
        issues = []
        try:
            if not has_phrase(source["quote"], excerpt(path, source)):
                issues.append("source quote missing at declared locator")
        except READ_ERRORS as error:
            issues.append(f"source unreadable: {error}")
        actual, target_issue = get_target(target)
        if target_issue:
            issues.append(target_issue)
        if target.get("text") and not has_phrase(target["text"], actual):
            issues.append("visible text differs from claim ledger")
        row = dict(claim)
        if "calculation" in claim:
            try:
                computed = calculation(root, claim["calculation"], actual)
                row["recomputed"] = computed
                if not computed["display_found"]:
                    issues.append("display differs from independently recomputed claim")
            except (*READ_ERRORS, DecimalException) as error:
                issues.append(f"derived claim unresolved: {error}")
        row.update(locator_check="review" if issues else "located", issues=issues)
        results.append(row)
    return {
        "artifact": artifact.name, "artifact_sha256": file_hash(artifact),
        "claims": results, "review_ids": [row["id"] for row in results if row["issues"]],
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sources", type=Path)
    cli.add_argument("claims", type=Path)
    cli.add_argument("artifact", type=Path)
    cli.add_argument("report", type=Path)
    args = cli.parse_args()
    report = audit(args.sources.resolve(), read_json(args.claims), args.artifact)
    write_json(args.report, report)
    if report["review_ids"]:
        raise SystemExit("Review claims: " + ", ".join(report["review_ids"]))


if __name__ == "__main__":
    main()
