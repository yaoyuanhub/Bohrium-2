# 按需查阅的两个独立示范

## 合成短文与字段

以下是假想完成态的格式示意，未制作这里命名的文件，不能作为真实查验记录。输入 timing.txt 的 Match 节全文如下。

In one matched recording, the reference marked 20 boundaries. The detector matched 16 of those boundaries.

示意 case.json

```json
{
  "case_id": "speech-mini",
  "language": "zh",
  "paper": "timing.txt",
  "audience": "声学组",
  "max_slides": 2,
  "duration_minutes": 2,
  "output_contract": {
    "slides": "array",
    "task_type": "paper_to_ppt"
  }
}
```

调用语「为声学组做两分钟中文讲解，用原生小表解释能从这段材料得到的指标」。按 README 中的命令运行，跳过未提供的模板。S02 表注写“匹配 16 / 参考 20，召回 80% [E003]”，标题呈现结论，问答区说明局限。逐页记录见下，讲稿文件结构见 [讲稿骨架](data.md)。

示意 result.json

```json
{
  "case_id": "speech-mini",
  "status": "success",
  "status_reason": "",
  "result": {
    "task_type": "paper_to_ppt",
    "audience": "声学组",
    "language": "zh",
    "duration_minutes": 2,
    "max_slides": 2,
    "narrative_outline": {
      "research_question": "有多少边界被命中",
      "background_gap": "只看检测数不知覆盖率",
      "methods": "对同一录音的标注做匹配",
      "key_evidence": [
        {
          "ref": "Match",
          "claim": "本段召回率为80%",
          "evidence_refs": [
            "E001",
            "E002",
            "E003"
          ]
        }
      ],
      "conclusions": "召回八成",
      "limitations": "仅一段，未知误报"
    },
    "slides": [
      {
        "slide_id": "S01",
        "role": "title",
        "title": "一段录音的边界检测",
        "claim": "同一录音中人工标注20个边界",
        "key_points": [
          "人工边界作为定位参照",
          "同段录音核对检测命中数"
        ],
        "figures_tables_refs": [],
        "evidence_refs": [
          "E001"
        ],
        "speaker_notes": "【衔接与开场】听一段话，先问停顿有没有被找到。\n【深度解读】请看副标题，参考标注决定要找多少处。\n【Q&A 预判】共有几处？这段标了二十处。[E001]",
        "layout_ref": "Title Slide"
      },
      {
        "slide_id": "S02",
        "role": "result",
        "title": "这段录音的边界召回率为80%",
        "claim": "本段召回率为80%",
        "key_points": [
          "以人工标注的二十个边界为分母",
          "检测器匹配其中十六个真实边界"
        ],
        "figures_tables_refs": [
          "据 Match 自制计数表"
        ],
        "evidence_refs": [
          "E001",
          "E002",
          "E003"
        ],
        "speaker_notes": "【衔接与开场】现在数找到几处。\n【深度解读】先看命中行，再除以参考行的二十处，得到八成。\n【Q&A 预判】误报多吗？总预测数未知，不能推出精确率。[E002] [E003]",
        "layout_ref": "Title and Content"
      }
    ],
    "deck_file": "deck.pptx",
    "render_file": "deck.pdf"
  },
  "evidence": [
    {
      "evidence_id": "E001",
      "source_id": "P1",
      "claim": "同一录音中人工标注20个边界",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": null,
        "printed_page": null,
        "section": "Match",
        "figure": "",
        "table": "",
        "equation": "",
        "quote": "In one matched recording, the reference marked 20 boundaries."
      },
      "interpretation": "只涉及同一段录音的参考边界，不给出误报数"
    },
    {
      "evidence_id": "E002",
      "source_id": "P1",
      "claim": "检测命中其中16个",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": null,
        "printed_page": null,
        "section": "Match",
        "figure": "",
        "table": "",
        "equation": "",
        "quote": "The detector matched 16 of those boundaries."
      },
      "interpretation": "只涉及同一段录音的参考边界，不给出误报数"
    },
    {
      "evidence_id": "E003",
      "source_id": "P1",
      "claim": "本段召回率为80%",
      "kind": "inferred",
      "depends_on": [
        "E001",
        "E002"
      ],
      "reasoning": "16 ÷ 20 = 80%",
      "anchor": {
        "page": null,
        "printed_page": null,
        "section": "Match",
        "figure": "",
        "table": "",
        "equation": "",
        "quote": "The detector matched 16 of those boundaries."
      },
      "interpretation": "只涉及同一段录音的参考边界，不给出误报数"
    }
  ],
  "uncertainty": {
    "not_reported": [
      "误报数"
    ],
    "uncertain": [],
    "inferred": [
      "E003 由 E001、E002 得到，16/20"
    ],
    "conflicts": []
  },
  "sources": [
    {
      "source_id": "P1",
      "path": "timing.txt",
      "type": "paper",
      "readable": true,
      "notes": "纯文本仅有章节"
    }
  ],
  "change_record": [
    {
      "step": "内容",
      "reason": "两行计数支撑召回率，未推精确率"
    }
  ]
}
```

## 真实论文中的比较边界

Pedregosa 等，[Scikit-learn: Machine Learning in Python](https://www.jmlr.org/papers/v12/pedregosa11a.html)，JMLR 12，2011 年期刊版，正文与参考文献共六个 PDF 物理页。主线可以从接口一致性转到实际计算代价，最后用反例界定适用范围。以下编号只在本节使用。

- 「统一接口让调参结果仍可当作估计器」[E001]。物理第 4 页、印刷 2828，Model selection 段。区分调参过程与其后委托的预测操作。
- 「在 Madelon 上，不同算法的耗时排序会换位」[E002]。同页表 1 与第 5 节。支持向量分类两列 scikit-learn 和 shogun 依次为 5.2、5.63 秒，九簇 k-Means 分别为 1.34、0.68 秒。读同一行、保留秒和列名。表中横线是未实现，星号是一小时未收敛，均不能当作零耗时。不能拿时间排名推准确率。
- 「数组多次遍历限制了当时的聚类实现」[E003]。物理第 5 页、印刷 2829，k-means 段。实现解释不能直接外推到新版本。

以上位置未识别出同口径的数字冲突。独立假设变体如下，仅供学习冲突处理。假如摘要写 91% 而表格写 89%，先查是否分别为宽松和严格匹配。条件不同则标明条件按任务选。若两者条件相同且无勘误，显式在页上注明采用可核原表 89%，备注同时保留摘要 91% 及两个位置，在 conflicts 交代争议、采用依据和影响。无法选择时暂缓结论，不取均值。
