---
name: paper-to-academic-ppt
description: >
  从实际科研论文出发，在指定模板上制作可以逐页查证、原生可编辑的学术 PPTX，并生成 deck.pdf、
  slides.md 演讲大纲和 result.json 证据映射。运行环境探针，测量模板，提取高清论文图表，编程制稿，
  用 LibreOffice 导出并交叉检查三类文件。用于 Bohrium 论文转学术 PPT、会议报告、组会精读、
  开题或毕业答辩，也用于修改已有的起始 deck。
---

# 论文转学术 PPT

## 0. 成品必须同时满足四个条件

把摘要或正文逐段贴到幻灯片上会掩盖研究问题。编造结果、更换单位或混淆基线又会让观众误判发现。检查典型的版面故障，包括字号缩到 12 pt 以下、图文互压、母版页脚被挡。每页还须能查回论文，指出这条证据出现在哪里。用 **Assertion-Evidence（断言与证据）** 组织页面，把论文报告的事实和基于事实的推断分别登记，并用程序交叉核验。

1. **讲得通。** 由背景和缺口（Hook & Gap）引出方法（Method），用图表陈述关键证据（Evidence，每图表支撑一个主张），继以讨论和局限（Discussion & Limitations），最后给出结论与展望（Conclusion）。根据听众和报告时间调整技术深度及各部分页数。
2. **分得清。** 一页只讲一个主张，主标题直接表达结论。每页 2–4 个可讲述的短要点，单条不超过 25 个中文字或 15 个英文词。正文字号至少 14 pt。图文并用时必须分栏，避免把长段落塞进页面。
3. **找得回。** 页上的结论、数值和图表都要经 `evidence_id`（如 `[E001]`）定位到确切来源。记录 PDF 物理页、印刷页、章节、图号、表号或公式号及精确短引文。`reported` 表示作者明确报告，`inferred` 表示综合证据所得。
4. **用得上。** 继承真实模板的母版与占位符，生成原生可编辑的 `deck.pptx`，高清图等比缩放、表格保留原生结构。有起始稿时就地修改。将稿件导成 `deck.pdf` 再转图逐页核查，并用标准库脚本核验结构与证据引用达到 100% 闭合。

## 1. 先看实际输入，再解决约束冲突

1. 若有 `/input/case.json`，读取 `case_id`、论文和补充材料、模板和起始稿路径，以及 `output_contract`、`max_slides`、`audience`、`duration_minutes` 和 `language`。受众可以是学术同行、跨学科听众或答辩评委，语言可能为中文、英文或双语。
2. 若有 `/input/task.md`，逐项提取任务动作、格式、指定的重点章节与禁止项。路径和参数都必须在实际输入中核实。
3. 对真实 `template.pptx` 执行模板测绘。读取 Slide Master、Slide Layouts 和每一布局中的占位符 `idx`、`type`、`name`、`left`、`top`、`width`、`height`。
4. 若给了 `starter_deck.pptx`，统计已有页数，标出封面、致谢等固定页，并确定原页编辑和新增页的具体位置。
5. 逐份检查论文 PDF 和补充材料的文本层、物理页数、公式和图表位置及清晰度。

优先遵守 `case.json` 的 `output_contract`，然后依次遵守 `task.md` 明确规定、`case.json` 通用参数和本 Skill 的默认规则。冲突时执行约束更严格或更具体的一项。例如任务说要 12 页，但 `max_slides=10`，则收敛到 10 页。把冲突及取舍同时写入 `uncertainty.conflicts` 和 `change_record`。

## 2. 运行目录与交付目录

`/app/work/` 用于环境报告、模板测绘数据、提取的论文文本、高清裁图和页预览 PNG。交付目录默认为 `/app/output/`，具体以 `case.json` 与 `output_contract` 为准。中间文件严禁进入交付目录。

