"""Shared file formats. All paths are supplied by the caller."""
import json
import os
import tempfile
from pathlib import Path

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def write(path, obj):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write((json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())
    os.replace(stream.name, path)

def say(**values):
    print(json.dumps(values, ensure_ascii=False))

def short(exc):
    return type(exc).__name__ + ": " + str(exc)[:240]

def words(value):
    return str(value.get("text","")) if isinstance(value,dict) else str(value)

def geometry(shape):
    def inch(key):
        try:
            return round(getattr(shape,key)/914400,2)
        except (AttributeError, TypeError, ValueError):
            return None
    return dict(zip(("x","y","w","h"), map(inch,("left","top","width","height"))))

def slot_type(shape):
    ph = shape._element.xpath("./*/p:nvPr/p:ph")
    return ph[0].get("type","body") if ph else None

def evidence(path):
    rows=[]
    if path and Path(path).is_file():
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            try:
                entry=json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry,dict):
                raise TypeError("evidence row must be an object")
            rows.append(entry)
    return rows
