"""Human-readable reports generated from the input, emitted slides and export observations."""
import hashlib
import re
import time
from pathlib import Path

T0 = time.time()
BASE_V1 = dict.fromkeys(["SKILL.md", "scripts/main.py", "scripts/verify.py"])


def sha(b):
    return hashlib.sha256(b).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def md(s):
    value = "" if s is None else str(s)
    return " ".join(value.split()).replace("|", "/")


def clip(s, n=90):
    value = " ".join(str(s or "").split())
    if len(value) > n:
        return value[:n - 1] + "…"
    return value


class Log:
    def __init__(self, path):
        self.path = Path(path)
        self.lines = []
        self.t0 = time.time()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.path.write_text("", encoding="utf-8")
        except OSError:
            pass

    def __call__(self, stage, msg, level="INFO"):
        line = f"{now()}  +{time.time()-self.t0:07.3f}s  {level:<5}  {stage:<18} {msg}"
        self.lines.append(line)
        try:
            with self.path.open("a", encoding="utf-8") as stream:
                print(line, file=stream)
        except OSError:
            pass
        return line

    def stages(self):
        found = {}
        for line in self.lines:
            match = re.search(r"\s{2}(\w+)\s{18}", line)
            fallback = match or re.match(r"\S+\s+\S+\s+(\w+)\s+(\S+)", line)
            if fallback:
                found[fallback[1]] = True
        return list(found)

    def summary(self):
        names = [(line.split() + [""] * 4)[3] for line in self.lines]
        return dict(path=str(self.path), lines=len(names), stages=names)


def _quote_hit(q, src):
    if not (q and src):
        return "no_source"
    source, quote = (" ".join(str(v).split()) for v in (src, q))
    if quote in source:
        return "hit"
    prefix = quote.rstrip("…").strip()
    return "hit_prefix" if len(prefix) > 24 and prefix in source else "miss"


def _table(columns, rows):
    def cells(row):
        return "| " + " | ".join(md(cell) for cell in row) + " |"
    return [cells(columns), "|" + "---|" * len(columns)] + [cells(row) for row in rows]


def _write(path, sections):
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(sections) + "\n", encoding="utf-8")
    return dict(path=str(dest), sha256=sha(dest.read_bytes()))


def _page_record(page, content, mapping, inherited_size):
    ratio = page["max_fit_ratio"] or 0
    free = page["freetext"]
    issues = []
    if not page["geometry_inside_page"]:
        issues.append("超出页面")
    if ratio > 1.02:
        issues.append(f"文本估算溢出 {ratio:.2f}")
    if free:
        issues.append(f"自由文本框×{free}")
    if not page["has_sldnum"]:
        issues.append("无页码占位符")
    if free and page["layout_type"] in {"title", "ctrtitle", "secHead"}:
        issues.append("封面/章节页用自由文本框放页脚")
    if mapping.get("invented_placeholders"):
        issues.append(f"自造占位符 {mapping['invented_placeholders']}")
    if content.get("deviation"):
        issues.append(str(content["deviation"]))
    placed = len(content.get("placeholders_filled") or [])
    total = len(mapping.get("placeholders_available") or [])
    footer = content.get("footer_source") or ("freetext" if free else "无")
    number = str(content.get("page_number_source") or "无")
    return [page["n"], content.get("role") or "", clip(page["title_text"], 46),
            page["layout_name"] or "", f"{placed}/{total}",
            max(page["sizes"]) if page["sizes"] else f"{inherited_size or ''}(继承)",
            footer.replace("ftr_placeholder", "占位符").replace("freetext", "自由文本"),
            number.replace("sldNum", "占位符").replace("freetext", "自由文本"),
            f"{ratio:.2f}", "；".join(issues) or "—"]


