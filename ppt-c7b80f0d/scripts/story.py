"""The agent decides what the paper shows. This file enforces the page budget and provenance."""
import math
import re
from paper import bind, tag
from ground import locate, normalize
from publish import tight
from validate_result import ALLOWED_ROLE, UNCERTAINTY_KEYS


def blank(case):
    return {
        "case_id": case["case_id"],
        "status": "partial",
        "status_reason": "Source and delivery review pending",
        "sources": [],
        "evidence": [],
        "change_record": [],
        "result": {
            "task_type": "paper_to_ppt",
            "slides": [],
            "deck_file": "",
            "notes_file": "",
            "render_file": "",
            "narrative_outline": {},
        },
        "uncertainty": {k: [] for k in UNCERTAINTY_KEYS},
    }


def merge(dst, items):
    for key, value in items.items():
        if key in dst:
            raise ValueError("reserved field: " + key)
        dst[key] = value


def contract(case, doc):
    spec = case.get("output_contract", {})
    types = {
        "number": (int, float),
        "integer": int,
        "string": str,
        "object": dict,
        "array": list,
        "boolean": bool,
    }
    issues = []

    def check(obj, rule, key):
        if isinstance(rule, str):
            rule = {"type": rule.lower()}
        if not isinstance(rule, dict):
            return
        expected = rule.get("type")
        if isinstance(expected, str) and expected in types:
            if not isinstance(obj, types[expected]) or (
                expected in ("number", "integer") and type(obj) == bool
            ):
                issues.append(key + " should be " + expected)
                return
        if isinstance(obj, dict):
            props = rule.get("properties", {})
            for name in rule.get("required", []):
                if name not in obj:
                    issues.append(key + " missing " + str(name))
            for name in props.keys() & obj.keys():
                check(obj[name], props[name], key + "." + name)
        if isinstance(obj, list) and rule.get("items"):
            for i, item in enumerate(obj):
                check(item, rule["items"], key + f"[{i}]")

    if isinstance(spec, dict) and isinstance(spec.get("properties"), dict):
        check(doc, spec, "root")
    else:
        if isinstance(spec, dict) and isinstance(
            spec.get("required_fields", spec.get("required")), list
        ):
            spec = spec.get("required_fields", spec.get("required"))
        if isinstance(spec, list):
            spec = {
                (i.get("name") or i.get("field") if isinstance(i, dict) else i): i
                if isinstance(i, dict)
                else {}
                for i in spec
            }
        if not isinstance(spec, dict):
            raise ValueError("inspect custom output_contract manually")
        for name, rule in spec.items():
            src = doc if name in doc else doc["result"]
            if name not in src:
                issues.append("supply output_contract field " + str(name))
            else:
                check(src[name], rule, str(name))
    if issues:
        raise ValueError(" | ".join(issues[:10]))


def verify_numbers(slide, ev):
    # Check reported quantities, preserving sign, decimal, percent and case-sensitive unit.
    rows = [ev[r] for r in slide["evidence_refs"]]
    texts = [
        normalize(e["anchor"].get("quote", "") if e["kind"] == "reported" else e["claim"]) for e in rows
    ]
    spans = [(t, t) for t in texts]
    body = [slide["title"], slide["claim"], *slide["key_points"], slide["speaker_notes"]]
    for k in ("figure", "table"):
        if k in slide:
            body.append(slide[k]["caption"])
    units = r"(?:kPa|MPa|Pa|mL|ml|L|ms|µs|μs|kg|mg|g|kW|mW|MW|W|mm|cm|km|nm|kHz|GHz|Hz|°C|°F|K|mV|V|mA|A|kWh|min|s|m)"
    body.extend(slide.get("labels", []))
    for text in body:
        for match in re.finditer(
            r"(?<![A-Za-z\d.])[-+−]?\d+(?:\.\d+)?(?:%|\s*" + units + r"(?![A-Za-z]))?", text
        ):
            val = match[0]
            if not locate(spans, val, None)[0]:
                raise ValueError(
                    f"{slide['slide_id']}: {val!r} is not literal in cited quotes; add a quotation, or label and explain the derivation"
                )


