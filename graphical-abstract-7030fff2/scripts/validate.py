from common import *
from decimal import Decimal


def evidence(o):
    v = o.get("source_ref")
    return bool(
        v.strip()
        if isinstance(v, str)
        else any(v.values())
        if isinstance(v, dict)
        else isinstance(v, list) and v
    )


def validate(a):
    d = js(a.spec)
    p, n, e, b = lists(d)
    errors = []
    warnings = []
    sync = {}
    legend = d.get("legend") or []
    if "nodes" not in d and "entities" not in d:
        errors.append("supply nodes, even if empty for bar-only input")
    if not isinstance(n, list):
        errors.append("nodes must be list")
        n = []
    if not (n or b):
        errors.append("no nodes or bars")

    def ids(arr, key):
        result = set()
        for x in arr:
            i = x.get("id")
            if not isinstance(i, str) or not i.strip() or i in result:
                errors.append(f"{key} invalid/duplicate id {i}")
            result.add(i)
        return result

    pp = ids(p, "panel")
    nn = ids(n, "node")
    ids(e, "edge")
    for x in n:
        t = str(x.get("label") or "").strip()
        if not t:
            errors.append("missing label " + str(x.get("id")))
        if pp and owner(x) and owner(x) not in pp:
            errors.append("unknown panel " + str(x.get("id")))
    for x in e:
        if not all(x.get(k) in nn | pp for k in ("source", "target")):
            errors.append("broken edge " + str(x.get("id")))
    for x in b:
        if (
            not x.get("items")
            or x.get("panel") not in pp
            or any(
                num(i.get("value")) is None or isinstance(i.get("value"), str)
                for i in x.get("items", [])
            )
        ):
            errors.append("bad bars " + str(x.get("id")))
    roles = [x.get("role") for x in p]
    layout = d.get("layout", "four_stage")
    density = round(len(e) / max(1, len(n)), 2)
    if not d.get("title"):
        warnings.append("missing title")
    if layout == "four_stage":
        for k in ["problem", "method", "results", "conclusion"]:
            if k not in roles and not (k == "method" and "mechanism" in roles):
                warnings.append("missing role " + k)
    unresolved = {x.get("element_id") for x in d.get("uncertainties", [])}
    for x in n:
        if len(str(x.get("label", "")).strip()) > 48:
            warnings.append("long label " + str(x.get("id")))
    for x in e:
        if rel(x) not in relations:
            warnings.append("unknown relation " + str(x["id"]))
        if rel(x) == "unconfirmed" and x["id"] not in unresolved:
            warnings.append("unregistered " + str(x["id"]))
    for x in n + e + b:
        if not evidence(x) and x.get("id") not in unresolved:
            warnings.append("missing source " + str(x.get("id")))
    if (e or b) and not legend:
        warnings.append("no legend")
    crowded = len(n) > 22 or density > 2.2
    if crowded:
        warnings.append("crowded")
    cover = lambda a: round(sum(map(evidence, a)) / max(1, len(a)), 4)
    metrics = dict(
        layout=layout,
        roles=roles,
        panels=len(p),
        nodes=len(n),
        edges=len(e),
        bar_groups=len(b),
        density=density,
        crowded=crowded,
        node_coverage=cover(n),
        edge_coverage=cover(e),
        scale_bar=bool(d.get("scale_bar")),
    )
    if a.source_data and a.category_col:
        try:
            if P(a.source_data).suffix.lower() not in (".csv", ".tsv", ".json"):
                raise ValueError("convert to CSV before checking")
            cols, rows, _ = table(a.source_data, wrapped=True)
            cats = []
            values = {}
            for r in rows:
                k = str(r.get(a.category_col) if r.get(a.category_col) != None else "").strip()
                if not k:
                    continue
                cats.append(k)
                v = num(r.get(a.value_col))
                if a.value_col and v != None:
                    values[k] = v
            if not cats:
                errors.append("category column empty or absent")
            items = [j for x in b for j in x.get("items", [])]
            labels = [
                x.get("data_category") or x.get("label")
                for x in legend
                if x.get("kind") in ("node", "series", "bar", "category")
            ]
            fig = uniq(
                str(v).strip()
                for v in (labels or [x.get("label") for x in items])
                if v and str(v).strip()
            )
            cats = uniq(cats)
            bad = []
            for j in items:
                k = str(j.get("label")).strip()
                v = num(j.get("value"))
                if (
                    k in values
                    and v != None
                    and abs(Decimal(str(v)) - Decimal(str(values[k])))
                    > max(Decimal(".001"), Decimal(".01") * abs(Decimal(str(values[k]))))
                ):
                    bad.append([k, v, values[k]])
            sync = dict(
                source_categories=cats,
                figure_categories=fig,
                missing_in_figure=[v for v in cats if v not in fig],
                extra_in_figure=[v for v in fig if v not in cats],
                value_col_checked=a.value_col if values else None,
                value_mismatches=bad,
            )
            for k in ("missing_in_figure", "extra_in_figure", "value_mismatches"):
                if sync[k]:
                    errors.append(k)
        except Exception as ex:
            errors.append(str(ex))
    extra = {}
    if isinstance(d.get("nodes", []), list):
        import encoding

        enc = encoding.check(d)
        extra["encoding"] = enc
        errors.extend(enc["hard_errors"])
        warnings.extend(enc["issues"])
    status = "FAIL" if errors else "PASS_WITH_WARNINGS" if warnings else "PASS"
    return report(
        a,
        dict(
            status=status,
            errors=errors,
            warnings=warnings,
            metrics=metrics,
            data_legend_sync=sync,
            **extra,
        ),
        1 if errors else 2 if warnings and a.strict else 0,
    )
