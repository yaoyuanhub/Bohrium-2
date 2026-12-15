# 数据与讲稿

读取当前案例合同。下表定义默认字段及语义，嵌套结构不能扁平化成一篇摘要。案例要求新增字段时完整保留。未知字段不要擅自写成已核实值。

| 范围 | 默认字段或约束 |
|---|---|
| 顶层 | `case_id`、`status`、`status_reason`、`result`、`evidence`、`uncertainty`、`sources`、`change_record` |
| 状态 | success、partial、failed、stuck。成功时保留 status_reason 键并允许为空串，其他情况给出原因、实际缺口与可行后续操作 |
| 任务结果 | `task_type` 为 `paper_to_ppt`，另有 `audience`、`duration_minutes`、`max_slides`、`narrative_outline`、`slides`、`deck_file`、`render_file` |
| 主线 | `research_question`、`background_gap`、`methods`、`key_evidence`、`conclusions`、`limitations`。关键证据列表项含 `ref`、`claim`、`evidence_refs` |
| 页记录 | `slide_id`、`role`、`title`、`claim`、`key_points`、`figures_tables_refs`、`evidence_refs`、`speaker_notes`、`layout_ref`。页号 S01 起递增，角色取 title、background、method、result、discussion、conclusion |
| 证据 | `evidence_id`、`source_id`、`claim`、`kind`、`depends_on`、`reasoning`、`anchor`、`interpretation`。reported 可无依赖，inferred 写明依赖与可复核的推导说明 |
| 原文定位 | `page`、`printed_page`、`section`、`figure`、`table`、`equation`、`quote`。物理页或章节至少可定位一项 |
| 边界披露 | `uncertainty` 下保留 `not_reported`、`uncertain`、`inferred`、`conflicts` 四个数组，分别表达材料未报告、读取或解释不确定、综合推断、相互矛盾 |
| 来源与改动 | 来源条目写 `source_id`、`path`、`type`、`readable`、`notes`，区分 paper、supplement、template、deck、external。改动条目写 `step` 和 `reason` |

`result`、`narrative_outline`、`uncertainty` 和每条 `anchor` 都是对象。页面、关键证据、证据库、来源、改动记录、页面要点和引用列表均用数组。无图表时 `figures_tables_refs` 使用空数组，版式名用实际名称。证据类型只允许 `reported` 与 `inferred`，推断的依赖为非空 ID 数组。编号引用跨页可以复用，定义不可重复。来源可读性用布尔值，物理页用整数，印刷页允许字符串。图表或公式定位不适用时留空。不存在的交付文件不填虚假路径。

将案例给出的 `audience`、`language`、`duration_minutes`、`max_slides` 用到实际表达。默认结果内受众为文字、时长为数值、页数上限为整数，未给的参数按实际合同标缺或说明采用的工作假设，勿冒充用户指定。没有 case 的独立使用场景可用可追踪的本地标识并披露。`status_reason` 成功也保留。`source_id` 要能定位真实条目，直接证据可把 `depends_on` 与 `reasoning` 设为 null。`anchor.quote` 放原句或能定位的短片段，推算结论没有对应原句时挂回原始值和直接证据，不编造作者原话。`interpretation` 说明该位置支持哪一项判断以及不能推出什么。给结果文件写可实际打开的文件名，缺件使用合同允许的空值并说明原因。

**讲稿骨架要能直接替换使用。** 以下四节按顺序保留。给每页重复一个三级标题区块，页号、标题与实体对应。正文语言按当次任务调整，证据与页码标记不翻译。最终删除所有提示占位符。

```markdown
# {本次报告题目}

## 1 研究主线

- 研究问题、缺口与研究动机分别是什么
- 方法怎样检验问题，必要的设置和对照是什么
- 哪些结果支持结论，适用范围到哪里为止

## 2 逐页提纲与讲稿

### S01 {本页实际标题}

- 角色与实际布局　{role} / {layout_ref}
- 本页判断　{claim}
- 屏幕要点
  1. {要点一}
  2. {要点二}
- 图表与公式　{精确编号或无}
- 支持证据　[E001]

> 【衔接与开场】{承接关系或引题}
>
> 【深度解读】{指向具体信息并解释含义}
>
> 【Q&A 预判】{问题、条件和能回答到的程度} [E001]

## 3 证据与边界

- 未报告　{内容及查阅位置}
- 不确定　{不可读或歧义及其影响}
- 推断　{证据编号、依赖、简明计算或归纳}
- 冲突　{两种记载、定位与处理}

## 4 制作与复核记录

- 输入　{各文件、页数及读取范围}
- 排版取舍　{压页、改版、裁图及保护对象}
- 预览与复查　{实际运行的命令、版本、查看范围、发现及结果}
```

主线段要写出这篇论文的具体答案。要点按页增减，内容页保持 2–4 条。`[E001]` 是编号形态示意。给同一页多条证据时写成 `[E003] [E004]`，不把两项塞在同一对方括号内。图表标题、页角标或备注要使证据能从演示现场被找到。Markdown 的制作记录在导出、查验与返修后填写真实结果。