| 正式文件 | 用途 |
|---|---|
| `/app/output/deck.pptx` | 可编辑的演示源稿 |
| `/app/output/deck.pdf` | 从该源稿实际导出的预览 |
| `/app/output/result.json` | 元数据、逐页主张及证据对应关系，遵守 `references/output-schema.md` |
| `/app/output/slides.md` | 依 `templates/slide-outline.md` 编写的可读大纲与演讲备注 |

## 3. 八个步骤必须依次执行

每一步使用对应工具或下面规定的方法，保留可核查的中间产物。

### Step 1 检查运行环境与输入

运行 `python scripts/inspect_env.py -o /app/work/env_report.json`。核实 `python-pptx`、PyMuPDF（`pymupdf` / `fitz`）、`pdfplumber`、`pypdf`、`Pillow`、LibreOffice（`soffice`）和 `pdftoppm` 的可用情况和版本，以实际探测为据。运行 `python scripts/inspect_template.py <template.pptx> -o /app/work/template_map.json`，按测出的版式名、索引、占位符编号和英寸边界安排对象。

主论文、补充材料、模板、起始稿分别登记为 `P1`、`P1-SUPP`、`T1`、`D1`。查看文本能否提取，检查扫描、加密、缺页以及表格或公式乱码。低清和不可读内容须立即写入 `sources` 和 `uncertainty.uncertain`。提取失败只能说明读取受限。

### Step 2 按听众与时长重构论文主线

- `research_question` 写清论文回答的科学或工程问题。
- `background_gap` 说明现有方法遇到什么困难，标明哪些是作者指出、哪些由材料归纳。
- `methods` 涵盖机制、架构流程、实验设置、数据集、超参数和对照基线。
- `key_evidence` 提取支撑主结论的定量与定性证据，同时登记 `Fig. X`、`Table Y`、`Eq. Z`、原始数字、单位和比较对象。
- `conclusions` 和 `limitations` 区分作者明确结论、作者声明的局限及执行者识别的适用边界，保留论文原有结论强度。

≤5 分钟的短报告约 5–7 页。标题、问题与动机、核心方法各 1 页，关键主实验对比 2–3 页，结论与局限 1 页，删减辅助消融和背景铺垫。10–15 分钟安排约 10–14 页，增加 1–2 页方法拆解，讲清主实验、关键消融或机制分析、限制与未来工作。面向评审或答辩时，应保留基线是否公平、统计显著性（p-value、95% CI、std）、失效案例和适用边界。

### Step 3 确定每页唯一主张

每页指定唯一 `claim`，内容页的 `title` 必须写成断言句。标题示例为“32k 长文本中，分层块路由将峰值显存降低 46.2%（Table 1）”。禁止仅以“实验结果”之类的栏目作标题。

`key_points` 限 2–4 条，按中文 12–28 字、英文 8–16 词写成短语，保留指标、数值、单位和基线。关键 Fig. 或 Table 页优先选可容纳两区的版式，正文居左图居右或图上文下，不能互相遮挡。若超出 `max_slides`，依贡献合并次要消融和辅助分析，或置于对应主实验页的 `speaker_notes` 备答，必须满足上限。

### Step 4 建立两类证据并取真实图表

在 `evidence` 数组中为每个论据分配唯一的 `evidence_id`，从 `E001`、`E002` 等编号开始。填写 `source_id`、`claim`、`kind`、`anchor` 与 `interpretation`。在锚点中填写 `page`、`section`、相关的 `figure` / `table` / `equation`，并在 `quote` 保存准确的短引文。对于 `kind == "inferred"` 的跨图或跨段结论，必须在 `depends_on` 列出相关 `reported` 证据 ID，在 `reasoning` 解释归纳过程。

根据 `fitz`、`pdfplumber`、`Pillow` 的可用性，从 PDF 对关键 Fig. 裁切或渲染 200–300 DPI 的 PNG，存入 `/app/work/figures/`，记下原始像素宽度和高度。方法架构图只用于解释机制，性能结论引用实测实验图表；逐项核对 Baseline 与本文结果的归属。

