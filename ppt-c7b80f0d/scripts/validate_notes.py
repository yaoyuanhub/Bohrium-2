#!/usr/bin/env python3
"""Cross-check page headings, evidence markers and unfilled fields in slides.md."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"\[(E\d+)\]")
SLIDE_HDR_RE = re.compile(r"^###\s+(S\d+)\b", flags=re.MULTILINE)
PLACEHOLDER_RE = re.compile(r"\{(?:" + "|".join(("research_question", "background_gap", "methods",
                                                  "conclusions", "limitations", "claim", "role", "layout_ref")) + r")\}")


def _check(notes, result):
    problems, advisories = [], []
    pending = sorted(set(PLACEHOLDER_RE.findall(notes)))
    if pending:
        problems.append("slides.md 存在未替换的模板占位符: " + ", ".join(pending))
    citations = set(ID_RE.findall(notes))
    entries = result.get("evidence", []) if isinstance(result, dict) else []
    catalog = {entry["evidence_id"] for entry in entries if isinstance(entry, dict) and entry.get("evidence_id")}
    unknown, unused = sorted(citations - catalog), sorted(catalog - citations)
    if unknown:
        problems.append("slides.md 引用了 result.json 中不存在的证据 ID: " + ", ".join(unknown))
    if unused:
        advisories.append("result.json 中未被 slides.md 引用的证据 ID: " + ", ".join(unused))
    if catalog and not citations:
        advisories.append("slides.md 中未发现任何 [E...] 证据引用")
    headings = SLIDE_HDR_RE.findall(notes)
    payload = result.get("result", {}) if isinstance(result, dict) else {}
    expected = [page["slide_id"] for page in (payload.get("slides") or [])
                if isinstance(page, dict) and page.get("slide_id")]
    if expected and headings != expected:
        advisories.append(f"slides.md 页序 ({headings}) 与 result.json ({expected}) 不完全一致")
    for label, messages in (("FAIL", problems), ("WARN", advisories)):
        for message in messages:
            print(f"[{label}] {message}")
    if problems:
        return 1
    print(f"[PASS] slides.md 校验通过：引用 {len(citations)} 个有效证据 ID，覆盖 {len(headings)} 页（{len(advisories)} 个警告）")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="核验 slides.md 与 result.json 的页序及证据 ID 一致性")
    parser.add_argument("--notes", required=True, help="slides.md 路径")
    parser.add_argument("--result", required=True, help="result.json 路径")
    options = parser.parse_args()
    for name in (options.notes, options.result):
        if not Path(name).exists():
            print(f"[FAIL] 文件不存在: {name}")
            return 2
    notes = Path(options.notes).read_text(encoding="utf-8")
    try:
        payload = json.loads(Path(options.result).read_text(encoding="utf-8"))
    except json.JSONDecodeError as problem:
        print(f"[FAIL] result.json 解析失败: {problem}")
        return 2
    return _check(notes, payload)


if __name__ == "__main__":
    sys.exit(main())
