# slides.md · 汇报大纲和讲稿

本大纲按 `/app/output/deck.pptx` 的实际页序填写，并与 `/app/output/result.json` 一致。形如 [E001] 的证据编号须在 JSON 的 `evidence` 数组中找到对应条目。

## 1. 论文五段式主线

- 研究问题（Research Question）　{research_question}
- 背景缺口（Background & Gap）　{background_gap}
- 方法（Methods）　{methods}
- 关键论据（Key Evidence）　{key_evidence_summary}
- 结论（Conclusions）　{conclusions}
- 限制（Limitations）　{limitations}

## 2. 按放映顺序填写

### S01 {封面标题或内容页的结论式标题}

- 叙事角色　`{role}`，可取 `title`、`background`、`method`、`result`、`discussion` 或 `conclusion`。
- 所用布局　`{layout_ref}`
- 本页主张　{claim}
- 页面要点（2–4 条短语）
  1. {第一条，保留指标、数值及单位}
  2. {第二条}
- 涉及图、表或公式　{Fig. 1 / Table 1 / Eq. (2) / 无}
- 支撑证据　[E001], [E002]
- 演讲备注（Speaker Notes）
  > **【衔接与开场】** {承接上一页，说明为何接着讲此问题。}
  >
  > **【深度解读】** {以口语解释证据或机制，补充屏幕要点背后的原因。}
  >
  > **【Q&A 预判】** {备答有关边界、样本量或基线公平性的问题，指向 [E00X]。}

<!-- 每张实际幻灯片重复此段，顺延编号为 S02、S03，直至 SNN。 -->

## 3. 证据的适用范围

- 未报告（Not Reported）　{论文未交代的条件或实验细节}
- 不确定（Uncertain）　{扫描页、低清位图或歧义表述引起的限制}
- 归纳（Inferred）　{综合多处原文得到的判断，列关联证据 [E00X]}
- 冲突（Conflicts）　{输入约束矛盾，或正文编号与图表不符}

## 4. 模板、导出和检查

- 材料来源　{论文 PDF 路径及页数，模板和起始稿路径}
- 渲染检查　{LibreOffice 版本、实际执行的命令和逐页视觉检查结果，未执行时写明}
- 设计取舍　{页数如何收敛、布局如何降级及图表如何裁切}
