"""Checks and cross-references for the editable talk plan."""

import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from common import binding, decimal, items, normalized, present, strings

CORE = ("problem", "gap", "method", "result", "limitation", "conclusion")
ROLES = set(CORE) | {"context", "interpretation", "other"}
STRENGTHS = {"direct", "supported", "inferred", "speculative"}
GENERIC = set("abstract introduction background method methods results experiments discussion conclusion conclusions summary overview".split())
GENERIC.add("materials and methods")
ABSENT = re.compile(r"not (?:reported|supplied|available|answerable)|absent|cannot|unknown|未提供|无法|不确定", re.I)
VISUAL_FIELDS = ("evidence_id", "source_id", "locator", "use", "pointer", "path")


def title_of(slide):
    if "action_title" in slide:
        return normalized(slide["action_title"])
    return normalized(slide.get("claim") if slide.get("claim") is not None else slide.get("title"))


def bullets_of(slide, ledger):
    bullets = slide.get("bullets", slide.get("bullet_points", []))
    if isinstance(bullets, str):
        return [bullets]
    if bullets:
        return items(bullets)
    if slide.get("kind") == "administrative":
        return [str(slide.get("subtitle", slide.get("audience_reason", "")))]
    return [str(ledger[key].get("proposition", "")) for key in items(slide.get("evidence_ids")) if isinstance(key, str) and key in ledger]


def number_index(ledger, errors):
    numbers = {}
    for identifier, entry in ledger.items():
        values = entry.get("key_numbers", [])
        if not isinstance(values, list):
            errors.append(f"{identifier}.key_numbers must be an array")
        for index, value in enumerate(items(values)):
            label = f"{identifier}.key_numbers[{index}]"
            if not isinstance(value, dict) or not present(value.get("number_id")):
                errors.append(f"{label} lacks a number ID")
                continue
            key = value["number_id"]
            if key in numbers:
                errors.append(f"duplicate key number ID {key}")
            locator = value.get("locator", entry.get("locator"))
            for field, content in (("display", value.get("display")), ("conditions", value.get("conditions")), ("locator", locator)):
                if not present(content):
                    errors.append(f"{label}.{field} is required")
            if not isinstance(value.get("unit"), str):
                errors.append(f"{label}.unit must be a string")
            try:
                decimal(value.get("value"))
            except InvalidOperation:
                errors.append(f"{label}.value must be finite numeric")
            numbers[key] = dict(value, evidence_id=identifier, source_id=entry.get("source_id"), locator=locator)
    return numbers


def select_numbers(slide, numbers):
    origins = items(slide.get("evidence_ids"))
    expected = sorted(key for key, val in numbers.items() if val["evidence_id"] in origins)
    return expected, slide.get("number_ids", expected)


def related(source, ledger):
    marker = source.get("evidence_id")
    if marker is not None:
        record = ledger.get(marker) if isinstance(marker, str) else None
        return [marker] if record and binding(record) == binding(source) else []
    return [key for key, record in ledger.items() if binding(record) == binding(source)]


def collect_links(records, ledger):
    return {key for item in items(records) if isinstance(item, dict)
            for source in items(item.get("sources")) if isinstance(source, dict)
            for key in related(source, ledger)}


def validate_qa(qa, ledger, errors, final=False):
    if not isinstance(qa, dict):
        errors.append("qa.json must be an object")
        return set()
    id_maps = {}
    for group, caption, required in (
        ("backup_slides", "backup slide", ("id", "claim", "speaker_notes", "uncertainty")),
        ("questions", "Q&A question", ("id", "question", "challenge_type", "uncertainty")),
    ):
        found = id_maps[group] = {}
        records = qa.get(group)
        if not isinstance(records, list) or not records:
            errors.append(f"qa.{group} must be a nonempty array")
        for index, record in enumerate(items(records), 1):
            label = f"qa.{group}[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{label} must be an object")
                continue
            for field in required:
                if not present(record.get(field)):
                    errors.append(f"{label}.{field} is required")
            key = record.get("id")
            if present(key):
                if key in found:
                    errors.append(f"duplicate {caption if final else caption.split()[-1]} ID {key}")
                found[key] = record
            sources = record.get("sources")
            if not isinstance(sources, list) or not sources:
                errors.append(f"{label}.sources must be nonempty")
            for source in items(sources):
                if not isinstance(source, dict) or not all(binding(source)) or not related(source, ledger):
                    errors.append(f"{label} has an evidence/source/locator binding inconsistent with the ledger")
            if group == "questions":
                points, answerability = record.get("answer_points"), record.get("answerability")
                if not strings(points) or not points or not all(map(present, points)):
                    errors.append(f"{label}.answer_points needs nonempty answer strings")
                if answerability not in {"answerable", "partially_answerable", "not_answerable"}:
                    errors.append(f"{label}.answerability is invalid")
                if answerability == "not_answerable" and not ABSENT.search(" ".join(map(str, items(points))) + str(record.get("uncertainty"))):
                    errors.append(f"{label} must say which evidence is absent")
                backup_id = record.get("backup_slide")
                backup = id_maps["backup_slides"].get(backup_id) if isinstance(backup_id, str) else None
                if backup is None:
                    errors.append(f"{label} references unknown backup_slide")
                else:
                    shared = {binding(item) for item in items(sources) if isinstance(item, dict)}
                    if sources and not any(binding(other) in shared for other in items(backup.get("sources")) if isinstance(other, dict)):
                        errors.append(f"{label} and its backup share no exact locator")
    return collect_links(qa.get("questions"), ledger) | collect_links(qa.get("backup_slides"), ledger)


