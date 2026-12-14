"""Read supplied sources, map displayed PDF coordinates and bind claims to exact quotations."""
import re
import hashlib
import json

import ground
from ground import input_path, save_atomic as save


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def unique(root, case, fields, fallback):
    for field in fields:
        if case.get(field) and isinstance(case[field], str):
            return input_path(root, case[field]).relative_to(root).as_posix()
    return fallback if (root / fallback).is_file() else None


def inventory(root, work, case, show):
    from inspect_template import inspect_with_pptx
    from pptx import Presentation
    import fitz

    report = {"case": case, "files": {}, "documents": [], "decks": []}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        name = path.relative_to(root).as_posix()
        ext = path.suffix.lower()
        report["files"][name] = path.stat().st_size
        try:
            if ext == ".pptx":
                desc = inspect_with_pptx(path)
                desc["file"] = name
                for s, entry in zip(Presentation(path).slides, desc["existing_slides"]):
                    entry.update(
                        slide_id=s.slide_id,
                        objects=[
                            {
                                "id": o.shape_id,
                                "name": o.name,
                                "runs": [r.text for p in o.text_frame.paragraphs for r in p.runs]
                                if o.has_text_frame
                                else [],
                                "table": [[c.text for c in r.cells] for r in o.table.rows]
                                if o.has_table
                                else [],
                            }
                            for o in s.shapes
                        ],
                        notes=s.notes_slide.notes_text_frame.text
                        if s.has_notes_slide and s.notes_slide.notes_text_frame
                        else "",
                    )
                report["decks"].append(desc)
            elif ext in {".txt", ".md", ".pdf"} and path.name != "task.md":
                idx = len(report["documents"]) + 1
                pages = []
                if ext == ".pdf":
                    with fitz.open(path) as src:
                        if src.needs_pass:
                            raise ValueError("encrypted PDF")
                        for i, p in enumerate(src, 1):
                            chunks = []
                            for b in p.get_text("blocks", sort=True):
                                if b[6] != 0:
                                    continue
                                rect = fitz.Rect(b[:4]) * p.rotation_matrix
                                chunks.append([[round(c, 1) for c in rect], b[4].strip()])
                            rec = {
                                "page": i,
                                "size_pt": [p.rect.width, p.rect.height],
                                "rotation": p.rotation,
                                "blocks": chunks,
                                "text": p.get_text(),
                            }
                            if f"{idx}:{i}" in show:
                                rec["preview"] = f"source-{idx}-{i}.png"
                                p.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).save(
                                    str(work / rec["preview"])
                                )
                            pages.append(rec)
                else:
                    pages = [{"page": i, "text": v[0]} for i, v in enumerate(ground.pages(path), 1)]
                key = f"source-{idx}.json"
                save(work / key, pages)
                report["documents"].append(
                    {
                        "file": name,
                        "id": idx,
                        "index": key,
                        "pages": len(pages),
                        "no_text": [p["page"] for p in pages if not p["text"].strip()],
                    }
                )
        except Exception as e:
            report.setdefault("problems", {})[name] = str(e)
    save(work / "inventory.json", report)
    return {
        "files": len(report["files"]),
        "sources": report["documents"],
        "decks": [[v["file"], len(v["existing_slides"])] for v in report["decks"]],
        "problems": report.get("problems", {}),
    }


def add_source(doc, root, raw, kind):
    path = input_path(root, raw)
    name = path.relative_to(root).as_posix()
    for src in doc["sources"]:
        if src["path"] == name:
            return src["source_id"]
    key = f'P{len(doc["sources"])+1}'
    doc["sources"].append(dict(path=name, type=kind, source_id=key, readable=True, sha256=sha(path)))
    return key


MARK = re.compile(
    r"(?i)(?<![a-z])(?P<type>fig(?:ure)?\.?|图|table|表)\s*(?P<n>[A-Za-z]?\d+[A-Za-z]?)(?!\w)", re.ASCII
)


def tag(text):
    m = MARK.search(text)
    if m:
        return ("figure" if m[1].lower().startswith("fig") or m[1] == "图" else "table", m[2].casefold())