def page_diff(path, ctx):
    spec, facts, order = (ctx[k] for k in ("spec", "facts", "wo"))
    pages = facts["slides"]
    by_page = {p.get("n"): p for p in reversed(ctx["cms"])}
    layout = {m.get("page"): m for m in reversed(spec.get("layout_map", []))}
    rows, quotes = [], []
    for page in pages:
        number = page["n"]
        entry = by_page.get(number, {})
        rows.append(_page_record(page, entry, layout.get(number, {}), ctx.get("default_body_pt")))
        for evidence in entry.get("evidence") or []:
            quote = evidence.get("quote")
            quotes.append([number, clip(entry.get("claim"), 60), evidence.get("locator", ""),
                           clip(quote, 96), _quote_hit(quote, ctx.get("source_text"))])
    missing = [q for q in quotes if q[-1] == "miss"]
    issues = [r for r in rows if r[-1] != "—"]
    target, actual = spec.get("slide_size") or {}, facts["size"]
    def dimension(size):
        return f"{size.get('width_in')}×{size.get('height_in')} in ({size.get('ratio')}) {size.get('cx_emu')}"
    equal_size = all(target.get(k) == actual.get(k) for k in ("cx_emu", "cy_emu"))
    layouts = sorted({r[3] for r in rows})
    verified = (ctx.get("rollback") or {}).get("verified")
    exported = ctx.get("export_check") or {}
    pdf = exported.get("pdf") or {}
    count = sum(len(e.get("placeholders_filled") or []) for e in ctx["cms"])
    metric = [
        ["页面尺寸/比例", dimension(target), dimension(actual), "一致" if equal_size else "**不一致**"],
        ["版式库", f"模板 {len(spec.get('layouts') or [])} 个版式", f"用到 {len(layouts)} 个：{'、'.join(layouts)}",
         "全部来自模板" if all(p["layout_part"] for p in pages) else "**有页未绑定**"],
        ["母版/版式/主题", f"{len(spec.get('protected_parts') or {})} 个受保护部件", "字节一致" if verified else "有偏移已回退", "PASS" if verified else "REPAIRED"],
        ["页数", f"workorder {order.get('slides')}", len(pages), "PASS" if len(pages) == int(order.get("slides") or 0) else "FAIL"],
        ["占位符填充", "每页用模板占位符", f"{count} 个占位符被写入，自由文本框 {sum(p['freetext'] for p in pages)} 个",
         "FAIL" if any(m.get("invented_placeholders") for m in spec.get("layout_map", [])) else "PASS"],
        ["页脚", order.get("footer") or "无要求", sorted(set(filter(None,ctx.get("footers") or []))) or "未写入",
         "PASS" if (ctx.get("compliance_checks") or {}).get("failures") == [] else "见 format_compliance"],
        ["导出渲染", "PDF 页数 = 幻灯片数、尺寸一致", f"PDF {pdf.get('pages')} 页 / {pdf.get('size_in')}",
         "PASS" if (exported.get("rules") or {}).get("pdf_pages_eq_slides") else "WARN"]]
    deck = Path(ctx["pptx"])
    title = f"生成于 {now()}，案例 {ctx.get('case_id')}。共 {len(pages)} 页，PPTX SHA-256 前缀 {sha(deck.read_bytes())[:16] if deck.exists() else '-'}。"
    report = ["# page_diff — 模板、幻灯片与原稿对照", "", title, "",
              f"文本证据来自 {ctx.get('paper_name') or '原稿'}。版式、位置和文字从生成的演示文件读取。", "",
              "## 1. 模板级 diff", ""] + _table(["项目","模板要求","适配稿实际","结论"], metric)
    report += ["","## 2. 逐页格式 diff",""] + _table(
        ["页","角色","标题","版式","占位符(用/可用)","最大字号pt","页脚","页码","填充率","偏差"], rows)
    report += ["","## 3. 逐页内容 diff",""] + _table(["页","主张","原稿定位","逐字证据","命中"], quotes)
    report += ["", f"命中统计：{len(quotes)} 条证据，hit {len(quotes)-len(missing)}，miss {len(missing)}。",
               "", "## 4. 未解决偏差与人工动作", ""]
    if issues:
        report += _table(["页","偏差","处理"], [(r[0], r[-1], "已降级并记入 result.degradations / uncertainty"
                         if "溢出" in r[-1] or "自由" in r[-1] else "记录待复核") for r in issues])
    else:
        report += ["未发现页级偏差。"]
    if missing:
        report += [f"请复核以下页的原文位置：{sorted({q[0] for q in missing})}。"]
    return dict(_write(path, report), pages=len(rows), evidence_rows=len(quotes),
                quote_hit=len(quotes)-len(missing), quote_miss=len(missing), deviations=len(issues),
                rows=[dict(page=r[0], layout=r[3], deviation=r[-1]) for r in rows])


