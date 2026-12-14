# 用 Transformer 原论文练习证据定位

本例取自 Vaswani 等人 2017 年的 *Attention Is All You Need*（arXiv:1706.03762v5）。它与 HBRA 的六页合成示例配套，展示同一指标在论文中出现两个数值时如何回到原文核对。平台另有 3 个固定案例，须在评测时按各自输入生成报告。

## 论文主线

| 字段 | 在这篇论文中记录的内容 |
|---|---|
| research_question | 序列转导的骨干是否可以完全由注意力构成，去掉递归与卷积？ |
| background_gap | 循环依赖限制训练并行度。此前的注意力通常附着在循环网络上，缺少单靠注意力达到领先水平的证据。 |
| methods | 对比 Base 和 Big Transformer。在多头自注意力中加入位置编码、残差连接和层归一化，并在 WMT14 英德和英法翻译任务中测量。 |
| key_evidence | newstest2014 的英德 BLEU 为 28.4；英法在摘要及 Table 2 中为 41.8。Big 模型使用 8 张 P100 训练 3.5 天。 |
| conclusions | 在报告的翻译设置中，纯注意力骨干取得当时领先的结果，能并行训练且用时更短。 |
| limitations | 这份讲解聚焦标准机器翻译评测；正文没有给出所有训练、推理细节。 |

## 五页大纲

| 页号 | 角色 | 页级主张 | 图表线索 | 证据 |
|---|---|---|---|---|
| S01 | background | 序列递归限制并行计算 | 无 | E001 |
| S02 | method | 多头自注意力承担循环网络原先的建模任务 | Fig. 1，架构示意图 | E003 |
| S03 | result | 英德翻译在纯注意力模型下达到 28.4 BLEU | Table 2 | E006 |
| S04 | result | 使用 8 张 P100 的训练用时为 3.5 天 | Table 3 的 Big 配置，训练时间见 §6.1 | E008 |
| S05 | conclusion | 实验支持更快的纯注意力序列骨干 | 无 | E010 |

## 同一指标在原文中有两个值

英法 BLEU 有明确的来源冲突。摘要与 Table 2 给出 41.8，§6.1 的叙述却给出 41.0。页面按摘要与表格展示 41.8，同时把 §6.1 的 41.0 写入本页 speaker_notes 和 uncertainty.conflicts，注明选用表值的依据，让读者查回两处原文。异常处理规则见 references/exception-handling.md。

数值、单位和配置应与 anchor.quote 中的原文相符，例如 28.4 或 3.5 天与 8 张 P100 的组合。论文直接报告的数字记为 reported；由效率及质量结果综合得到的结论记为 inferred，并在 depends_on 中列出支撑它的证据 ID。[论文特定版本](https://arxiv.org/pdf/1706.03762v5)
