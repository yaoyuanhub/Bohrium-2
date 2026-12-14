"""Locate paper evidence and compare cited values with the native objects in a deck."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile
import posixpath


NUMBER = re.compile(r"(?<![\d.])[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[Ee][+-]?\d+)?(?!\d|\.\d)")
TEXT = {".md", ".txt", ".markdown"}
REFERENCE = re.compile(r"(?i)(?<![A-Za-z])(?:fig(?:ure)?\.?|table|eq(?:uation)?\.?|pp?\.|slide|page|"
                       r"图|表|式|第\s*(?=\d+\s*页)|§)\s*[Ss]?\(?\d+(?:[.\-–]\d+)*[A-Za-z]?\)?"
                       r"|\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
CLAUSE = re.compile(r"(?:[;；。！？!?|，]|,(?!\d)|\.(?=\s|$)|\b(?:whereas|while|versus|vs\.?|and|but)\b|而)", re.I)
SENTENCE = re.compile(r"(?:[;；。！？!?]|\.(?=\s|$))")
QUALIFIED = re.compile(r"[<>≤≥≠≈~±∼≲≳≃＜＞]|\b(?:no|not|never|without|only up to|up to|at most|at least|"
                       r"maximum(?: of)?|minimum(?: of)?|below|above|under|over|less|more than|greater|"
                       r"fewer|exceed\w*|around|nearly|roughly|approximately|approx\.?|about|"
                       r"ranged?|between|estimated?|bound|limit|instead of|excluded?|excluding)\b|"
                       r"不超过|不低于|不高于|至少|至多|小于|大于|低于|高于|约为|约等于|并非|不等于|未达|最多", re.I)


def sha(path):
    with Path(path).open("rb") as inp:
        return hashlib.file_digest(inp, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _hash_stream(inp)


def _hash_stream(inp):
    digest = hashlib.sha256()
    for part in iter(lambda: inp.read(1024 * 1024), b""):
        digest.update(part)
    return digest.hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split())


def literal(text, token):
    """A signed decimal, ASCII unit or label must occupy a complete token."""
    t = norm(token)
    if not t:
        return False
    alpha = r"[A-Za-z0-9_µμ]"
    left = r"(?<!" + alpha + ")" if re.match(alpha, t[0]) else ""
    right = r"(?!" + alpha + ")" if re.match(alpha, t[-1]) else ""
    return re.search(left + re.escape(t) + right, norm(text)) is not None


def unit_string(text):
    return re.sub(r"\s*([/·⋅×*^⁄])\s*", r"\1", norm(text))


def full_unit(text, unit):
    unit = unit_string(unit)
    if not unit:
        return False
    text = unit_string(text)
    symbols = r"A-Za-z0-9_µμ°%⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀-₉/·⋅×*^⁄"
    token = re.compile(r"(?<![" + symbols + "])" + re.escape(unit) + r"(?![" + symbols + "])")
    for match in token.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if re.match(r"\s+(?:per\b|[A-Za-zµμ]+(?:[⁻−^-]|\d))", after):
            continue
        if re.search(r"\bper\s+$", before):
            continue
        return True
    return False


def header_unit(header, content, unit):
    declared = re.search(r"[（(\[]([^()（）\[\]]+)[）)\]]\s*$", norm(header))
    if declared:
        return unit_string(declared.group(1)) == unit_string(unit)
    return full_unit(header, unit) or full_unit(content, unit)


def plain_reading(text, value, unit):
    found = list(NUMBER.finditer(norm(text)))
    if len(found) != 1 or found[0].group() != value:
        return False
    match = found[0]
    rest = (norm(text)[:match.start()] + norm(text)[match.end():]).strip()
    return not rest or unit_string(rest) == unit_string(unit)


def numbers(text):
    return NUMBER.findall(norm(text))


def decimal(value):
    try:
        result = Decimal(str(value).replace("−", "-"))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def span_present(short, long):
    """Locate the entire excerpt without truncating a signed numeric token."""
    short, long = norm(short), norm(long)
    for match in re.finditer(re.escape(short), long):
        start, end = match.span()
        if any(a.start() < start < a.end() or a.start() < end < a.end() for a in NUMBER.finditer(long)):
            continue
        return True
    return False


def pymu():
    try:
        import pymupdf as pdf
    except ImportError:
        import fitz as pdf
    return pdf


def pdf_page(document, position):
    if document.needs_pass:
        raise ValueError("PDF is encrypted")
    page = document[position - 1]
    return page.get_text("text", sort=True)


def read_source(path):
    path = Path(path).resolve()
    item = dict(path=str(path), sha256=None, kind="unavailable", records=[])
    try:
        item["sha256"] = sha(path)
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            item["kind"] = "pdf"
            with pymu().open(path) as doc:
                if doc.needs_pass:
                    raise ValueError("PDF is encrypted")
                for i in range(1, len(doc) + 1):
                    text = pdf_page(doc, i)
                    item["records"].append(dict(page=i, text=text, state="text" if text.strip() else "image_only"))
        elif suffix == ".json":
            from structured import locations
            item.update(kind="json", records=locations(path))
        elif suffix in TEXT:
            item["kind"] = "text"
            lines = path.read_text("utf-8-sig").splitlines()
            item["records"] = [dict(line=i, text=line) for i, line in enumerate(lines, 1)]
        elif suffix in {".csv", ".tsv"}:
            item["kind"] = "csv"
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for i, cells in enumerate(csv.reader(stream, delimiter="\t" if suffix == ".tsv" else ","), 1):
                    item["records"].append(dict(row=i, cells=cells, text=" | ".join(cells)))
        else:
            item["error"] = "Unsupported source format"
    except (OSError, ImportError, ValueError, RuntimeError, csv.Error) as error:
        item["error"] = str(error)
    return item


def index(output, paths):
    sources = {f"S{i}": read_source(p) for i, p in enumerate(paths, 1)}
    write(output, dict(version=1, sources=sources))
    print(json.dumps({k: dict(kind=v["kind"], locations=len(v["records"]), error=v.get("error"))
                      for k, v in sources.items()}, ensure_ascii=False))
    return int(any("error" in v for v in sources.values()))


def search(index_path, query, limit):
    sources = json.loads(Path(index_path).read_text("utf-8"))["sources"]
    terms = norm(query).casefold().split()
    if not terms or limit < 1:
        raise ValueError("Supply a search phrase and a positive result count")
    matches = []
    for sid, source in sources.items():
        for rec in source["records"]:
            text = norm(rec["text"])
            lower = text.casefold()
            positions = [lower.find(term) for term in terms]
            hits = [pos for pos in positions if pos >= 0]
            if hits:
                start = max(0, min(hits) - 65)
                loc = {k: rec[k] for k in ("page", "row", "line", "pointer") if k in rec}
                matches.append((len(hits), dict(source=sid, **loc, snippet=text[start:start + 300])))
    print(json.dumps([v for _, v in sorted(matches, key=lambda pair: -pair[0])[:limit]], ensure_ascii=False))


def crop(index_path, sid, page, box, target):
    item = json.loads(Path(index_path).read_text("utf-8"))["sources"][sid]
    if item["kind"] != "pdf" or item["sha256"] != sha(item["path"]):
        raise ValueError("Expected an unchanged, indexed PDF")
    pdf = pymu()
    with pdf.open(item["path"]) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError("Physical page outside PDF")
        sheet = doc[page - 1]
        region = pdf.Rect(*box)
        if sheet.rotation:
            raise ValueError("Use a native PDF viewer to confirm rotated page coordinates before cropping")
        if region.is_empty or not sheet.rect.contains(region):
            raise ValueError("Crop rectangle outside physical page")
        if region.width * region.height * 4 > 16_000_000:
            raise ValueError("Select a smaller panel (crop exceeds 16 megapixels)")
        dest = Path(target)
        if dest.suffix.lower() != ".png":
            raise ValueError("Crop output must be a PNG")
        dest.parent.mkdir(parents=True, exist_ok=True)
        sheet.get_pixmap(matrix=pdf.Matrix(2, 2), clip=region, alpha=False).save(dest)
    write(str(dest) + ".source.json", dict(source=sid, source_sha256=item["sha256"], page=page,
          box_points=list(box), zoom=2, output_sha256=sha(dest), status="requires_panel_and_caption_review"))


def walk_shapes(shapes):
    for shape in shapes:
        if shape.shape_type == 6:
            yield from walk_shapes(shape.shapes)
        else:
            yield shape


class Workbook:
    """Read only cells addressed by a native chart's worksheet references."""
    sheet_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    relationship = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

    def __init__(self, archive):
        self.archive, self.sheets = archive, {}
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = {node.get("Id"): node.get("Target") for node in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        self.paths = {}
        for node in book.iter(self.sheet_ns + "sheet"):
            target = rels[node.get(self.relationship)]
            self.paths[node.get("name")] = (target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target)))
        self.strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            for element in ET.fromstring(archive.read("xl/sharedStrings.xml")):
                self.strings.append("".join(t.text or "" for t in element.iter(self.sheet_ns + "t")))

    def cells(self, formula, expected):
        if "!" not in formula:
            raise LookupError("chart data uses an unsupported range")
        sheet, coords = formula.rsplit("!", 1)
        sheet = sheet.strip("'").replace("''", "'")
        match = re.fullmatch(r"\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?", coords)
        if not match or sheet not in self.paths:
            raise LookupError("chart data uses an external or unsupported worksheet range")
        a, low, b, high = match.groups()
        low, high = int(low), int(high or low)
        if (b and a != b) or high - low + 1 != expected:
            raise LookupError("worksheet range is not a matching vertical data vector")
        if sheet not in self.sheets:
            cells = {}
            for cell in ET.fromstring(self.archive.read(self.paths[sheet])).iter(self.sheet_ns + "c"):
                val = cell.findtext(self.sheet_ns + "v")
                if cell.get("t") == "s" and val is not None:
                    val = self.strings[int(val)]
                elif cell.get("t") == "inlineStr":
                    val = "".join(t.text or "" for t in cell.iter(self.sheet_ns + "t"))
                cells[cell.get("r")] = val
            self.sheets[sheet] = cells
        return [self.sheets[sheet].get(a + str(n)) for n in range(low, high + 1)]


