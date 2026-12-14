"""Inventory and revise an existing PPTX without reserializing unrelated package parts."""
import argparse
from copy import copy
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import unquote
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree


NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}


def tag(prefix, local):
    return "{%s}%s" % (NS[prefix], local)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def enc(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def one(items, description):
    if len(items) != 1:
        raise ValueError(f"{description}: expected exactly one match, found {len(items)}")
    return items[0]


def by_index(seq, value, description, start=0):
    if type(value) is not int or not start <= value < len(seq) + start:
        raise ValueError(f"{description} index out of range: {value!r}")
    return seq[value - start]


def x(node, expr):
    return node.xpath(expr, namespaces=NS)


def relname(owner):
    folder, name = posixpath.split(owner)
    return posixpath.join(folder, "_rels", name + ".rels")


def target(owner, rel):
    if rel.get("TargetMode") == "External":
        raise ValueError("Expected an internal package relationship")
    value = unquote(rel.attrib["Target"])
    return posixpath.normpath(posixpath.join(posixpath.dirname(owner), value)).lstrip("/")


def objects(tree):
    for node in x(tree, "./p:cSld/p:spTree/descendant::*[p:nvSpPr or p:nvPicPr or "
                        "p:nvGraphicFramePr or p:nvCxnSpPr or p:nvGrpSpPr]"):
        props = one(x(node, "./*/p:cNvPr"), "shape metadata")
        yield props.attrib["id"], props.get("name", ""), node


def paragraphs(node):
    return x(node, "./p:txBody/a:p | ./a:txBody/a:p")


def read_text(para):
    text = []
    for item in para:
        if item.tag == tag("a", "br"):
            text.append("\n")
        elif item.tag in (tag("a", "r"), tag("a", "fld")):
            text.append("".join(x(item, "./a:t/text()")))
    return "".join(text)


def notes_body(tree):
    return one(x(tree, "./p:cSld/p:spTree/p:sp[p:nvSpPr/p:nvPr/p:ph[@type='body']]"), "speaker notes body")


def table_grid(shape):
    return [x(row, "./a:tc") for row in x(shape, "./a:graphic/a:graphicData/a:tbl/a:tr")]


class Package:
    def __init__(self, archive, source):
        self.archive = archive
        self.source = source
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate ZIP entries make the deck ambiguous")
        self.names = set(names)
        self.modified = {}
        entry = one(self.rels("", "officeDocument"), "presentation relationship")
        self.presentation = target("", entry)
        relations = {item.get("Id"): item for item in self.rels(self.presentation, "slide")}
        slide_list = self.xml(self.presentation).find("p:sldIdLst", NS)
        self.pages = [target(self.presentation, relations[s.attrib[tag("r", "id")]])
                      for s in x(slide_list, "./p:sldId")] if slide_list is not None else []
        if len(self.pages) != len(set(self.pages)):
            raise ValueError("Duplicate presentation slide parts are unsupported")
        self.notes_factory = None

    def read(self, name):
        return self.modified[name] if name in self.modified else self.archive.read(name)

    def xml(self, name):
        return etree.fromstring(self.read(name), parser=etree.XMLParser(resolve_entities=False, no_network=True))

    def put_xml(self, name, node):
        self.modified[name] = etree.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)

    def rels(self, owner, kind):
        key = relname(owner)
        if key not in self.names and key not in self.modified:
            return []
        return [entry for entry in self.xml(key) if entry.get("Type") == NS["r"] + "/" + kind]

    def notes(self, slide):
        links = self.rels(slide, "notesSlide")
        return target(slide, one(links, "notes relationship")) if links else None

    def make_notes(self, slide):
        # Ask the installed native slide library to construct only the missing parts.
        # Do not save its representation of the complete package.
        from pptx import Presentation
        if self.notes_factory is None:
            self.notes_factory = Presentation(io.BytesIO(self.source)).part.package
        factory = self.notes_factory
        original_parts = {str(p.partname).lstrip("/"): p for p in factory.iter_parts()}
        slide_part = original_parts[slide]
        existing_links = {p: set(obj.rels.keys()) for p, obj in
                          ((slide, slide_part), (self.presentation, factory.presentation_part))}
        notes = slide_part.notes_slide
        if notes.notes_text_frame is None:
            raise ValueError("Native notes master has no body placeholder; use a native editor")
        content = self.xml("[Content_Types].xml")
        for part in factory.iter_parts():
            name = str(part.partname).lstrip("/")
            if name in original_parts:
                continue
            if name in self.names or name in self.modified or relname(name) in self.names:
                raise ValueError(f"Cannot create new notes without colliding with {name}")
            self.modified[name] = part.blob
            if part.rels:
                self.modified[relname(name)] = part.rels.xml
            existing = x(content, "./ct:Override")
            if any(n.get("PartName") == "/" + name for n in existing):
                raise ValueError(f"Unexpected pre-existing content type for {name}")
            etree.SubElement(content, tag("ct", "Override"), PartName="/" + name, ContentType=part.content_type)
        self.put_xml("[Content_Types].xml", content)
        for owner, ids in existing_links.items():
            obj = original_parts[owner]
            for rel in obj.rels.values():
                if rel.rId in ids:
                    continue
                path = relname(owner)
                current = self.xml(path)
                if any(n.get("Id") == rel.rId for n in current):
                    raise ValueError(f"New relationship collides in {path}")
                etree.SubElement(current, tag("pr", "Relationship"), Id=rel.rId,
                                 Type=rel.reltype, Target=rel.target_ref)
                self.put_xml(path, current)
                if owner == self.presentation:
                    doc = self.xml(owner)
                    group = doc.find("p:notesMasterIdLst", NS)
                    if group is None:
                        group = etree.Element(tag("p", "notesMasterIdLst"))
                        master = doc.find("p:sldMasterIdLst", NS)
                        doc.insert(0 if master is None else doc.index(master) + 1, group)
                    etree.SubElement(group, tag("p", "notesMasterId")).set(tag("r", "id"), rel.rId)
                    self.put_xml(owner, doc)
        return str(notes.part.partname).lstrip("/")

    def inventory(self):
        pages = []
        for i, part in enumerate(self.pages, 1):
            shapes = []
            for shape_id, label, obj in objects(self.xml(part)):
                info = dict(shape_id=int(shape_id), name=label, kind=etree.QName(obj).localname)
                info["paragraphs"] = [read_text(p) for p in paragraphs(obj)]
                rows = table_grid(obj)
                if rows:
                    info["cells"] = [[[read_text(p) for p in paragraphs(cell)] for cell in row] for row in rows]
                shapes.append(info)
            notes = self.notes(part)
            speaker = None
            if notes:
                bodies = x(self.xml(notes), "./p:cSld/p:spTree/p:sp[p:nvSpPr/p:nvPr/p:ph[@type='body']]")
                if len(bodies) == 1:
                    speaker = [read_text(p) for p in paragraphs(bodies[0])]
            pages.append(dict(page=i, part=part, sha256=sha(self.read(part)), objects=shapes,
                              notes_part=notes, notes=speaker))
        return dict(source_sha256=sha(self.source), pages=pages)