def narrative_audit(plan):
    errors, warnings, chain, unlabelled, explained = [], [], [], [], set()
    slots, timing = defaultdict(list), defaultdict(Decimal)
    for number, slide in enumerate(items(plan.get("slides")), 1):
        if not isinstance(slide, dict):
            continue
        role = slide.get("story_role")
        chain.append({"slide": number, "story_role": role, "claim": slide.get("claim")})
        if slide.get("kind") == "administrative":
            continue
        if role is None:
            unlabelled.append(number)
        elif isinstance(role, str) and role in ROLES:
            slots[role].append(number)
            try:
                timing[role] += decimal(slide.get("planned_seconds"))
            except InvalidOperation:
                pass
        else:
            errors.append(f"slide {number} has unsupported story_role {role!r}")
    gaps = plan.get("story_gaps", [])
    if not isinstance(gaps, list):
        errors.append("talk_plan.story_gaps must be an array")
    for gap in items(gaps):
        if not isinstance(gap, dict) or gap.get("role") not in CORE or not present(gap.get("reason")):
            errors.append("a story gap needs a core role and reason")
            continue
        role = gap["role"]
        explained.add(role)
        if role in slots:
            errors.append(f"story gap {role} conflicts with slides {slots[role]}")
    missing = [role for role in CORE if role not in slots and role not in explained]
    if unlabelled:
        warnings.append(f"Substantive slides lack story_role labels: {unlabelled}")
    if missing:
        warnings.append("Core narrative roles are absent without an explanation: " + ", ".join(missing))
    return {
        "chain": chain, "role_slides": dict(slots),
        "role_seconds": {role: str(value) for role, value in sorted(timing.items())},
        "unlabelled_substantive_slides": unlabelled, "unexplained_missing_core_roles": missing,
        "scope": "Only recorded roles and timing are checked.",
    }, errors, warnings


def valid_ids(value):
    return strings(value) and len(set(value)) == len(value)


