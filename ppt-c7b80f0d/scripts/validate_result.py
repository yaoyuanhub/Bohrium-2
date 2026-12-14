#!/usr/bin/env python3
"""Validate the result envelope, slide plan and graph of paper evidence."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ALLOWED_STATUS = set("success partial failed stuck".split())
ALLOWED_KIND = {"inferred", "reported"}
ALLOWED_ROLE = set("title background method result discussion conclusion".split())
UNCERTAINTY_KEYS = tuple("not_reported uncertain inferred conflicts".split())
ENVELOPE_KEYS = tuple("case_id status status_reason result evidence uncertainty sources change_record".split())
NARRATIVE_KEYS = tuple("research_question background_gap methods key_evidence conclusions limitations".split())


def load_json(path: str):
    source = Path(path)
    if not source.exists():
        print(f"[FAIL] 文件不存在: {path}")
        sys.exit(2)
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as problem:
        print(f"[FAIL] JSON 解析失败: {path}: {problem}")
        sys.exit(2)


def _nonempty(value):
    return bool(str(value or "").strip())


def _valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def _read_evidence(entries, status, problems):
    catalog, inferred = set(), set()
    if not isinstance(entries, list):
        problems.append("evidence 必须是数组")
        return catalog, inferred
    if not entries and status == "success":
        problems.append("status == 'success' 时 evidence 数组不能为空")

    for number, entry in enumerate(entries):
        row = f"evidence[{number}]"
        if not isinstance(entry, dict):
            problems.append(row + " 必须是对象")
            continue
        key = entry.get("evidence_id")
        if not _valid_id(key):
            problems.append(row + " 缺少有效 evidence_id")
        elif key in catalog:
            problems.append(f"evidence_id 重复: {key}")
        else:
            catalog.add(key)
        row += f" ({key}) "
        if not _nonempty(entry.get("claim")):
            problems.append(row + "缺少 claim")
        kind = entry.get("kind")
        if kind not in ALLOWED_KIND:
            problems.append(row + f"kind 非法: {kind!r}")
        elif kind == "inferred":
            inferred.add(str(key))
            parents = entry.get("depends_on")
            if not isinstance(parents, list) or not parents:
                problems.append(row + "kind=inferred 时 depends_on 必须为非空数组")
            if not _nonempty(entry.get("reasoning")):
                problems.append(row + "kind=inferred 时 reasoning 必须非空")
        anchor = entry.get("anchor")
        if not isinstance(anchor, dict) or (anchor.get("page") is None and not _nonempty(anchor.get("section"))):
            problems.append(row + "anchor 至少需要 page 或 section")

    # Resolve references after all IDs have been read, including forward links.
    for number, entry in enumerate(entries):
        if not isinstance(entry, dict) or entry.get("kind") != "inferred":
            continue
        key = entry.get("evidence_id")
        row = f"evidence[{number}] ({key}) depends_on "
        for parent in entry.get("depends_on") or []:
            if parent not in catalog:
                problems.append(row + f"引用了不存在的 ID: {parent!r}")
            elif parent == key:
                problems.append(row + "不能自引用")
    return catalog, inferred


def _check_outline(outline, catalog, problems, advisories):
    if not isinstance(outline, dict):
        problems.append("result.narrative_outline 必须是对象")
        return
    for field in NARRATIVE_KEYS:
        if not outline.get(field):
            advisories.append("narrative_outline 缺少或为空: " + field)
    claims = outline.get("key_evidence")
    if isinstance(claims, list):
        for number, claim in enumerate(claims):
            if isinstance(claim, dict):
                for ref in claim.get("evidence_refs") or []:
                    if ref not in catalog:
                        problems.append(f"narrative_outline.key_evidence[{number}] 引用了不存在的证据 ID: {ref!r}")


def _check_pages(payload, status, case, catalog, problems, advisories):
    pages = payload.get("slides")
    if not isinstance(pages, list):
        problems.append("result.slides 必须是数组")
        return
    if not pages and status == "success":
        problems.append("status == 'success' 时 result.slides 不能为空")
    maximum = case.get("max_slides") if isinstance(case, dict) else None
    if not isinstance(maximum, int):
        maximum = payload.get("max_slides")
    if isinstance(maximum, int) and len(pages) > maximum:
        problems.append(f"页数超出上限: 当前 {len(pages)} 页 > max_slides={maximum}")

    seen, used = set(), set()
    for number, page in enumerate(pages):
        row = f"slides[{number}]"
        if not isinstance(page, dict):
            problems.append(row + " 必须是对象")
            continue
        slide_id = page.get("slide_id")
        if not _valid_id(slide_id):
            problems.append(row + " 缺少有效 slide_id")
        elif slide_id in seen:
            problems.append(f"slide_id 重复: {slide_id}")
        else:
            seen.add(slide_id)

        row += f" ({slide_id}) "
        for name in ("title", "claim", "speaker_notes"):
            if not _nonempty(page.get(name)):
                problems.append(row + "缺少非空字段: " + name)
        role = page.get("role")
        if role is not None and role not in ALLOWED_ROLE:
            problems.append(row + f"role 非法: {role!r}")
        points = page.get("key_points")
        if not isinstance(points, list):
            problems.append(row + "key_points 必须是数组")
        elif role != "title" and len(points) not in (2, 3, 4):
            advisories.append(row + f"key_points 数量为 {len(points)}（推荐 2–4 条）")
        refs = page.get("evidence_refs")
        if not isinstance(refs, list):
            problems.append(row + "evidence_refs 必须是数组")
            continue
        if not refs and role != "title":
            advisories.append(row + "evidence_refs 为空，缺少证据锚定")
        for ref in refs:
            if ref in catalog:
                used.add(ref)
            else:
                problems.append(row + f"引用了不存在的证据 ID: {ref!r}")
    unused = sorted(catalog - used)
    if unused:
        advisories.append("evidence 中存在未被任何 slide 引用的条目: " + ", ".join(unused))


def _check_uncertainty(uncertainty, inferred, problems, advisories):
    if not isinstance(uncertainty, dict):
        problems.append("uncertainty 必须是对象")
        return
    for category in UNCERTAINTY_KEYS:
        if category not in uncertainty:
            problems.append("uncertainty 缺少分类: " + category)
        elif not isinstance(uncertainty[category], list):
            problems.append(f"uncertainty.{category} 必须是数组")
    listed = uncertainty.get("inferred")
    if inferred and isinstance(listed, list) and not listed:
        ids = ", ".join(sorted(inferred))
        advisories.append(f"存在 inferred 证据 ({ids})，建议在 uncertainty.inferred 中同步汇总")


def main() -> int:
    parser = argparse.ArgumentParser(description="校验论文转 PPT 的 result.json 结构与语义闭环")
    parser.add_argument("result", help="result.json 路径")
    parser.add_argument("--case", help="case.json 路径（可选）")
    options = parser.parse_args()
    document = load_json(options.result)
    if not isinstance(document, dict):
        print("[FAIL] result.json 顶层必须是 JSON 对象")
        return 1
    problems, advisories = [], []
    absent = [name for name in ENVELOPE_KEYS if name not in document]
    if absent:
        problems.append("缺少顶层字段: " + ", ".join(absent))
    identifier = document.get("case_id")
    if not _valid_id(identifier):
        problems.append("case_id 必须为非空字符串")
    case = load_json(options.case) if options.case else None
    if isinstance(case, dict) and case.get("case_id") and identifier != case["case_id"]:
        problems.append(f"case_id 不一致: result={identifier!r} vs case={case['case_id']!r}")
    status = document.get("status")
    if status not in ALLOWED_STATUS:
        problems.append(f"status 非法: {status!r}（允许: {sorted(ALLOWED_STATUS)}）")
    if status != "success" and not _nonempty(document.get("status_reason")):
        problems.append("status != 'success' 时 status_reason 必须非空")

    catalog, inferred = _read_evidence(document.get("evidence"), status, problems)
    payload = document.get("result")
    if isinstance(payload, dict):
        mode = payload.get("task_type")
        if mode != "paper_to_ppt":
            advisories.append(f"result.task_type 应为 'paper_to_ppt'，当前为 {mode!r}")
        _check_outline(payload.get("narrative_outline"), catalog, problems, advisories)
        _check_pages(payload, status, case, catalog, problems, advisories)
        if not _nonempty(payload.get("deck_file")):
            advisories.append("result.deck_file 未填")
    else:
        problems.append("result 必须是对象")
    _check_uncertainty(document.get("uncertainty"), inferred, problems, advisories)
    contract = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(contract, dict):
        for name in contract:
            if name not in payload and name not in document:
                problems.append("缺少 output_contract 声明字段: " + name)
    for name in ("sources", "change_record"):
        if not isinstance(document.get(name), list):
            problems.append(name + " 必须是数组")

    for level, messages in (("FAIL", problems), ("WARN", advisories)):
        for message in messages:
            print(f"[{level}] {message}")
    if problems:
        print(f"\n校验失败: {len(problems)} 个错误, {len(advisories)} 个警告")
        return 1
    print(f"[PASS] result.json 结构与证据闭环校验通过（{len(advisories)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