def workbook_check(chart, categories):
    part = chart.part.chart_workbook.xlsx_part
    if part is None:
        raise LookupError("no embedded source workbook")
    with ZipFile(BytesIO(part.blob)) as archive:
        book = Workbook(archive)
        for s in chart.series:
            for field, target in (("tx", [s.name]), ("cat", categories), ("val", list(s.values))):
                formula = s._element.xpath(f"./c:{field}/*/c:f/text()")
                if len(formula) != 1:
                    raise LookupError(f"no single worksheet formula for {field}")
                cells = book.cells(formula[0], len(target))
                for expected, stored in zip(target, cells):
                    equal = expected is None and stored is None
                    if expected is not None and stored is not None:
                        equal = decimal(expected) == decimal(stored) if field == "val" else norm(expected) == norm(stored)
                    if not equal:
                        raise ValueError(f"native chart cache and editable worksheet disagree for {field}")


def inventory(slide):
    """Object ordinals are one-based within a type in slide traversal order."""
    result = dict(chart=[], table=[], text=[], narrative=[])
    for shape in walk_shapes(slide.shapes):
        if shape.has_text_frame:
            result["text"].append(shape.text)
            ph = int(shape.placeholder_format.type) if shape.is_placeholder else None
            if ph not in {13, 15, 16}:
                result["narrative"].extend(p.text for p in shape.text_frame.paragraphs)
        if shape.has_table:
            result["table"].append([[c.text for c in row.cells] for row in shape.table.rows])
        if shape.has_chart:
            chart = shape.chart
            try:
                if len(chart.plots) != 1:
                    raise ValueError("multi-plot chart needs native review")
                cat = [norm(c.label) for c in chart.plots[0].categories]
                if not cat or len(cat) != len(set(cat)) or any(not c for c in cat):
                    raise ValueError("missing, hierarchical or duplicate category labels")
                values = {}
                for series in chart.series:
                    label = norm(series.name)
                    if label in values or not label or len(series.values) != len(cat):
                        raise ValueError("ambiguous series or category mapping")
                    values[label] = dict(zip(cat, series.values))
                axis = ""
                try:
                    value_axis = chart.value_axis
                    if value_axis.has_title:
                        axis = value_axis.axis_title.text_frame.text
                except (ValueError, AttributeError):
                    pass
                item = dict(values=values, axis=axis)
                try:
                    workbook_check(chart, cat)
                except ValueError as exc:
                    item["workbook_conflict"] = str(exc)
                except (LookupError, OSError, BadZipFile, AttributeError, TypeError, ET.ParseError) as exc:
                    item["workbook_review"] = str(exc)
                result["chart"].append(item)
            except (ValueError, AttributeError, IndexError, TypeError, NotImplementedError) as exc:
                result["chart"].append(dict(error=str(exc)))
    return result


