# 交付前逐项核验

落实主 Skill 第 0 节四项标准，对照实际输入、演示源稿、PDF、证据 JSON 和讲稿打勾。

## 讲得通

- [ ] 听众能顺着背景与问题、方法、证据、讨论与局限、结论的顺序理解贡献，每页服务于这条主线。
- [ ] 主结论与支撑细节有层次。页数和技术深度适合 `case.json` 指定的 `audience` 与 `duration_minutes`。
- [ ] `narrative_outline` 写全科学问题、背景缺口、方法、关键证据、结论和限制。
- [ ] 已区分作者结论和 Agent 的归纳，每项结论都限定在实验支持的范围内。

## 分得清

- [ ] 每页只有一个 `claim`，内容页的 `title` 直接表达它的结论。
- [ ] `key_points` 为 2–4 个可讲述的短句或短语；正文至少 14 pt，长段已经提炼。
- [ ] 图文页采用左右两栏或上下分区，避免相互遮挡，保护母版页脚与 Logo。
- [ ] 全稿在 `max_slides` 以内。多余内容已经合并或移至 `speaker_notes`。

## 找得回

- [ ] 每页结论和图表都可用 `evidence_refs`（例如 `[E001]`）查回原文页码、章节、图/表/公式编号和短引文。
- [ ] 按论文逐一核对数值、单位、CI/std 等统计信息和实验前提，归属准确。
- [ ] 已区分方法示意图（Schematic）与实测数据图（Empirical Plot），也已分别标出本方法和基线的结果。
- [ ] 核对 `reported` 与 `inferred` 标签，每项推断都具备 `depends_on` 和 `reasoning`。
- [ ] `slides.md`、`result.json`、`deck.pptx` 的页序、标题、证据 ID 三者一致。

## 用得上

- [ ] `deck.pptx` 复用输入的母版、版式占位符、配色、字体层级和页脚。有起始稿时在其原页编辑。
- [ ] 已导出 `deck.pdf`，逐页检查没有文字越界、图片变形、字体乱码或崩版。
- [ ] 已将口语化的 `speaker_notes` 写入每页的 `slide.notes_slide` 和 `slides.md`，内容补充讲解，避免复读屏幕。
- [ ] 中间材料留在 `/app/work/`，交付目录 `/app/output/` 只收正式结果。

## 程序校验

以下三条均须返回退出码 0。

- [ ] `python scripts/validate_result.py /app/output/result.json --case /input/case.json`
- [ ] `python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json`
- [ ] `python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json`