def validate_plan(plan, ledger_doc, qa=None, final=False):
    if not isinstance(plan, dict):
        return ["talk_plan.json must be an object"], [], {}
    if not isinstance(ledger_doc, dict) or not isinstance(ledger_doc.get("evidence"), list):
        return ["evidence_ledger.json requires an evidence array"], [], {}
    _, errors, warnings = narrative_audit(plan)
    ledger = {}
    for index, row in enumerate(ledger_doc["evidence"]):
        if not isinstance(row, dict) or not present(row.get("evidence_id")):
            errors.append(f"evidence row {index} requires an evidence_id")
            continue
        key = row["evidence_id"]
        if key in ledger:
            errors.append(f"duplicate evidence ID {key}")
        ledger[key] = row
        for name in ("source_id", "locator", "excerpt", "proposition", "kind", "uncertainty"):
            if not present(row.get(name)):
                errors.append(f"evidence {key} lacks {name}")
    numbers = number_index(ledger, errors)
    constraints = plan.get("constraints")
    if not isinstance(constraints, dict):
        errors.append("talk_plan.constraints must be an object")
        constraints = {}
    for name in ("audience", "goal"):
        if len(normalized(constraints.get(name))) < 3 or not present(constraints.get(name)):
            errors.append(f"constraints.{name} requires a concrete statement")
    count = constraints.get("slide_count")
    if type(count) is not int or count < 1:
        errors.append("constraints.slide_count must be a positive integer")
        count = 0
    try:
        ceiling = decimal(constraints.get("total_seconds"))
        if ceiling <= 0:
            raise InvalidOperation
    except InvalidOperation:
        errors.append("constraints.total_seconds must be positive finite numeric")
        ceiling = Decimal(0)
    slides = items(plan.get("slides"))
    if [item.get("slide") if isinstance(item, dict) else None for item in slides] != list(range(1, count + 1)):
        errors.append("slides must follow the fixed slide count and order")
    total, used, generic_count = Decimal(0), set(), 0
    for number, slide in enumerate(slides, 1):
        label = f"slide {number}"
        if not isinstance(slide, dict):
            errors.append(f"{label} must be an object")
            continue
        try:
            seconds = decimal(slide.get("planned_seconds"))
            if seconds <= 0:
                raise InvalidOperation
            total += seconds
        except InvalidOperation:
            errors.append(f"{label}.planned_seconds must be positive finite numeric")
        for name in ("audience_reason", "transition"):
            if not present(slide.get(name)) or len(slide[name].strip()) < 8:
                errors.append(f"{label}.{name} needs rationale or a narrative connection")
        eids = slide.get("evidence_ids")
        if not valid_ids(eids):
            errors.append(f"{label}.evidence_ids needs unique string IDs")
            eids = [key for key in items(eids) if isinstance(key, str)]
        used.update(key for key in eids if key in ledger)
        for key in eids:
            if key not in ledger:
                errors.append(f"{label} references unknown evidence ID {key}")
        admin = slide.get("kind") == "administrative"
        strength = slide.get("evidence_strength")
        if admin:
            if slide.get("claim") is not None or eids or strength != "not_applicable" or not present(slide.get("title")):
                errors.append(f"{label} needs an administrative title, null claim, empty evidence and not_applicable strength")
        else:
            title = title_of(slide)
            generic = title.lower().strip(" :.-") in GENERIC or len(title) < 8
            generic_count += int(generic)
            if generic:
                errors.append(f"{label} needs a specific action title")
            if not present(slide.get("claim")) or not eids or strength not in STRENGTHS:
                errors.append(f"{label} needs a claim, evidence and valid strength")
        raw_bullets = slide.get("bullets", slide.get("bullet_points", []))
        if not isinstance(raw_bullets, str) and not strings(raw_bullets):
            errors.append(f"{label}.bullets must be a string or a string array")
        visual = slide.get("visual")
        if visual is not None and not isinstance(visual, dict):
            errors.append(f"{label}.visual must be an object")
        if isinstance(visual, dict) and (any(visual.get(field) is not None for field in VISUAL_FIELDS[:3]) or (not admin and visual.get("path"))):
            if not all(binding(visual)) or not set(eids).intersection(related(visual, ledger)):
                errors.append(f"{label} visual evidence/source/locator binding is inconsistent")
        expected, selected = select_numbers(slide, numbers)
        if not valid_ids(selected):
            errors.append(f"{label}.number_ids must be unique strings")
            selected = []
        if set(expected) - set(selected):
            errors.append(f"{label} omits key numbers designated by its evidence: " + ", ".join(sorted(set(expected) - set(selected))))
        if set(selected) - set(expected):
            errors.append(f"{label} selects key numbers without matching slide evidence")
        visible = "\n".join((title_of(slide), *map(str, bullets_of(slide, ledger))))
        for key in set(expected).intersection(selected):
            display = numbers[key].get("display")
            if present(display) and display not in visible:
                errors.append(f"{label} key number {key} display {display!r} is absent from the visible action title/body text")
    if total != ceiling:
        errors.append(f"planned seconds sum to {total}; fixed total is {ceiling}")
    if generic_count >= 3:
        errors.append("repeated generic section titles do not show a presentation argument")
    if not any(isinstance(slide, dict) and slide.get("kind") == "administrative" for slide in slides):
        warnings.append("No administrative opening page; verify audience orientation.")
    decisions = defaultdict(set)
    seen_modes = set()
    for index, row in enumerate(items(plan.get("decisions"))):
        if not isinstance(row, dict) or row.get("decision") not in {"included", "excluded"}:
            errors.append(f"decision {index} needs included/excluded")
            continue
        mode = row["decision"]
        seen_modes.add(mode)
        for name in ("candidate", "rationale", "disposition"):
            if not present(row.get(name)) or len(row[name].strip()) < 5:
                errors.append(f"decision {index}.{name} needs a concrete explanation")
        eids = row.get("evidence_ids", [])
        if not valid_ids(eids):
            errors.append(f"decision {index}.evidence_ids needs unique strings")
            continue
        if set(eids) - set(ledger):
            errors.append(f"decision {index} references unknown ledger evidence")
        decisions[mode].update(eids)
    if seen_modes != {"included", "excluded"}:
        errors.append("record both included and excluded editorial decisions")
    if qa is not None:
        used |= validate_qa(qa, ledger, errors, final=final)
    for bad, reason in (
        (used & decisions["excluded"], "evidence both used and excluded"),
        (set(ledger) - used - decisions["excluded"], "evidence with no use or exclusion"),
        (used - decisions["included"], "used evidence without inclusion"),
        (decisions["included"] - used, "included evidence with no slide or Q&A use"),
    ):
        if bad:
            errors.append(reason + ": " + ", ".join(sorted(bad)))
    return sorted(set(errors)), sorted(set(warnings)), ledger


def build_matrix(plan, ledger, qa, slides):
    coverage = {}
    for key, row in ledger.items():
        record = coverage[key] = {
            "source_id": row["source_id"], "locator": row["locator"], "excerpt": row["excerpt"],
            "main_slides": [slide["slide"] for slide in slides if any(part["evidence_id"] == key for part in slide["evidence"])],
            "editorial_dispositions": [{field: decision[field] for field in ("decision", "disposition")} for decision in plan["decisions"] if key in decision.get("evidence_ids", [])],
        }
        for source_group, target_group in (("questions", "qa_questions"), ("backup_slides", "backup_slides")):
            record[target_group] = [entry["id"] for entry in (qa or {}).get(source_group, [])
                                    if any(key in related(source, ledger) for source in entry["sources"])]
    return {"case_id": plan.get("case_id"), "slides": slides, "evidence_coverage": coverage,
            "scope": "Forward and reverse evidence index for source review."}