def target_number(raw):
    if type(raw) is not int or raw < 1:
        raise ValueError("location and object numbers must be one-based integers")
    return raw


def issue(issues, level, reason):
    issues.append(dict(level=level, detail=reason))


def check_citations(items, sources, actual_text, issues):
    result = {}
    if not isinstance(items, list) or not items:
        issue(issues, "partial", "Page has no machine-locatable citations")
        return result
    for c in items:
        try:
            cid = c["id"]
            if not isinstance(cid, str) or not cid.strip() or cid in result:
                raise ValueError("citation id is empty or duplicated")
            src = sources[c["source"]]
            if "error" in src:
                issue(issues, "partial", f"{cid}: material unavailable: {src['error']}")
                continue
            if src["kind"] == "json":
                where, pos = "pointer", c["pointer"]
                if "_by_pointer" not in src:
                    src["_by_pointer"] = {r["pointer"]: r for r in src["records"]}
                rec = src["_by_pointer"][pos]
            else:
                where = {"pdf": "page", "csv": "row", "text": "line"}[src["kind"]]
                pos = target_number(c[where])
                if pos > len(src["records"]):
                    raise ValueError(f"{cid}: source location does not exist")
                rec = src["records"][pos - 1]
            if rec.get("state") == "image_only":
                issue(issues, "partial", f"{cid}: no text layer at physical page {pos}, obtain visual confirmation")
                continue
            quote = c["quote"]
            if not isinstance(quote, str) or not norm(quote):
                raise ValueError(f"{cid}: missing source quotation")
            if not span_present(quote, rec["text"]):
                raise ValueError(f"{cid}: quotation absent from stated {where} {pos}")
            for token in c.get("literals", []):
                present = numbers if decimal(token) is not None else None
                if present:
                    valid = str(token) in present(quote) and str(token) in present(actual_text)
                else:
                    valid = literal(quote, token) and literal(actual_text, token)
                if not valid:
                    raise ValueError(f"{cid}: protected literal {token!r} missing in source excerpt or displayed text")
            result[cid] = (src, rec, quote, dict(source=c["source"], **{where:pos}, quote=quote, sha256=src["sha256"]))
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            issue(issues, "failed", f"Invalid citation: {exc}")
    return result


