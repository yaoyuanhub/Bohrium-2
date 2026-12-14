# 从八页论文到六页报告的合成格式示例

本例的 HBRA 论文、模板、数值、引文和运行状态均为教学设定。它演示五分钟同行报告如何对齐 PPTX、逐页讲稿与证据记录，不代表评测案例或真实运行。

## 输入文件 /input/case.json

```json
{
  "case_id": "demo-hbra-2026",
  "paper_path": "/input/hbra_paper.pdf",
  "template_path": "/input/univ_academic.pptx",
  "max_slides": 6,
  "duration_minutes": 5,
  "audience": "同行专家",
  "language": "zh",
  "output_contract": {
    "task_type": "paper_to_ppt",
    "narrative_outline": "object",
    "slides": "array",
    "deck_file": "string",
    "render_file": "string"
  }
}
```

## 交付文件 /app/output/result.json

```json
{
  "case_id": "demo-hbra-2026",
  "status": "success",
  "status_reason": "",
  "result": {
    "task_type": "paper_to_ppt",
    "audience": "同行专家",
    "duration_minutes": 5,
    "max_slides": 6,
    "narrative_outline": {
      "research_question": "处理 32k 上下文时，能否通过动态块路由节约超过 40% 的显存，同时保留全注意力精度的 99%？",
      "background_gap": "论文 §1 将 32k 全注意力的 KV Cache 和激活显存开销描述为二次增长。固定窗口（如 StreamingLLM）难以检索相隔很远的内容。",
      "methods": "HBRA 先用池化摘要挑出 Top-k 语义块，再在块内部算精确注意力。四个长文本任务的对照包括 FlashAttention-2 与 StreamingLLM。",
      "key_evidence": [
        {
          "ref": "Table 1 & Fig. 2",
          "claim": "32k 推理时峰值显存由 28.4 GB 降到 15.3 GB（下降 46.2%），平均精度为全注意力的 99.4%。",
          "evidence_refs": [
            "E003",
            "E004"
          ]
        },
        {
          "ref": "Fig. 4",
          "claim": "在大海捞针任务中，动态路由的召回率为 98.5%，固定窗口为 64.0%。",
          "evidence_refs": [
            "E005"
          ]
        }
      ],
      "conclusions": "在已测的 8k–32k 序列上，研究将近乎减半的显存与高精度长程检索归纳为帕累托优势。",
      "limitations": "作者在 §5 说明高并发 batch_size > 16 的 CUDA 算子尚未融合。128k 表现属于读者发现的未测边界。"
    },
    "slides": [
      {
        "slide_id": "S01",
        "role": "title",
        "title": "分层块路由注意力 HBRA 支持 32k 长上下文推理",
        "claim": "交代研究问题，以及本次五分钟汇报的范围。",
        "key_points": [
          "以动态块稀疏注意力缓解长序列推理显存压力",
          "组会报告：5 分钟，共 6 页"
        ],
        "figures_tables_refs": [],
        "evidence_refs": [
          "E001"
        ],
        "speaker_notes": "【衔接与开场】今天看一个长文档推理问题：保留远处线索需要付出多大显存代价？五分钟里，我们先看如何路由到相关块，再看在四项任务中实际保留多少精度。",
        "layout_ref": "Title Slide"
      },
      {
        "slide_id": "S02",
        "role": "background",
        "title": "32k 推理的显存开销与固定窗口的长程检索能力难以兼顾",
        "claim": "全注意力面临二次开销，固定窗口会截断远距离信息。",
        "key_points": [
          "32k 全注意力单卡峰值达 28.4 GB（P1 §1）",
          "StreamingLLM 固定窗口检索召回为 64.0%",
          "希望根据语义选择历史块，避免直接截断"
        ],
        "figures_tables_refs": [
          "Fig. 1"
        ],
        "evidence_refs": [
          "E002",
          "E005"
        ],
        "speaker_notes": "【衔接】先看左侧 Fig. 1 所呈现的设计动机。【深度解读】保留所有历史需要 28.4 GB；只看局部窗口又会漏掉前文埋入的事实。【Q&A】显存对照采用 LLaMA-2-7B 与 FP16 [E002]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S03",
        "role": "method",
        "title": "粗筛语义块，再在块内精算注意力",
        "claim": "两阶段计算将全量的二次复杂度收敛到可控的 Top-k 块。",
        "key_points": [
          "每 64 个 token 池化为摘要，选择 Top-k 个块",
          "在选中块和局部滑动窗口中计算精确 Softmax",
          "可接入已有大模型微调，无须重做预训练（P1 §3.2）"
        ],
        "figures_tables_refs": [
          "Fig. 1(b)",
          "Eq. (2)"
        ],
        "evidence_refs": [
          "E001"
        ],
        "speaker_notes": "【衔接】既要看到远处，又不能处处精算，怎样分配计算？【深度解读】Fig. 1(b) 是机制示意而非性能曲线。低维摘要先找候选块，再在候选中计算精细权重。【Q&A】示例默认 B=64、k=16 [E001]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S04",
        "role": "result",
        "title": "32k 推理的峰值显存下降 46.2%，平均精度保留 99.4%",
        "claim": "在给定基线下，HBRA 改善了显存与任务得分的权衡。",
        "key_points": [
          "峰值显存 28.4 GB → 15.3 GB（−46.2%，Table 1）",
          "四任务均分 68.7，全注意力为 69.1，保留 99.4%（Fig. 2）",
          "相对同显存预算的 StreamingLLM（61.2）提高 7.5 pt"
        ],
        "figures_tables_refs": [
          "Table 1",
          "Fig. 2"
        ],
        "evidence_refs": [
          "E003",
          "E004",
          "E006"
        ],
        "speaker_notes": "【衔接】下面把路由设计放回实测坐标。【深度解读】右侧 Fig. 2 给出精度与显存的前沿：HBRA 得分接近全注意力，显存约减半。【Q&A】对比来自一张 A100-80G，batch_size=1 [E003]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S05",
        "role": "result",
        "title": "32k 大海捞针的 98.5% 召回支持长程路由",
        "claim": "动态选择历史块缓解了固定窗口检索不到远处信息的问题。",
        "key_points": [
          "平均召回 98.5%，全注意力为 99.2%（Fig. 4）",
          "固定窗口基线为 64.0%，动态路由保住关键事实",
          "端到端首字延迟 TTFT 相对全注意力加速 1.85 倍（Table 2）"
        ],
        "figures_tables_refs": [
          "Fig. 4",
          "Table 2"
        ],
        "evidence_refs": [
          "E005"
        ],
        "speaker_notes": "【衔接】综合得分接近，是否仍会丢失藏在长文中间的内容？【深度解读】Fig. 4 按埋入深度展示召回，HBRA 在 32k 内保持稳定。【Q&A】在这份合成消融中，取消局部窗口、仅保留块路由会使召回下降约 3.1% [E005]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S06",
        "role": "conclusion",
        "title": "单卡长文推理受益，高并发的算子融合仍受限",
        "claim": "总结 HBRA 的收益，限定在已有测量能支持的部署范围内。",
        "key_points": [
          "在 8k–32k 条件下，显存减少 46.2%，精度保留 99.4%",
          "batch_size > 16 尚无专门的 CUDA 融合（P1 §5）",
          "可进一步研究量化 KV Cache 与 128k 长度"
        ],
        "figures_tables_refs": [],
        "evidence_refs": [
          "E006",
          "E007"
        ],
        "speaker_notes": "【衔接】最后回到开场的部署问题。【深度解读】单卡长文档问答可以从这个设计中受益；换成高吞吐服务则须重新核算，大 batch 的内核尚未充分融合 [E007]。谢谢，欢迎讨论。",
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
      "claim": "HBRA 以 B=64 的池化块摘要选择 k=16 个相关块，并纳入局部滑动窗口。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 3,
        "printed_page": "3",
        "section": "3.2 Hierarchical Block Routing",
        "figure": "Fig. 1(b)",
        "table": null,
        "equation": "Eq. (2)",
        "quote": "We partition context into blocks of size B=64 and route top-k (k=16) blocks via mean-pooled anchors."
      },
      "interpretation": "连接 S01 与 S03 的机制说明；图示说明架构。"
    },
    {
      "evidence_id": "E002",
      "source_id": "P1",
      "claim": "FP16 的 LLaMA-2-7B 采用全注意力时，32k 长度的峰值为 28.4 GB。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 1,
        "printed_page": "1",
        "section": "1 Introduction",
        "figure": "Fig. 1",
        "table": null,
        "equation": null,
        "quote": "Standard full attention consumes 28.4 GB peak GPU memory at 32k sequence length on LLaMA-2-7B (FP16)."
      },
      "interpretation": "为 S02 的显存瓶颈提供基线。"
    },
    {
      "evidence_id": "E003",
      "source_id": "P1",
      "claim": "32k 的 HBRA 用 15.3 GB 峰值显存，论文报告比全注意力少 46.2%。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 5,
        "printed_page": "5",
        "section": "4.2 Main Results",
        "figure": null,
        "table": "Table 1",
        "equation": null,
        "quote": "At 32k context length, HBRA reduces peak GPU memory from 28.4 GB to 15.3 GB (-46.2%) on a single A100-80G (batch size = 1)."
      },
      "interpretation": "S04 的显存结论限定在 batch_size=1。"
    },
    {
      "evidence_id": "E004",
      "source_id": "P1",
      "claim": "HBRA 四项平均 68.7，全注意力为 69.1，StreamingLLM 为 61.2；相对全注意力保留 99.4%。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 6,
        "printed_page": "6",
        "section": "4.2 Main Results",
        "figure": "Fig. 2",
        "table": "Table 1",
        "equation": null,
        "quote": "HBRA achieves an average score of 68.7 across four benchmarks, retaining 99.4% of full attention (69.1) while outperforming StreamingLLM (61.2)."
      },
      "interpretation": "S04 的精度对照使用相同的四项任务。"
    },
    {
      "evidence_id": "E005",
      "source_id": "P1",
      "claim": "32k 检索的 HBRA 召回 98.5%，全注意力为 99.2%，固定窗口 64.0%；TTFT 加速 1.85 倍。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 7,
        "printed_page": "7",
        "section": "4.3 Retrieval & Latency",
        "figure": "Fig. 4",
        "table": "Table 2",
        "equation": null,
        "quote": "HBRA achieves 98.5% recall on 32k Needle-in-a-Haystack (vs. 64.0% for StreamingLLM) and 1.85x TTFT speedup."
      },
      "interpretation": "S02 用固定窗口作动机，S05 给出检索及延迟结果。"
    },
    {
      "evidence_id": "E006",
      "source_id": "P1",
      "claim": "在已测 32k 条件下，HBRA 兼顾近乎减半的显存和高精度。",
      "kind": "inferred",
      "depends_on": [
        "E003",
        "E004"
      ],
      "reasoning": "E003 的 46.2% 显存降幅与 E004 的 99.4% 精度保留率共同支持这个权衡判断。",
      "anchor": {
        "page": 6,
        "printed_page": "6",
        "section": "4.2 Main Results",
        "figure": "Fig. 2",
        "table": null,
        "equation": null,
        "quote": null
      },
      "interpretation": "S04 与 S06 的权衡判断来自多个实验数字。"
    },
    {
      "evidence_id": "E007",
      "source_id": "P1",
      "claim": "batch_size > 16 的训练或推理场景尚无优化的 CUDA 融合实现。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 8,
        "printed_page": "8",
        "section": "5 Limitations",
        "figure": null,
        "table": null,
        "equation": null,
        "quote": "Our current CUDA kernel is not yet fused for high-concurrency regimes with batch_size > 16."
      },
      "interpretation": "限制 S06 讨论的高并发适用范围。"
    }
  ],
  "uncertainty": {
    "not_reported": [
      "论文 §4 未报告 128k 长度下的延迟退化曲线。"
    ],
    "uncertain": [],
    "inferred": [
      "[E006] 根据 E003 与 E004 归纳显存和精度的帕累托取舍。"
    ],
    "conflicts": []
  },
  "sources": [
    {
      "source_id": "P1",
      "path": "/input/hbra_paper.pdf",
      "type": "paper",
      "readable": true,
      "notes": "8 页，文字及矢量图表可读。"
    },
    {
      "source_id": "T1",
      "path": "/input/univ_academic.pptx",
      "type": "template",
      "readable": true,
      "notes": "16:9，含四种标准版式。"
    }
  ],
  "change_record": [
    {
      "step": "slide_budgeting",
      "reason": "5 分钟、最多 6 页，因此用主实验和检索验证构成证据主线，省去次要超参数敏感性页。"
    }
  ]
}
```