def replace_text(para, expected, new_text):
    if not isinstance(expected, str) or not isinstance(new_text, str):
        raise ValueError("expect and text must be strings")
    if read_text(para) != expected:
        raise ValueError("Paragraph differs from expect; inspect the current deck")
    allowed = {tag("a", name) for name in ("pPr", "endParaRPr", "r")}
    if any(child.tag not in allowed for child in para):
        raise ValueError("Paragraph has fields, breaks or native objects; use a native editor")
    if "\n" in new_text or "\r" in new_text:
        raise ValueError("Use one paragraph per operation")
    if expected == new_text:
        return
    runs = [one(x(r, "./a:t"), "run text") for r in x(para, "./a:r")]
    if not runs:
        run = etree.Element(tag("a", "r"))
        end = para.find("a:endParaRPr", NS)
        para.insert(len(para) if end is None else para.index(end), run)
        etree.SubElement(run, tag("a", "t")).text = new_text
        return
    left = 0
    limit = min(len(expected), len(new_text))
    while left < limit and expected[left] == new_text[left]:
        left += 1
    right = 0
    while right < limit - left and expected[-right - 1] == new_text[-right - 1]:
        right += 1
    end_old, end_new = len(expected) - right, len(new_text) - right
    position, inserted = 0, False
    for index, run in enumerate(runs):
        original = run.text or ""
        end = position + len(original)
        prefix = original[:max(0, left - position)]
        suffix = original[max(0, end_old - position):]
        change = ""
        if not inserted and (left < end or index == len(runs) - 1):
            change, inserted = new_text[left:end_new], True
        run.text = prefix + change + suffix
        position = end