def version_history(path, ctx):
    out, package = Path(ctx["out"]), Path(ctx["pkg"])
    def identity(file):
        data = file.read_bytes()
        return {"bytes": len(data), "sha256": sha(data)[:16]}
    inventory = {str(p.relative_to(package)): identity(p) for p in sorted(package.rglob("*"))
                 if p.is_file() and p.suffix.lower() in {".py", ".md"}}
    names = ["presentation.pptx", "presentation.pdf", "template_spec.json", "format_compliance.json",
             "page_diff.md", "export_check.json", "result.json"]
    artifacts = {n: identity(out/n) if (out/n).exists() else None for n in names}
    fmt, spec = ctx.get("format_compliance") or {}, ctx.get("spec") or {}
    report = ["# version_history — 构建记录与回退路径", "",
              f"生成于 {now()}，案例 {ctx.get('case_id')}，运行秒数 {(ctx.get('runtime') or {}).get('seconds')}。",
              "", "## 1. 版本链", ""]
    report += _table(["版本","形态","关键改动","证据"], [
        ["v0","输入与接口骨架","先保存案例标识和部分结果","result.json"],
        ["v1","可编辑演示稿","绑定版式、填充占位符并附逐页引句","presentation.pptx、content_map"],
        ["v2","装配后的核验","回读版式、导出件和来源并记录回退路径","模板规格、格式合规、逐页差异和导出记录"]])
    report += ["", "## 2. 构建机制与验证", ""]
    report += _table(["序号","检查对象","处理方式","核对位置"], [
        [1,"起始稿装配","--deck 指定底包","editable_source.template.path"],
        [2,"PDF 文件路径","将导出目录转换为绝对路径","export_check.pdf"],
        [3,"主题字体","分别读取西文、东亚和复杂文字字体节点","template_spec.theme_fonts"],
        [4,"页码序列","检查实际写入页码的页面","compliance_checks.batch_consistency"],
        [5,"正文与页脚","分别计数字号阶梯和自由文本框","compliance_checks"],
        [6,"全册核验","对照模板、逐页内容与实际导出件",f"本次格式检查通过 {fmt.get('passed',0)}/{fmt.get('total',0)} 项"]])
    report += ["", "## 3. 产物摘要", ""]
    report += _table(["文件","字节","sha256 前16位"], [(n, v["bytes"] if v else "—", v["sha256"] if v else "—")
                                                 for n,v in artifacts.items()])
    report += ["", "## 4. 回退路径", "",
               f"保护清单共 {len(spec.get('protected_parts') or {})} 项，见 template_spec.json。",
               "对照原模板逐个计算母版、版式、主题的摘要。自动保护会恢复漂移的部件，结果见 result.rollback。",
               "人工恢复时保留原模板，按 protected_parts 找出偏移部件，从原模板读取原始字节，再用相同输入运行 scripts/main.py。",
               "在 format_compliance.json 检查 CI-03 至 CI-05，并复核 export_check.json。页级内容与 PDF、预览需重新生成。"]
    return dict(_write(path, report), versions=["v0","v1","v2"], package_files=inventory,
                artifacts=artifacts, rollback=spec.get("rollback_note", "auto guard + manual rerun"))
