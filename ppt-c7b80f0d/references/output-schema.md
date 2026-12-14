# result.json 字段与约束

在 `/app/output/result.json` 记录实际案例的结果。首先执行 `case.json` 内的 `output_contract`，其次执行 `task.md` 的明确指令，余下按本文件的默认结构。

## 1. 顶层记录

| 字段 | 类型和必填条件 | 内容 |
|---|---|---|
| `case_id` | 必填，非空字符串 | 原样使用 `/input/case.json` 提供的案例标识。 |
| `status` | 必填，枚举 | 仅可取 `success`、`partial`、`failed`、`stuck`。 |
| `status_reason` | 字符串，非 success 时必填且非空 | 写清缺失的材料或结果、为何降级及建议由人接手的环节。 |
| `result` | 必填，对象 | 汇报目标、论文主线、页设计及输出文件。 |
| `evidence` | 必填，数组 | 收集页级论据，只有任务彻底失败时可留为 `[]`。 |
| `uncertainty` | 必填，对象 | 含 `not_reported`、`uncertain`、`inferred`、`conflicts` 四个数组。 |
| `sources` | 必填，数组 | 登记实际访问过的输入及可读情况。 |
| `change_record` | 必填，数组 | 登记取舍、删并页、模板降级与实际渲染检查。 |

## 2. 汇报及幻灯片

以下为 `result` 的字段样式。示意中受众为学术同行，时长 10 分钟，最多 10 页。

```json
{
  "task_type": "paper_to_ppt",
  "audience": "学术同行",
  "duration_minutes": 10,
  "max_slides": 10,
  "narrative_outline": {
    "research_question": "本研究实际回答的问题",
    "background_gap": "现有工作的局限与本文切入点，并标明归纳或作者原话",
    "methods": "方法架构、实验条件、数据集和对照基线",
    "key_evidence": [
      {"ref": "Fig. 2 / Table 1", "claim": "该图或表支持的定量或定性判断", "evidence_refs": ["E003"]}
    ],
    "conclusions": "保留作者明确结论的强度",
    "limitations": "作者陈述的限制与执行者另行识别的适用边界"
  },
  "slides": [],
  "deck_file": "deck.pptx",
  "render_file": "deck.pdf"
}
```

`slides` 按放映顺序记录，每项只陈述一个主张，以下字段均必填。

| 字段 | 类型 | 填写方式 |
|---|---|---|
| `slide_id` | string | 依次编号，如 `S01`、`S02`，不得重复。 |
| `role` | enum | 取 `title`、`background`、`method`、`result`、`discussion`、`conclusion` 之一。 |
| `title` | string | 填实际页标题，内容页直接给出本页结论。 |
| `claim` | string | 填本页唯一主张，意思与标题一致，可以写得更充分。 |
| `key_points` | array[string] | 以 2–4 个短语支撑主张，封面或致谢页可作副标题信息。 |
| `figures_tables_refs` | array[string] | 写原论文编号，例如 `["Fig. 2", "Eq. (3)"]`，没有引用填 `[]`。 |
| `evidence_refs` | array[string] | 放证据编号，例如 `["E003", "E004"]`，封面可填 `["E001"]`。 |
| `speaker_notes` | string | 现场讲稿覆盖过渡、解读、Q&A 备答，避免照读要点。 |
| `layout_ref` | string | 填实际使用的模板布局名，如 `Title and Content` 或 `Two Content`。 |

## 3. 证据项

```json
{
  "evidence_id": "E001",
  "source_id": "P1",
  "claim": "可在原文单独核查的一条主张",
  "kind": "reported",
  "depends_on": null,
  "reasoning": null,
  "anchor": {
    "page": 5,
    "printed_page": "1024",
    "section": "3.2 Main Results",
    "figure": "Fig. 2",
    "table": null,
    "equation": null,
    "quote": "源文短引，数字和单位保持原样"
  },
  "interpretation": "解释该条目支撑的页级结论、成立前提和外推边界"
}
```

整份文档中的 `evidence_id` 唯一，推荐 `E001`、`E002` 顺序编号。`slides[*].evidence_refs` 和 `narrative_outline.key_evidence[*].evidence_refs` 使用的每个编号都须在 `evidence` 中定义。

`kind` 只有两个值。作者明确写出的事实、测量或结论填 `reported`。综合多处材料得到的比较或趋势填 `inferred`，同时填写非空的 `depends_on` 证据 ID 数组和非空的 `reasoning` 说明。每一项都须有对象型 `anchor`。其中物理页 `page` 为整数，章节 `section` 可用编号或名称；至少一项非空。

## 4. 区分证据边界

```json
{
  "uncertainty": {
    "not_reported": ["P1 §4 没有报告超参数 X 的敏感性分析。"],
    "uncertain": ["Fig. 3(b) 清晰度有限，可识别上升趋势，具体读数无法确认。"],
    "inferred": ["[E007] 根据 Table 1 和 Table 3 推得低资源条件下延迟约降低 35%。"],
    "conflicts": ["task.md 指定 12 页，case.json 的 max_slides=10，按上限安排 10 页。"]
  }
}
```

## 5. 来源和变更

`sources` 的一条记录形如 `{"source_id":"P1","path":"/input/paper.pdf","type":"paper","readable":true,"notes":"物理页共 12 页，文本层可读"}`。可选 `type` 为 `paper`、`supplement`、`template`、`deck`、`external`。

`change_record` 记录步骤及其理由。例如 `{"step":"slide_budgeting","reason":"报告限时 8 分钟，辅助消融 Table 4 移至 S07 的备注。"}`。