### Step 5 为演讲者写三段互补备注

每页的 `speaker_notes` 使用口语化的学术表达，按 `templates/slide-outline.md` 包含三个部分。

1. **【衔接与开场】** 交代上一页留下的问题，过渡到本页结论。
2. **【深度解读】** 讲清图表或公式背后的机理和因果，禁止照读页面 `key_points`。
3. **【Q&A 预判】** 预备评委或听众可能追问的条件、样本量和局限，用 `[E00X]` 指向凭据。

### Step 6 在真实模板中编程生成 deck.pptx

从 `template_map.json` 选实际 `layout_index` 和 `placeholder.idx`，填写标题、正文、图片和页脚，把讲稿写入 `slide.notes_slide.notes_text_frame`。保护母版背景、单位 Logo、页码占位符和主题色。仅当模板缺合适双栏时，才用通用内容布局自行划出正文框与图片区，左右边距至少 0.6 in、上下至少 0.55 in，详见 `references/pptx-layout-rules.md`。

对文本框显式设置 `text_frame.word_wrap = True`。一级正文以 15–18 pt 为宜，硬下限 14 pt。用 `scale = min(box_w / img_w, box_h / img_h)` 统一缩放宽高，图片居中。超过 6 行 × 5 列的大表应提取核心对比行，用原生 `python-pptx` 表格表达，并指出原文完整 Table X 的位置。若给了 `starter_deck.pptx`，直接加载起始稿对象，在指定页的现有占位符上修改，保留原版式。

### Step 7 真导出，再逐页看渲染

确认有 `soffice` 时，运行 `soffice --headless --convert-to pdf /app/output/deck.pptx --outdir /app/work/`，核实生成成功后将文件移到 `/app/output/deck.pdf`。若有 `pdftoppm` 或 `fitz`，逐页转为 150 DPI 的 PNG，置于 `/app/work/preview/`。

查看所有页面，检查出框文字、母版页脚或 Logo 被遮盖、图片丢失或畸变、图压字，以及字体缺失造成的异常换行或乱码。字体替换写入 `change_record`。发现重叠或出框，要精简文案或调整框体坐标，再制稿、导出并复核。

### Step 8 校验三端，终审交付

在结果 JSON、Markdown 讲稿和演示源稿上依次执行以下命令，全部必须返回 0。

```bash
python scripts/validate_result.py /app/output/result.json --case /input/case.json
python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json
python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json
```

校验通过后，再按 `references/quality-checklist.md` 和 `references/scoring-rubric.md` 核查内容与成品质量。确认 `/app/output/` 只含正式交付物。

## 4. 无法完成时怎样记录

扫描页缺文本层、公式图分辨率不足、缺少 `python-pptx` 或 LibreOffice 时，必须按 `references/exception-handling.md` 处理。在 `status` 中标明 `partial` 或 `failed`，并填写 `status_reason`、`uncertainty`、`change_record`。严禁编造数字、引文、软件版本、运行日志、评测分数或导出件；没有实际渲染时明确记录“未执行渲染”。

## 5. 随附资源

- `references/output-schema.md` 给出结果字段、类型和证据规则。`references/pptx-layout-rules.md` 给出字号、空间、双栏和溢出控制。
- `references/quality-checklist.md` 核查四项交付要求。`references/scoring-rubric.md` 用于量化自评与互评。`references/exception-handling.md` 处理输入、模板、渲染和表述限制。
- `templates/slide-outline.md` 定义逐页大纲与三段讲稿。
- `scripts/inspect_env.py` 以标准库探测依赖。`scripts/inspect_template.py` 提取母版、布局与占位符边界。
- `scripts/validate_result.py` 核对 JSON 结构及证据关系。`scripts/validate_notes.py` 交叉核对 Markdown 与 JSON 的页序、引证。`scripts/validate_pptx.py` 检查实际页数、标题、占位文本和溢出风险。