def bind(root, case, plan, doc, work):
    primary = plan.get("paper") or unique(root, case, ["paper_path", "paper"], "paper.pdf")
    records = plan["evidence"]
    if not isinstance(records, dict) or not records:
        raise ValueError("evidence must be a nonempty object keyed by E numbers")
    for key, r in records.items():
        if not re.fullmatch(r"E\d+", key):
            raise ValueError(f"{key}: expected E followed by digits")
        if "depends_on" in r:
            item = dict(
                evidence_id=key,
                kind="inferred",
                depends_on=r["depends_on"],
                claim=r["claim"],
                reasoning=r["reasoning"],
                anchor={"section": "derived"},
            )
            doc["uncertainty"]["inferred"].append(
                {"id": key, "claim": r["claim"], "basis": r["reasoning"]}
            )
        else:
            name = r.get("file", primary)
            sid = add_source(doc, root, name, "paper" if name == primary else "supplement")
            anchor = {
                k: r[k] for k in ("page", "quote", "section", "figure", "table", "panel") if k in r
            }
            if not isinstance(anchor.get("quote"), str) or not anchor["quote"].strip():
                raise ValueError(key + ": supply a verbatim quotation")
            item = dict(
                evidence_id=key,
                kind="reported",
                source_id=sid,
                claim=r.get("claim") or r["quote"],
                anchor=anchor,
            )
        doc["evidence"].append(item)
    issues = ground.verify(doc, root, work)
    if issues:
        raise ValueError(" | ".join(issues[:8]))
    for e in doc["evidence"]:
        a = e["anchor"]
        for k in ("figure", "table"):
            if k in a:
                if (
                    not tag(a[k])
                    or tag(a[k])[0] != k
                    or tag(a[k]) not in [tag(m[0]) for m in MARK.finditer(a["quote"])]
                ):
                    raise ValueError(
                        f'{e["evidence_id"]}: {k} number must occur in the verified caption quote'
                    )
    return {v["evidence_id"]: v for v in doc["evidence"]}


def crop(root, doc, e, figure, dest):
    """Crop a measured display rectangle, rejecting inconsistent or ambiguous captions."""
    import fitz

    a = e["anchor"]
    expected = tag(a["figure"])
    src = next(x for x in doc["sources"] if x["source_id"] == e["source_id"])
    with fitz.open(input_path(root, src["path"])) as pdf:
        page = pdf[a["page"] - 1]
        rect = fitz.Rect(figure["clip"])
        if rect.is_empty or not page.rect.contains(rect) or min(rect.width, rect.height) < 12:
            raise ValueError("clip outside displayed PDF page or too small")
        captions = []
        for b in page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]:
            for line in b.get("lines", []):
                text = "".join(s["text"] for s in line["spans"]).strip()
                if not MARK.match(text) or tag(text)[0] != "figure":
                    continue
                box = fitz.Rect(line["bbox"]) * page.rotation_matrix
                dx = min(box.x1, rect.x1) - max(box.x0, rect.x0)
                if dx < min(rect.width, box.width) * 0.4:
                    continue
                side = figure.get("side", "below")
                if side not in ("above", "below", "inside"):
                    raise ValueError("figure side must be below, above or inside")
                gap = box.y0 - rect.y1 if side == "below" else rect.y0 - box.y1
                if (side == "inside" and rect.contains(box)) or (side != "inside" and -1 <= gap <= 48):
                    captions.append((tag(text), text))
        matches = [t for k, t in captions if k == expected]
        if len(captions) != 1 or len(matches) != 1:
            raise ValueError(f"expected one adjacent {a['figure']} caption, found {captions[:3]}")
        if tag(figure["caption"]) != expected:
            raise ValueError("editable caption must cite the original figure number")
        scale = min(3, 2400 / max(rect.width, rect.height))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False)
        if pix.is_unicolor:
            raise ValueError("empty figure crop")
        pix.save(str(dest))
        return {
            "source": src["path"],
            "page": a["page"],
            "clip_pt": list(rect),
            "caption_line": matches[0],
            "sha256": sha(dest),
            "pixels": [pix.width, pix.height],
        }


def table_values(table, refs, ev):
    rows = table["rows"]
    if (
        not 2 <= len(rows) <= 10
        or not 2 <= len(rows[0]) <= 6
        or any(len(r) != len(rows[0]) for r in rows)
    ):
        raise ValueError(
            "use a rectangular native table of 2–10 rows and 2–6 columns; split long tables"
        )
    if not all(isinstance(c, str) and c.strip() for r in rows for c in r):
        raise ValueError("supply visible cells as exact strings, including units")
    ids = table["row_refs"]
    if len(ids) != len(rows) - 1:
        raise ValueError("supply evidence per data row")
    for row, keys in zip(rows[1:], ids):
        if not keys or not set(keys) <= set(refs):
            raise ValueError("unbound table row")
        quotes = [ground.normalize(ev[x]["anchor"].get("quote", "")) for x in keys]
        for val in row:
            if re.search(r"\d", val) and not ground.locate([(q, q) for q in quotes], val, None)[0]:
                raise ValueError(f"table value {val!r} is not literal in its row evidence {keys}")
    if table.get("unit") and (
        table["unit"] not in " ".join(rows[0])
        or any(not any(table["unit"] in ev[x]["anchor"].get("quote", "") for x in keys) for keys in ids)
    ):
        raise ValueError("unit must occur in the header and each row's cited text")
    return rows