def source_value(binding, source, record, quote):
    target, unit = str(binding["value"]), str(binding["unit"])
    category = str(binding["category"])
    metric = binding.get("metric")
    if not category or not unit or decimal(target) is None:
        raise ValueError("category, unit and finite value are required")
    if source["kind"] == "json" and "header" in record:
        from structured import selection
        cat, value = selection(record, binding)
        if record["table"] != binding["table_pointer"] or norm(cat) != norm(category) or value != target:
            raise ValueError("JSON table, group or value differs from the original selection")
        if quote != record["text"] or not literal(binding["column"].casefold(), metric.casefold()):
            raise ValueError("Row transcription or metric changed")
        return
    if source["kind"] == "csv":
        header = source["records"][0]["cells"]
        column = binding["column"]
        if header.count(column) != 1 or record["row"] == 1:
            raise ValueError("CSV data row and unique column header required")
        cell = record["cells"][header.index(column)]
        if norm(category) not in [norm(v) for v in record["cells"]] or not literal(quote, category):
            raise ValueError("CSV category absent from the cited data row or excerpt")
        if target not in numbers(quote) or numbers(cell) != [target]:
            raise ValueError("value or precision differs from cited CSV cell/excerpt")
        if not header_unit(column, cell, unit):
            raise ValueError("complete unit differs from bound CSV cell/header")
        if not plain_reading(cell, target, unit):
            raise LookupError("CSV value is qualified or not a single exact quantity")
        if metric and not literal(column.casefold(), metric.casefold()):
            raise ValueError("metric absent from bound CSV header")
        return
    datum = norm(binding.get("datum", quote))
    if not datum or not span_present(datum, quote):
        raise ValueError("datum absent from cited excerpt")
    if not literal(datum, category) or (metric and not literal(datum.casefold(), str(metric).casefold())):
        raise ValueError("group or metric absent from bound statement")
    if not full_unit(datum, unit):
        raise ValueError("complete unit absent from bound statement")
    data = datum.replace(category, "", 1)
    if metric:
        data = re.sub(re.escape(metric), "", data, count=1, flags=re.IGNORECASE)
    values = numbers(data.replace(unit, "", 1))
    if target not in values:
        raise ValueError("signed source value or decimal precision differs")
    if len(values) != 1:
        raise LookupError("statement has multiple numerical quantities; bind a more specific statement or a CSV cell")
    needle = datum.strip(" .;；。")
    clauses = [clause for clause in CLAUSE.split(norm(record["text"])) if span_present(needle, clause)]
    if not clauses:
        raise LookupError("datum crosses source-clause boundaries; group/value assignment needs review")
    def quantities(clause):
        content = re.sub(re.escape(metric), "", clause, flags=re.I) if metric else clause
        return numbers(content.replace(category, "").replace(unit, ""))
    if not any(quantities(clause) == [target] and full_unit(clause, unit) for clause in clauses):
        raise LookupError("another quantity is present in the same source clause; group/value assignment ambiguous")
    enclosing = [s for s in SENTENCE.split(norm(record["text"])) if span_present(needle, s)]
    if not enclosing or any(QUALIFIED.search(s) for s in enclosing):
        raise LookupError("bound, negation, approximation or other qualification needs scientific review")


