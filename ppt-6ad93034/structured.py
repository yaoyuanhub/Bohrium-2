"""Read exact scalar spellings and compile reviewed table selections into native objects."""
import json
import math
from decimal import Decimal
from pathlib import Path
import re


def unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Duplicate material key {key!r}")
        data[key] = value
    return data


def invalid(value):
    raise ValueError(f"Not a finite JSON number: {value}")


def child(parent, key):
    return parent + "/" + str(key).replace("~", "~0").replace("/", "~1")


def locations(path):
    value = json.loads(path.read_text("utf-8-sig"), parse_float=str, parse_int=str,
                       object_pairs_hook=unique, parse_constant=invalid)

    def visit(item, route, columns=None, table=None):
        if isinstance(item, list):
            for i, line in enumerate(item):
                pointer = child(route, i)
                if isinstance(line, dict) and line and any(isinstance(v, str) for v in line.values()):
                    keys = list(line) if columns is None else columns
                    if (isinstance(keys, list) and all(isinstance(k, str) for k in keys)
                            and set(keys).issubset(line)):
                        cells = [line[k] if isinstance(line[k], str) else None for k in keys]
                        yield row(pointer, route if table is None else table, keys, cells, len(item))
                elif (isinstance(line, list) and isinstance(columns, list) and len(columns) == len(line)
                      and all(isinstance(k, str) for k in columns)):
                    cells = [v if isinstance(v, str) else None for v in line]
                    yield row(pointer, table, columns, cells, len(item))
                yield from visit(line, pointer)
        elif isinstance(item, dict):
            for key, line in item.items():
                yield from visit(line, child(route, key),
                                 item.get("columns") if key == "rows" else None, route if key == "rows" else None)
        elif isinstance(item, str):
            yield dict(pointer=route, text=item)

    def row(pointer, table, keys, cells, size):
        return dict(pointer=pointer, text=" | ".join(c if c is not None else "" for c in cells),
                    header=keys, cells=cells, table=table, table_size=size)

    return list(visit(value, ""))


def selection(rec, spec):
    from evidence import norm, header_unit, numbers, plain_reading
    header, cells = rec["header"], rec["cells"]
    group, field, unit = (spec[k] for k in ("category_column", "column", "unit"))
    if (not all(isinstance(x, str) and x.strip() for x in (group, field, unit))
            or group == field or header.count(group) != 1 or header.count(field) != 1):
        raise ValueError("Supply two distinct unambiguous column names and a unit")
    cat, num = cells[header.index(group)], cells[header.index(field)]
    if not cat or not norm(cat) or num is None or cat.lstrip().startswith("="):
        raise ValueError("Missing scalar or unsafe spreadsheet category")
    matches = numbers(num)
    if len(matches) != 1 or not plain_reading(num, matches[0], unit) or not header_unit(field, "", unit):
        raise ValueError(f"Ambiguous quantity or unit at {rec['pointer']} / {field}")
    return cat, matches[0]


def resolve(plan, index):
    from evidence import read_source, norm, decimal
    sources = json.loads(Path(index).read_text("utf-8"))["sources"]
    cache = {}

    def material(sid):
        if sid not in cache:
            entry = sources[sid]
            current = read_source(entry["path"])
            if ("error" in current or current["kind"] != "json" or current["sha256"] != entry["sha256"]):
                raise ValueError(f"{sid} missing, changed or invalid JSON. Reinspect the source.")
            cache[sid] = {r["pointer"]: r for r in current["records"]}
        return cache[sid]

    for page in plan["slides"]:
        cites = page.setdefault("citations", [])
        seen = set()
        locators = page.setdefault("evidence", [])
        for c in cites:
            if c["id"] in seen:
                raise ValueError("Repeated citation id")
            seen.add(c["id"])
            if "pointer" in c:
                rec = material(c["source"])[c["pointer"]]
                if "quote" not in c and len(rec["text"]) > 500:
                    raise ValueError("Select a short exact quotation for a long passage")
                c.setdefault("quote", rec["text"])
                locators.append(f"{c['source']}#{c['pointer']}")
        counts = dict(chart=0, table=0)
        for j, visual in enumerate(page.get("visuals", [page["visual"]] if page.get("visual") else []), 1):
            kind = "chart" if visual["type"] in ("bar", "line") else visual["type"]
            if kind in counts:
                counts[kind] += 1
            if "data" not in visual:
                continue
            if kind not in counts or {"rows", "categories", "series"}.intersection(visual):
                raise ValueError("Use one unpopulated chart/table per selection")
            spec = visual.pop("data")
            sid, path = spec["source"], spec["pointer"]
            data = [r for r in material(sid).values() if "header" in r and r["table"] == path]
            if not data or len(data) != data[0]["table_size"]:
                raise ValueError(f"Missing or malformed rows for {sid}#{path}")
            field, unit, group = (spec[k] for k in ("column", "unit", "category"))
            metric = re.sub(r"\s*[\[(（][^()\[\]（）]+[\])）]\s*$", "", field).strip()
            if not metric or field.lstrip().startswith("="):
                raise ValueError("Use a meaningful metric with a safe native series name")
            bind = dict(kind=kind, object=counts[kind], column=field, category_column=group,
                        metric=metric, unit=unit, table_pointer=path)
            labels, values, literals = [], [], []
            for i, r in enumerate(data):
                cat, value = selection(r, bind)
                if norm(cat) in labels:
                    raise ValueError("Duplicate category. Resolve replicate identity before plotting.")
                labels.append(norm(cat))
                literals.append(value)
                cid = f"v{j}r{i+1}"
                if cid in seen:
                    raise ValueError(f"Citation id {cid} reserved by data selection")
                seen.add(cid)
                cites.append(dict(id=cid, source=sid, pointer=r["pointer"], quote=r["text"]))
                where = dict(series=field) if kind == "chart" else dict(row=i+2, col=2)
                page.setdefault("bindings", []).append(dict(bind, category=cat, value=value, citation=cid, **where))
                if kind == "chart":
                    number = decimal(value)
                    if (number is None or not math.isfinite(float(number))
                            or Decimal(str(float(number))) != number or len(number.normalize().as_tuple().digits) > 15):
                        raise ValueError("Chart cannot retain these digits. Use a table.")
                    values.append(float(number))
            locators.append(f"{sid}#{path} / {group}, {field}")
            if kind == "chart":
                places = {-decimal(t).as_tuple().exponent for t in literals}
                fmt = "General"
                if len(places) == 1 and 0 < next(iter(places)) <= 10:
                    fmt = "0." + "0" * places.pop()
                visual.update(categories=labels, series=[dict(name=field, values=values, number_format=fmt)])
                if len(values) <= 6 and len({decimal(t).as_tuple().exponent for t in literals}) == 1:
                    visual.setdefault("value_labels", fmt)
                visual.setdefault("caption", field)
            else:
                visual["rows"] = [[group, field]] + [list(pair) for pair in zip(labels, literals)]
    return plan
