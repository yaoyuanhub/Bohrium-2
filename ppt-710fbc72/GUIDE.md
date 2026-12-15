# 依赖与接口

Python 3.10+。核心 OOXML 生成、内容核查使用标准库。实际导出需要 LibreOffice（soffice 在 PATH 或用 SOFFICE 指向可执行文件）和 Poppler（pdftotext、pdfinfo、pdffonts、pdftoppm）。建议预装 PyMuPDF 与 Pillow，以便 PDF 文字与图像检查、裁图及图片解码。缺少这两项可用 Poppler 和普通 PNG/JPEG。没有渲染器时仍保留 PPTX。执行时不联网、不安装依赖。命令在 Skill 目录执行，所有输入文件名相对 input。

```bash
python -B scripts/run.py prepare --input input --work work --output output
python -B scripts/run.py build --input input --work work --output output --plan examples/plan.json --seconds 240
python -B scripts/run.py audit --input input --work work --output output
```

最小示例使用新的三个并列目录。将真实 PPTX 模板复制成 input/template.pptx，将 examples/paper.txt 复制到 input/paper.txt，将 examples/case.json 复制为 input/case.json。示意输出为一页可编辑的 deck.pptx、deck.pdf、previews/page-001.png、result.json、checks.json 和 evidence_map.jsonl。实例是虚构材料，勿用于正式案例。输出目录为本案例专用，勿与输入或工作目录嵌套。

## 环境与复核

推荐 Python 3.11、LibreOffice 26.2、Poppler、PyMuPDF 1.27 和 Pillow。准备自己的环境时可从系统包管理器安装 libreoffice-impress、poppler-utils 及与目标模板一致的字体，再在独立环境执行 `python -m pip install -r requirements.txt`。评测时先探测预装工具，跳过安装。无 PyMuPDF 时文字核对依赖可运行的 pdftotext，无法分析 PDF 中的字色和嵌入字体。没有两种 PDF 读取后端时只交付可验证的部分。手工比较 template.json 中的主题字体、正文实际指定字体、PDF 字体和预览字形。缺字时优先使用工单允许且可嵌入的同语种字体，记录替代，保持原主题。

## 计划字段

- case_id 与案例完全相同。settings 可指定 target_template、start_deck、min_font_pt、slide_count、duration_seconds、required_slides（原始页号数组）、preserve_all、footer、numbering。工单已给出的参数优先。模板同时是起始稿时写 same_deck_as_template 为 true。物理页号、原幻灯片和文本行从 1 开始。
- slides 按最终顺序排列。每项给 id、action、seconds、claim、evidence，可选 layout_key（如 M1L2，取自 template.json）、require_slots（必须填入的 idx 列表）。新增页的 layout 可为 title、section、bullets、bullets+figure、two-col、table、figure、closing。字段为 title、subtitle、bullets、columns（两组文字数组）、table.rows、notes、body_size、title_size。避免将多类图表塞入一页。空间不足调整内容或版式，不降低规定下限。
- 示例 `{"id":"r","action":"edit","source_slide":3,"edits":{"2":"修订标题"},"seconds":60,"evidence":[{"source":"old.pptx","slide":3,"quote":"原句"}]}`。旧页内容由原始对象决定，不使用 new 的 bullets 重建。需要保留原背景设置 keep_background。原生表格、图表和图片可迁移，不直接替换图表内部数据。原页重复使用需 duplicate_reason。删页在根级 drop 数组写 slide、reason。默认不允许遗漏。复杂组、媒体、外链、动画和备注图形需专项人工复核。
- 示例 `{"source":"study.pdf","page":2,"bbox":[0.08,0.22,0.91,0.74],"caption":"原图题","source_locator":"Fig. 1"}`。这是 figure 对象，bbox 为原页左上至右下的归一化坐标。普通图片用 path 和 source_locator。证据中另给该图对应的文件、页码、原文。文字和 Markdown 按换页符分页，DOCX 按段落串接为 1 页，CSV/TSV 用 row，PPTX 用 slide，PDF 用 page。证据由 source、定位和 quote 构成。facts 每项含 metric、group、value、unit，可选 compare，术语尽量沿用原文。跨语言、倒装、图内读数、跨句语义需人工判断。
- 合同补充示意 `{"contract_values":{"review.audience":"实验室周会"}}`。按真实字段写点分路径。unknown 字段保留 null 并列入 unresolved_contract。禁止把未产出的路径写入结果。
- evidence_map.jsonl 按成稿页记录原文件哈希、引句、facts、表格行、图像来源及原生图表缓存。自动数值核验适合原文术语、简单同句比较及有明确顺序的成组数据，不做单位换算或推断因果。双栏按同一文本框首行绑定组名。扫描件、复杂跨句表格、公式、文本图像和引句不能直接定位的内容需复核并保留限制。
- 结果状态 complete 表示脚本检查未发现未决项。partial 表示保留成果和未决检查。blocked 是材料或模板阻塞，failed 是构建未完成。准备阶段不生成最终稿。render_check.json 记录逐页 PDF 文本与边界。export.json 绑定同批成稿和渲染哈希。page_diff.md 与 build.json 记录旧页映射和修改。