def statement(text):
    text = norm(text).strip(" \t.。;；")
    return re.sub(r"^(?:synthetic(?: example)?|合成示例)\s*[:：]\s*", "", text, flags=re.I)


def exact_sentences(citations):
    sentences = set()
    for _, record, quote, _ in citations.values():
        # The author cannot obtain a scientific claim by citing only a number
        # or by omitting a negation/condition from the actual source sentence.
        quoted = {statement(s) for s in SENTENCE.split(norm(quote)) if statement(s)}
        original = {statement(s) for s in SENTENCE.split(norm(record["text"])) if statement(s)}
        sentences.update(quoted & original)
    return sentences


def neutral_label(clause, binding):
    # A separately delimited bilingual heading is a label; verify only the
    # entire numeric field. Free scientific prose always needs a full sentence.
    fields = re.split(r"\s+[·|｜]\s+", clause)
    if len(fields) > 2 or (len(fields) == 2 and
                           (not re.fullmatch(r"[\u3400-\u9fff]{1,8}", fields[0]) or QUALIFIED.search(fields[0]))):
        return False
    data = fields[-1]
    label = re.escape(binding["category"]) + r"[\s,:：]+" + re.escape(binding["metric"])
    suffix = r"\s*[:：=]?\s*" + re.escape(binding["literal"]) + r"\s*" + re.escape(binding["unit"])
    # Match words/metric case insensitively but preserve scientific unit case.
    return re.fullmatch("(?i:" + label + ")" + suffix, data) is not None