def mutate(pkg, op, order):
    kind = op["op"]
    if not isinstance(op.get("reason"), str) or not op["reason"].strip():
        raise ValueError("Each operation needs a non-empty reason")
    if kind == "reorder":
        new = op["order"]
        if not isinstance(new, list) or any(type(i) is not int for i in new) or sorted(new) != sorted(order):
            raise ValueError("order must be a full permutation of the original page numbers")
        doc = pkg.xml(pkg.presentation)
        group = doc.find("p:sldIdLst", NS)
        elements = dict(zip(order, x(group, "./p:sldId")))
        for node in elements.values():
            group.remove(node)
        for i, idx in enumerate(new):
            group.insert(i, elements[idx])
        pkg.put_xml(pkg.presentation, doc)
        before = order[:]
        order[:] = new
        return dict(op=kind, reason=op["reason"], before=before, after=new, part=pkg.presentation)
    if kind not in ("text", "cell", "notes"):
        raise ValueError(f"Unsupported operation: {kind}")
    part = by_index(pkg.pages, op["page"], "page", 1)
    if kind == "notes":
        note = pkg.notes(part)
        if note and any(pkg.notes(other) == note for other in pkg.pages if other != part):
            raise ValueError("Shared notes part: this edit would also change another slide")
        part = note or pkg.make_notes(part)
        doc = pkg.xml(part)
        owner = notes_body(doc)
    else:
        doc = pkg.xml(part)
        if type(op["shape_id"]) is not int:
            raise ValueError("shape_id must be an integer from inventory")
        shape = one([node for ident, _, node in objects(doc) if ident == str(op["shape_id"])], "shape_id")
        owner = shape
        if kind == "cell":
            row = by_index(table_grid(shape), op["row"], "row")
            owner = by_index(row, op["column"], "column")
            if any(owner.get(attr) in ("true", "1") for attr in ("hMerge", "vMerge")):
                raise ValueError("Select the origin of a merged table cell")
    items = paragraphs(owner)
    idx = op["paragraph"]
    if kind == "notes" and type(idx) is int and idx == len(items) and op["expect"] == "":
        para = etree.SubElement(owner.find("p:txBody", NS), tag("a", "p"))
    else:
        para = by_index(items, idx, "paragraph")
    replace_text(para, op["expect"], op["text"])
    if read_text(para) != op["text"]:
        raise ValueError("Edited paragraph failed readback")
    pkg.put_xml(part, doc)
    return dict(**op, part=part)