def compose(doc, root, case, plan, work):
    if not case.get("case_id") or case["case_id"] != plan.get("case_id"):
        raise ValueError("case_id mismatch")
    for k, values in plan.get("uncertainty", {}).items():
        if not isinstance(values, list):
            raise ValueError("use arrays for uncertainty")
        doc["uncertainty"][k].extend(values)
    doc["change_record"].extend(plan.get("changes", []))
    merge(doc, plan.get("extra", {}))
    body = doc["result"]
    for k in ("audience", "duration_minutes", "max_slides", "language"):
        body[k] = case.get(k, plan.get(k))
    outline = plan["outline"]
    for key in ("research_question", "methods", "conclusions", "limitations"):
        if not isinstance(outline.get(key), str) or not outline[key].strip():
            raise ValueError("specify outline." + key)
    body["narrative_outline"] = dict(outline)
    ev = bind(root, case, plan, doc, work)
    slides = plan["slides"]
    if not slides or (type(body["max_slides"]) == int and len(slides) > body["max_slides"]):
        raise ValueError("missing slides or page budget exceeded")
    if type(case.get("exact_slides")) == int and len(slides) != case["exact_slides"]:
        raise ValueError("wrong number of slides")
    seconds = 0
    for i, p in enumerate(slides, 1):
        s = dict(p)
        for k in ("points", "refs", "notes"):
            s.pop(k, None)
        s.update(
            slide_id=f"S{i:02d}",
            claim=p.get("claim", p["title"]),
            speaker_notes=p["notes"],
            evidence_refs=p["refs"],
            key_points=p.get("points", []),
        )
        if s["role"] not in ALLOWED_ROLE or not s["title"].strip() or not s["speaker_notes"].strip():
            raise ValueError(f"slide {i}: title, role and speaking cues required")
        if not isinstance(s["key_points"], list) or not all(
            isinstance(a, str) and a.strip() for a in s["key_points"]
        ):
            raise ValueError(f"slide {i}: supply short points as strings")
        if "table" in s and "figure" in s:
            raise ValueError("split table and figure, or use the custom layout workflow")
        if not (
            s["key_points"]
            or s.get("original")
            or s.get("table")
            or s.get("figure")
            or s["role"] == "title"
        ):
            raise ValueError(f"slide {i}: no supporting content")
        if not isinstance(s["evidence_refs"], list) or not s["evidence_refs"]:
            raise ValueError(f"slide {i}: missing references")
        anchors = []
        labels = []
        figures = []
        for ref in s["evidence_refs"]:
            e = ev[ref]
            a = e["anchor"]
            if e["kind"] == "reported":
                label = e["source_id"] + " p." + str(a["page"])
                for k in ("figure", "table"):
                    if k in a:
                        figures.append(a[k])
                        label += " · " + a[k]
            else:
                label = "derived " + ref
            if label not in labels:
                labels.append(label)
            anchors.append({"ref": ref, **a})
        if (
            s.get("table")
            and tag(s["table"]["caption"])
            and tag(s["table"]["caption"]) not in [tag(k) for k in figures]
        ):
            raise ValueError("table caption does not cite an associated table")
        labels = [l for l in labels if not any(v.startswith(l + " · ") for v in labels)]
        if str(body.get("language", "")).lower().startswith(("zh", "chinese", "中文")):
            labels = [re.sub(r"P(\d+) p\.(\d+)", r"材料 \1 第 \2 页", v).replace("derived ", "推算 ") for v in labels]
        s.update(source_label="   /   ".join(labels), figures_tables_refs=figures, anchors=anchors)
        if tight(s["speaker_notes"]) in {tight(s["title"]), tight("".join(s["key_points"]))}:
            raise ValueError(f"slide {i}: notes simply repeat the slide")
        if (
            type(s.get("seconds")) not in (int, float)
            or not math.isfinite(s["seconds"])
            or s["seconds"] <= 0
        ):
            raise ValueError(f"slide {i}: provide positive speaking seconds")
        seconds += s["seconds"]
        verify_numbers(s, ev)
        body["slides"].append(s)
    if body["duration_minutes"] and seconds > float(body["duration_minutes"]) * 60:
        raise ValueError("speaking time exceeds the case")
    body["seconds_planned"] = seconds
    body["narrative_outline"].setdefault(
        "key_evidence",
        [
            {"claim": s["claim"], "evidence_refs": s["evidence_refs"]}
            for s in body["slides"]
            if s["role"] in ("result", "discussion", "conclusion")
        ],
    )
    return ev


def notes(doc):
    zh = str(doc["result"].get("language", "")).lower().startswith(("zh", "chinese", "中文"))
    out = ["# 逐页讲稿" if zh else "# Speaker notes"]
    for s in doc["result"]["slides"]:
        out.extend(
            [
                "",
                f"### {s['slide_id']}  {s['title']}",
                "",
                *([s["claim"], ""] if tight(s["claim"]) != tight(s["title"]) else []),
                f"{s['seconds']} s · "
                + s["source_label"]
                + " "
                + " ".join(f"[{r}]" for r in s["evidence_refs"]),
                "",
                s["speaker_notes"],
            ]
        )
    return "\n".join(out) + "\n"