def narrative_readings(lines, citations, bindings, issues):
    audit = []
    source_statements = exact_sentences(citations)
    for line in lines:
        clean = norm(REFERENCE.sub(" ", line))
        if not numbers(clean):
            continue
        for text in SENTENCE.split(clean):
            clause = statement(text)
            for match in NUMBER.finditer(clause):
                value = match.group()
                exact = clause in source_statements
                tied = sum(neutral_label(clause, b) for b in bindings if b["literal"] == value) == 1
                audit.append(dict(value=value, text=line, support="verbatim" if exact else "neutral_numeric_label" if tied else "review"))
                if not exact and not tied:
                    issue(issues, "partial", f"Unverified displayed number {value!r} in {line!r}")
    return audit


def check_page(plan, slide, sources):
    issues = []
    objects = inventory(slide)
    visible = [*objects["text"], *(cell for table in objects["table"] for row in table for cell in row)]
    for chart in objects["chart"]:
        for label, points in chart.get("values", {}).items():
            visible.extend([label, *(str(v) for v in points), *(str(v) for v in points.values())])
    title = slide.shapes.title
    if plan.get("title") and title is not None and norm(plan["title"]) != norm(title.text):
        issue(issues, "failed", "Plan title differs from actual slide title")
    citations = check_citations(plan.get("citations"), sources, "\n".join(visible), issues)
    expected = set()
    for obj, table in enumerate(objects["table"], 1):
        for row_num, row in enumerate(table, 1):
            for col_num, cell in enumerate(row, 1):
                if numbers(cell):
                    expected.add(("table", obj, row_num, col_num))
    for obj, chart in enumerate(objects["chart"], 1):
        if "error" in chart:
            issue(issues, "partial", f"Chart {obj} needs native inspection: {chart['error']}")
        if "workbook_conflict" in chart:
            issue(issues, "failed", f"Chart {obj}: {chart['workbook_conflict']}")
        if "workbook_review" in chart:
            issue(issues, "partial", f"Chart {obj}: {chart['workbook_review']}")
        for series, points in chart.get("values", {}).items():
            expected.update(("chart", obj, series, cat) for cat, value in points.items() if value is not None)
    bound = set()
    binding_records = []
    for b in plan.get("bindings", []):
        try:
            kind, obj = b["kind"], target_number(b["object"])
            if kind not in {"table", "chart"} or obj > len(objects[kind]):
                raise ValueError("bound native object does not exist")
            actual = objects[kind][obj - 1]
            target, unit, cat = decimal(b["value"]), b["unit"], norm(b["category"])
            if kind == "chart":
                if "error" in actual:
                    raise LookupError("unsupported native chart")
                label = norm(b["series"])
                key = (kind, obj, label, cat)
                native = actual["values"][label][cat]
                if native is None or decimal(native) != target or target is None:
                    raise ValueError("native chart point differs from bound value")
                if not header_unit(label, actual["axis"], unit):
                    raise ValueError("complete unit differs from displayed chart series/value axis")
                header = label
            else:
                row, col = target_number(b["row"]), target_number(b["col"])
                key = (kind, obj, row, col)
                text = actual[row - 1][col - 1]
                if [decimal(t) for t in numbers(text)] != [target] or target is None:
                    raise ValueError("native table cell differs from bound value")
                if not plain_reading(text, str(b["value"]), unit):
                    raise ValueError("native table literal, precision, unit or equality differs from source binding")
                if not any(norm(v) == cat for v in actual[row - 1]):
                    raise ValueError("category absent from bound native table row")
                if not header_unit(actual[0][col - 1], text, unit):
                    raise ValueError("complete unit differs from native table cell/column header")
                header = actual[0][col - 1]
            metric = b.get("metric") or norm(header.replace(unit, "")).strip(" ()[]：:/（）")
            if not metric or not literal(header.casefold(), str(metric).casefold()):
                raise ValueError("metric missing from the native series or column label")
            if key in bound:
                raise ValueError("duplicate binding to one output value")
            if b["citation"] not in citations:
                raise LookupError("source citation unavailable or unverified")
            source, record, quote, _ = citations[b["citation"]]
            if source["kind"] == "json" and "header" in record:
                if norm(header) != norm(b["column"]):
                    raise ValueError("displayed measure differs from selected JSON field")
                if kind == "table" and (norm(actual[0][0]) != norm(b["category_column"])
                                        or norm(actual[row - 1][0]) != cat):
                    raise ValueError("table category or grouping field differs")
            source_value(dict(b, metric=metric), source, record, quote)
            bound.add(key)
            binding_records.append(dict(target=list(key), literal=str(b["value"]), unit=unit,
                                        metric=metric, category=cat, citation=b["citation"]))
        except LookupError as exc:
            if isinstance(exc, (KeyError, IndexError)):
                issue(issues, "failed", f"Binding location or field is missing: {exc}")
            else:
                issue(issues, "partial", f"Binding needs review: {exc}")
        except (TypeError, ValueError, AttributeError) as exc:
            issue(issues, "failed", f"Contradictory or malformed binding: {exc}")
    for key in sorted(expected - bound, key=str):
        issue(issues, "partial", f"Unverified native value at {key}")
    from reason import audit
    allowed = audit(plan, objects, citations, binding_records, issues)
    readings = narrative_readings([line for line in objects["narrative"] if norm(line) not in allowed], citations, binding_records, issues)
    levels = {record["level"] for record in issues}
    status = "failed" if "failed" in levels else "partial" if levels else "verified"
    return dict(status=status, citations={k: v[3] for k, v in citations.items()}, bindings=binding_records,
                narrative_numbers=readings,
                expected_numeric_objects=len(expected), verified_numeric_objects=len(bound), issues=issues)