def edit(source_path, patch_path, output):
    output = Path(output)
    report_path = Path(str(output) + ".diff.json")
    if output.resolve() == Path(source_path).resolve():
        raise ValueError("Write a new version and keep the source")
    if output.exists() or report_path.exists():
        raise ValueError("Destination version already exists; choose a fresh path")
    source = Path(source_path).read_bytes()
    patch_raw = Path(patch_path).read_bytes()
    patch = json.loads(patch_raw)
    if patch["source_sha256"] != sha(source):
        raise ValueError("source_sha256 does not match the original deck")
    if not isinstance(patch.get("ops"), list) or not patch["ops"]:
        raise ValueError("ops must be a nonempty array")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(io.BytesIO(source)) as archive:
        pkg = Package(archive, source)
        if any(name.lower().startswith("_xmlsignatures/") for name in pkg.names):
            raise ValueError("Use a signature-aware editor for a digitally signed deck")
        before_notes = {p: pkg.notes(p) for p in pkg.pages}
        order = list(range(1, len(pkg.pages) + 1))
        from precision import patch as precise
        changes = [precise(pkg, op,Path(patch_path).resolve().parent) if op['op'] in ('point','image')
                   else mutate(pkg,op,order) for op in patch["ops"]]
        # Publish only complete staged files, under one exclusive version lock.
        staged = []
        try:
            for _ in range(2):
                with NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
                    staged.append(Path(tmp.name))
            with ZipFile(staged[0], "w", compression=ZIP_DEFLATED) as out:
                out.comment = archive.comment
                for item in archive.infolist():
                    out.writestr(copy(item), pkg.read(item.filename))
                for name in sorted(set(pkg.modified) - pkg.names):
                    out.writestr(name, pkg.modified[name])
            from precision import validate
            validate(staged[0],changes,order)
            members = {}
            with ZipFile(staged[0]) as result:
                for name in result.namelist():
                    old = sha(archive.read(name)) if name in pkg.names else None
                    new = sha(result.read(name))
                    if name not in pkg.modified and old != new:
                        raise RuntimeError("A protected part changed: " + name)
                    members[name] = dict(before=old, after=new)
                child = Package(result, b"")
                if child.pages != [pkg.pages[i - 1] for i in order]:
                    raise RuntimeError("Slide order readback failed")
            page_diff = [dict(source_page=i, output_page=order.index(i) + 1, part=p,
                              before=members[p]["before"], after=members[p]["after"],
                              source_notes_part=before_notes[p], output_notes_part=pkg.notes(p))
                         for i, p in enumerate(pkg.pages, 1)]
            report = dict(source_sha256=sha(source), output_sha256=sha(staged[0].read_bytes()),
                          patch_sha256=sha(patch_raw), operations=changes, pages=page_diff,
                          changed_parts=[p for p, h in members.items() if h["before"] != h["after"]],
                          part_hashes=members)
            staged[1].write_bytes(enc(report))
            lock = Path(str(output) + ".publish.lock")
            with lock.open("xb"):
                pass
            try:
                if output.exists() or report_path.exists():
                    raise ValueError("Destination version already exists; choose a fresh path")
                staged[1].replace(report_path)
                try:
                    staged[0].replace(output)
                except BaseException:
                    report_path.unlink()
                    raise
            finally:
                lock.unlink()
        finally:
            for name in staged:
                name.unlink(missing_ok=True)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    inventory = modes.add_parser("inventory")
    inventory.add_argument("source")
    inventory.add_argument("target")
    apply = modes.add_parser("apply")
    apply.add_argument("source")
    apply.add_argument("patch")
    apply.add_argument("target")
    args = cli.parse_args()
    if args.mode == "inventory":
        dest = Path(args.target)
        if dest.resolve() == Path(args.source).resolve():
            raise ValueError("Inventory cannot replace the source")
        source = Path(args.source).read_bytes()
        with ZipFile(io.BytesIO(source)) as archive:
            info = Package(archive, source).inventory()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(enc(info))
        print(json.dumps(dict(pages=len(info["pages"]), source_sha256=info["source_sha256"])))
    else:
        report = edit(args.source, args.patch, args.target)
        print(json.dumps(dict(output=args.target, changed_parts=report["changed_parts"])))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps(dict(status="blocked", error=str(error)), ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
