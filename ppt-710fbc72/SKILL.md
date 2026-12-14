---
name: academic-template-fit
description: 将科研材料或起始学术幻灯片适配到指定 PPTX 模板。用真实母版、版式和占位符生成原生可编辑演示文稿，并交付页级来源、模板落点对账、五维对照及真实渲染预览。适用于有模板或格式约束的学术 PPT 任务。
---

# 学术幻灯片模板适配

先打开 `/input/case.json` 和 `/input/task.md`。把 case_id 和 output_contract 的每个字段保留到 `/app/output/result.json`，以 in_progress 写盘。从 `/input` 中定位实际起始演示稿、目标模板、论文、图表和约束。记录受众、时长、页数、字号下限和图号要求。正式材料以真实文件为准。工作文件放在 `/app/work`，完成一个阶段便更新结果。每次改写后核对所有原合同字段是否仍在。先走完各阶段，再逐页打磨。到约 48 次请求或 700 秒时，用剩余时间保存已有 PPTX、报告和未完成项。

## 读模板与材料

脚本根目录为 `/skills/weekly-skill/scripts`。在本地用本目录的 `scripts`。需要 Python 3.8+。标准构建依赖 python-pptx 1.0+ 和 Pillow，原 PDF 图块抽取用 PyMuPDF，导出用 LibreOffice 或 Windows PowerPoint，以及 Poppler、MuPDF、Ghostscript 或 PyMuPDF。

```bash
SCRIPT=/skills/weekly-skill/scripts
python "$SCRIPT/probe_template.py" "$TEMPLATE" --out /app/work/template_report.json
python "$SCRIPT/extract_pdf.py" "$PAPER" --outdir /app/work/extracted
```

- 用探查结果的真实母版、版式名称、占位符索引、几何尺寸、主题色和 major/minor font 决定页型。探查失败时用默认布局建立可用副本，并登记降级原因。
- 直接读取原 PDF 及其页码。PyMuPDF 抽图入口提供逐页图块清单及字数，读取正文可直接调用 `page.get_text("text")`。扫描件用 OCR 或整页渲染并核对出处。文本、可编辑 PPTX 和表格从相应文件读取。图块失效时可取可靠的原页区域或整页，并在证据中记 `figure_mode=page_render`。
- 改稿任务先读取起始 PPTX 的实际文本、现有图表、关系和备注。计划逐页标明重复、合并、拆页等改动以及对应原页。保留任务要求保留的内容及原有图表可编辑性。根据要求使用目标模板布局，避免把模板示范页误算为正式演示页。构建器会保留源模板中的既有页面。发现这些页面需要保留、替换或剔除时，在页计划和变更报告中明确说明，并对照任务的页数与起始稿约束。

## 页计划与来源

在 `/app/work/deck.json` 写 `deck_meta` 和 `slides`。每页有 `no, role, layout, title, notes`，按需包含 `subtitle, bullets, columns, table.rows, figure, title_size, body_size`。页型为 `title, section, bullets, bullets+figure, two-col, table, figure, closing, blank`。图对象为 `{path, caption, source_locator}`，路径可从工作目录直接打开。优先按问题、方法、主要结果、限制、结论形成顺序。超页数限制时合并方法细节，保留主要结果及限制并登记取舍。每页备注尽量 40–600 字，包含对应证据、串场和解释，避免复读页中文字。

将 `evidence_map.jsonl` 写成每行一个 `{slide_no, claim, type, locator, quote, figure_mode}`。百分比、小数和单位按原始文本核对，图表保留编号和来源，无法核实的结论写入 uncertainty。表格行用字符串保留显示精度与单位。视觉内容按原图等比适配，图表嵌入后打开核对实际效果。

## 双份构建与核验

```bash
python "$SCRIPT/pptx_build.py" /app/work/deck.json /app/output/deck.pptx "$TEMPLATE" --report /app/work/template_report.json --log /app/output/layout_log.json
python "$SCRIPT/pptx_build.py" /app/work/deck.json /app/work/baseline.pptx --log /app/work/baseline_log.json
python "$SCRIPT/fit_audit.py" /app/output/deck.pptx --deck /app/work/deck.json --report /app/work/template_report.json --baseline /app/work/baseline.pptx --log /app/output/layout_log.json --out /app/output/fit_audit.json
python "$SCRIPT/pptx_verify.py" /app/output/deck.pptx /app/work/deck.json --evidence /app/work/evidence_map.jsonl --out /app/output/verify_report.json
python "$SCRIPT/render_preview.py" /app/output/deck.pptx --outdir /app/output/previews
```

- 目标稿填入模板原生占位符。模板字体交给主题继承，显式覆盖仅用于案例要求的字体。强调色取探查获得的主题 Accent。缺少适用占位符时使用原生文本框，单独标明继承层级。缺 python-pptx 时仍可用标准库构建可编辑稿，登记继承降级。
- 默认先估算中英字符行宽，用 18→16→14→12→11→10 pt 阶梯。案例字号限制高于默认下限时，压缩前检查并重排。出现 trim 或明显挤压时，按证据优先级压缩文字或重新分页，再跑校验。图、图注和表格在渲染件中核查是否可读。
- 同一页计划另做无模板基线。对账 `format_fit` 逐页读取版式、字体、配色和文字落点，`inheritance` 记录母版、版式、占位符与文本框，`diff` 对照标题、正文、字号、颜色、版式。`audit_gate` 区分是否真正执行。对照量只反映本案例的模板适配变化。
- 按 `verify_report.json` 回查页数、正文、备注、图像、形状边界和证据。未提供 evidence 时检查标 skipped。某页无记录时失败，数值未在同页 quote 出现时登记警告并回到原文核查。自动检查只覆盖可见文本和文件结构，对原稿、字体回退和科学结论仍要逐页复查。
- 导出后按实际 PDF 页数、PNG 和源 PPTX 页数核对。打开至少一页图文页和一页表格页。确认 PDF 和 PNG 齐备后把 PDF 复制到 `/app/output/deck.pdf`。导出缺失或文件不一致时保存 PPTX，注明具体状态及原因。

## 逐步填写结果

在 `/app/output` 保存 `deck.pptx`、`deck.pdf`、`previews/`（成功时）、`deck.v1.json`、`evidence_map.jsonl`、`template_report.json`、`layout_log.json`、`fit_audit.json`、`verify_report.json` 和 `result.json`。将 `fit_audit.json` 的 format_fit、inheritance、diff 分别填入 `format_fit_table`、`inheritance_chain`、`slide_diff`。内嵌证据行，并交付 `font_color_layout_mapping`、`gain`、`render`、`verification`、`degrade_chain`、`uncertainty`、`changelog`。gain 读取实际 fit_match_rate、diff_changed_pages 和对账未达页数。保留 case_id 以及规定的原字段名和嵌套结构。附件路径必须指向实际交付文件。

状态使用 complete、partial、failed、blocked，分别表示关键链路完整、有可评部分、运行失败无可用件或输入阻塞。若模板、证据或渲染检查未执行，说明缺口与影响，再保存结构化结果。