def check(index_path, plan_path, deck_path, report_path):
    report = dict(deck_sha256=None, issues=[], pages=[], status="failed",
                  scope="source spans and declared native values; interpretation, image panels and notes require review")
    try:
        from pptx import Presentation
        report["deck_sha256"] = sha(deck_path)
        manifest = json.loads(Path(index_path).read_text("utf-8"))["sources"]
        plan = json.loads(Path(plan_path).read_text("utf-8"))
        report["plan_sha256"] = sha(plan_path)
        sources = {}
        for sid, item in manifest.items():
            src = read_source(item["path"])
            if src["sha256"] is None:
                issue(report["issues"], "partial", f"{sid}: original material is unavailable")
            elif src["sha256"] != item["sha256"]:
                issue(report["issues"], "failed", f"{sid}: source hash changed since indexing")
                src["error"] = "hash changed"
            sources[sid] = src
        deck = Presentation(deck_path)
        if len(deck.slides) != len(plan["slides"]) or not len(deck.slides):
            issue(report["issues"], "failed", "Page count differs from plan or is zero")
        for i, (page, slide) in enumerate(zip(plan["slides"], deck.slides), 1):
            result = check_page(page, slide, sources)
            report["pages"].append(dict(page=i, **result))
            report["issues"].extend(dict(page=i, **v) for v in result["issues"])
    except Exception as exc:
        issue(report["issues"], "failed", f"{type(exc).__name__}: {exc}")
    levels = {v["level"] for v in report["issues"]}
    report["status"] = "failed" if "failed" in levels else "partial" if levels else "verified"
    write(report_path, report)
    print(json.dumps(dict(status=report["status"], pages=len(report["pages"]), issues=len(report["issues"]))))
    return {"verified": 0, "partial": 1, "failed": 2}[report["status"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    idx = commands.add_parser("index")
    idx.add_argument("index")
    idx.add_argument("sources", nargs="+")
    q = commands.add_parser("search")
    q.add_argument("index")
    q.add_argument("query")
    q.add_argument("--limit", type=int, default=5)
    c = commands.add_parser("crop")
    c.add_argument("index")
    c.add_argument("source")
    c.add_argument("page", type=int)
    c.add_argument("box", type=float, nargs=4)
    c.add_argument("png")
    v = commands.add_parser("check")
    for key in ("index", "plan", "deck", "report"):
        v.add_argument(key)
    args = parser.parse_args()
    if args.command == "index":
        return index(args.index, args.sources)
    if args.command == "check":
        return check(args.index, args.plan, args.deck, args.report)
    if args.command == "search":
        return search(args.index, args.query, args.limit)
    return crop(args.index, args.source, args.page, args.box, args.png)


if __name__ == "__main__":
    sys.exit(main())
