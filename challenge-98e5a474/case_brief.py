"""Inventory the case and locate literal evidence in source PDFs."""

import argparse
import re
from itertools import groupby
from pathlib import Path

from _common import read_json, write_json


def pointer_entries(value, location=""):
    if isinstance(value, (list, dict)) and value:
        entries = value.items() if isinstance(value, dict) else enumerate(value)
        for key, entry in entries:
            encoded = str(key).replace("~", "~0").replace("/", "~1")
            yield from pointer_entries(entry, f"{location}/{encoded}")
    else:
        yield location, value


def literal_pattern(term):
    body = re.escape(" ".join(term.split()))
    if re.match(r"[A-Za-z0-9]", term):
        body = r"(?<![A-Za-z0-9])" + body
    if re.search(r"[A-Za-z0-9]$", term):
        body += r"(?![A-Za-z0-9])"
    return re.compile(body, re.IGNORECASE)


def find_in_pdf(path, terms):
    import fitz

    counts = {term: {"total": 0, "hits": []} for term in terms}
    compiled = [(term, literal_pattern(term)) for term in terms]
    no_text = []
    with fitz.open(path) as document:
        if document.needs_pass:
            return {"issue": "password_required"}
        for page in document:
            words = page.get_text("words")
            if not words:
                no_text.append(page.number + 1)
            for _, members in groupby(words, key=lambda word: word[5]):
                offsets = []
                pieces = []
                offset = 0
                for word in members:
                    piece = word[4]
                    offsets.append((offset, offset + len(piece), word[:4]))
                    pieces.append(piece)
                    offset += len(piece) + 1
                phrase = " ".join(pieces)
                for term, pattern in compiled:
                    counter = counts[term]
                    for match in pattern.finditer(phrase):
                        counter["total"] += 1
                        if len(counter["hits"]) >= 12:
                            continue
                        start, stop = match.span()
                        bounds = fitz.Rect()
                        for left, right, coords in offsets:
                            if right > start and left < stop:
                                bounds.include_rect(fitz.Rect(coords))
                        display_box = bounds * page.rotation_matrix
                        counter["hits"].append({
                            "page": page.number + 1,
                            "box_display_pt": [round(v, 2) for v in display_box],
                            "context": phrase[max(0, start - 100):stop + 160],
                        })
        return {"pages": len(document), "pages_without_text": no_text, "matches": counts}


def inventory(root, terms):
    case = read_json(root / "case.json")
    result = {"case_id": case["case_id"], "output_contract": case["output_contract"],
              "workorder": [], "files": []}
    if terms:
        result["pdf_sources"] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        result["files"].append({"path": relative, "bytes": path.stat().st_size})
        suffix = path.suffix.casefold()
        if suffix == ".json" and "workorder" in path.name.casefold():
            for key, value in pointer_entries(read_json(path)):
                result["workorder"].append({"file": relative, "pointer": key, "value": value})
        if terms and suffix == ".pdf":
            try:
                result["pdf_sources"][relative] = find_in_pdf(path, terms)
            except (ImportError, OSError, RuntimeError, ValueError) as error:
                result["pdf_sources"][relative] = {
                    "issue": str(error), "next": "Inspect original page with Poppler or OCR.",
                }
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--find", action="append", default=[])
    options = cli.parse_args()
    terms = list(dict.fromkeys(term.strip() for term in options.find))
    if "" in terms:
        cli.error("--find needs a nonempty phrase")
    write_json(options.out, inventory(options.input, terms))


if __name__ == "__main__":
    main()
