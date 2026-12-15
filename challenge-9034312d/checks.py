"""Optional checks for documented port roles and targeted SVG edits."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from hashlib import sha256


def conflicts(edges):
    notes = []
    for i, e in enumerate(edges, 1):
        if e.get("kind") not in ("transport", "material"):
            continue
        for key, role in (("source_role", "inlet"), ("target_role", "outlet")):
            if e.get(key) == role:
                notes.append(dict(edge=i, reason=f"{key} is {role}: verify flow at source",
                                  source=e.get("source")))
    return notes


def compare(before, after, changes):
    # Compare the complete ordered XML tree, including objects without IDs.
    def load(path):
        raw = path.read_bytes()
        if b"<!ENTITY" in raw or b"\x00" in raw:
            raise ValueError("Use plain UTF-8 SVG without entity declarations")
        root = ET.fromstring(raw.decode("utf-8-sig"))
        if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg"):
            raise ValueError("Expected SVG")
        by_id = {}
        for el in root.iter():
            uid = el.get("id")
            if uid is not None:
                if uid in by_id:
                    raise ValueError(f"Duplicate id {uid}")
                by_id[uid] = el
        return root, by_id, sha256(raw).hexdigest()

    root, ids, old = load(before)
    current, _, new = load(after)
    if not changes:
        raise ValueError("Empty change list")
    seen = set()
    for item in changes:
        uid, field = item["id"], item["field"]
        el = ids[uid]
        if (uid,field) in seen or field == "id" or not item.get("source"):
            raise ValueError("Ambiguous scope or missing locator")
        seen.add((uid,field))
        if field == "#text":
            if len(el) or el.tag.split("}")[-1] not in ("text","tspan"):
                raise ValueError("Select a leaf text or tspan")
            value = el.text
        else:
            value = el.attrib[field]
        if value != item["before"] or value == item["after"] or not isinstance(item["after"],str):
            raise ValueError(f"Unexpected prior value or invalid change on {uid}")
        if field == "#text":
            el.text = item["after"] or None
        else:
            el.set(field,item["after"])
    issues = []
    def walk(a,b,path):
        here = a.get("id") or path
        if (a.tag,a.attrib,a.text,a.tail,len(a)) != (b.tag,b.attrib,b.text,b.tail,len(b)):
            issues.append(here)
        for i,(left,right) in enumerate(zip(a,b)):
            walk(left,right,f"{here}/{i}")
    walk(root,current,"svg")
    return dict(before_sha256=old,after_sha256=new,changes=changes,unexpected=issues)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode",required=True)
    modes.add_parser("ports").add_argument("model",type=Path)
    edit = modes.add_parser("edit")
    for name in ("before","after","plan"):
        edit.add_argument(name,type=Path)
    a = p.parse_args()
    if a.mode == "ports":
        entries = json.loads(a.model.read_bytes())["edges"]
        if not isinstance(entries,list):
            raise ValueError("Expected edges array")
        print(json.dumps(dict(review=conflicts(entries)),ensure_ascii=False))
    else:
        report = compare(a.before,a.after,json.loads(a.plan.read_bytes()))
        print(json.dumps(report,ensure_ascii=False))
        raise SystemExit(int(bool(report["unexpected"])))
