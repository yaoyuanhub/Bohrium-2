---
name: academic-talk-planner
description: 从给定研究材料准备面向具体听众和时长的口头学术汇报。适用于会议、组会、答辩、评审、读书会、综述讲述、逐页计划、讲者备注及追问准备。按任务组织主张和证据，制作带备注的可编辑演示与可追查交付。纯静默阅读稿及无材料依据的成果编造不在范围内。
---

按需查阅 [字段和程序边界](guide/interface.md)、[证据与讲述示例](guide/example.md)、[依赖与恢复](guide/runtime.md)。命令在安装根执行，可在每个子命令后加 --help。

如果只委托选材、讲稿或问答，按合同完成相应部分，不声称完成整套制稿。完整汇报按下面步骤逐项检查。命令返回 2 时先查参数、读取、环境或发布错误，保留已验证版本。返回 1 时检查编辑或终审错误，或确认已导出但强制复核未通过。0 仅说明该步执行成功。构建输出 build_report.json，状态 built_export_pending。无模板时从示例删去 --template 和对应值。只有真实复查并满足交付合同才能宣告完成。

### 接收任务并锁定合同

先确认这是口头讲述或相关交付任务。你负责理解、取舍、撰写和最终判断，辅助命令不替你生成研究观点。按本次外部预算控制步骤，本题本地核对值为单次任务 64 次模型请求、900 秒、每请求最多 16,384 tokens（含推理），若实际规则不同从其规定，不另起付费模型调用。进入实际安装根（含 `SKILL.md`），建立工作和输出目录。下列命令中 `W` 为工作目录，`O` 为交付目录，`N`、`T` 必须在读完任务后按主稿实际页数和固定总秒数填写。本地镜像环境只做等价路径映射。先执行初始化，工具将读取案例合同。

```bash
W=/app/work
O=/app/output
mkdir -p "$W" "$O"
python tools/contract.py init-result --case /input/case.json --output "$O/result.json"
```

依次读 `/input/task.md`、`/input/case.json`、本题环境中的 `environment/resources.yaml` 及真正交给你的原材料。核对模板或起始稿的用途、输出结构、指定语言、允许工具和资源。先确认 `case_id`、`output_contract` 及已存在结果，绝不把别的案例混进来。若合同不可读、键重复或案例不一致，先解决输入问题，保留原结果，不假装初始化成功。对未提供、读不出、证据本身无法判断、程序失败分别记录。不要从文件名推测研究结论。

开始写页前，先写 `W/brief.json`。写出 `audience`、`goal`、`duration_minutes`、`slide_count`、`setting` 和 `constraints`，把听众已懂什么、需解释什么、最容易误解什么，以及会后应能复述、判断或决定什么说清楚。写明固定页数是否包含封面、问答及备份，区分主讲秒数和会场总时长。若材料不足以支撑要求，明确说出可诚实支持的时长和缺项，不能用泛背景凑数。 从最可能改变听众判断的一处误解倒推。若省去某条件会让结论变味，把它和结论放在同一页。若只影响追问时的细节，可留作备答，并在原有取舍记录写明去向。

先用总分钟数乘 60 再扣 60 秒作为问答和交接的**粗排参考**，除以页数检查密度。把分到约 8 秒的页拿出来检查用途，约 150 秒的页检查是否要拆分或重排。这些提示不构成程序阈值。定稿以用户明确的固定秒数为准。若给的是整段固定汇报分钟数，逐页分配必须合计到分钟数乘 60。明确单列问答时依任务界定主讲时长，不重复扣除。若只有一个未说明口径的时长，记录如何解释，不暗中缩短审计目标。把转场计在本页，不能把未分配的时间藏在不存在的页面。

### 先核材料，再组织讲述

先完成 `O/source_inventory.json` 的 `sources`。每个原件给稳定的 `source_id`，记录 `path`、实算小写 `sha256`、`role`，需要时记录 `parse_status` 和 `limitations`。稳定的证据编号不随换页或重排重编。原件只读。看 PDF 时区分文件页序和印刷页码，尽量记章节、图表、子图、行列和引文。原稿记页码，表格记工作表与单元格范围，图片记文件与区域、图注的出处。整篇论文名不能替代具体定位。

可选配套文件只在需要时查阅。若对证据强度没有把握，在撰写台账前查随包的字段与证据说明。要确定讲法时可查叙事示范。对工具细节有疑问，先看相应命令的帮助和交付说明。不要把示范答案用于当前研究。

在决定主线前建立 `O/evidence_ledger.json`，顶层 `evidence` 数组。每条有 `evidence_id, source_id, locator, excerpt, proposition, kind, uncertainty`。写清能在何种条件下说哪一句话，原文摘录与解读分开。回看图例、对照组、单位、分母、样本量和不确定性。冲突数字两种都留，明确冲突，以一手材料为主，无法裁决时说出边界。不能定位的主张不上正片。能找到相关局限的精确出处时可改成问答里的未决问题，否则舍弃，不造出处。材料相近不等于同一对照条件。

区分四档断言。`direct` 只陈述材料直接观察或报告的事实。`supported` 合并多条证据作有限概括且不增事实。`inferred` 说清是解释、其他可能性和不确定性。`speculative` 只作为假说或下一步。每档实质主张都要证据。只有纯行政页使用 `not_applicable`，不承载科研断言。

把压缩时绝不能丢的数字放进所属证据 `key_numbers`。给唯一 `number_id`、源文显示串 `display`、有限数值 `value`、`unit`、`conditions`，可给更精确 `locator`，否则继承。保留原精度、符号和单位，只有无量纲才用空单位。每个关键数尽量由一个核心页面负责。同一证据被多页使用时，每个使用页都要显示该条的全部指定数字。不要把全部统计量都指定为关键，不得靠空 `number_ids` 省掉。检查对应组别和条件，单纯命中字符不算回源。

### 由你作选材和顺序决定

先列会改变结论的最少证据，再列反例、边界和需要解释的前提。删前记下候选、证据、采用或排除、听众与目标理由、对时间的影响和去向。并列时根据听众决定与证据强度取舍，不存在预定分值或固定同分排序。必要时回原材料。先试着连读标题，再问相邻两页为何要这样接。没有方法就读不懂结果时把方法提前。结果能引出背景问题时可以后补背景。固定页数放不下时舍弃完整的次要主张，最后才缩关键结果页，决不能删去会改变标题含义的条件。缩短句子不能把可能性写成确定性。

按需要选择讲法，不强制统一目录。

- 评审和合作决策要在首个内容页给出要作的判断或建议，随后讲决定性证据、替代解释或风险，最后明确请求。决定边界放在听众看得到的地方。
- 组会从问题和上次以来的变化入手，交代现有证据、阻碍和下一步。没有上次记录就不编变化。区分初步发现和已确立结论。
- 答辩连接问题和缺口、设计、结果链、效度威胁与贡献。路线页确实有导航意义时再占一页。
- 读书会交代论文问题、设计与证据质量、核心发现、上下文和局限，分清前人发现与作者结果。
- 综述先界定范围和筛选方式，再说明共识、分歧、证据空白和意义。缺实验就不要编实验。异常观察也可按竞争解释、区分解释的证据和残留疑点来讲。

写 `O/talk_plan.json`，顶层 `case_id, constraints, slides, decisions`，按需 `story_gaps`。约束含 `audience, goal, slide_count, total_seconds` 和备份计数说明 `backup_count_rule`。逐页 `slide` 从 1 连续到 N。所有页都写正的有限 `planned_seconds`、具体 `audience_reason` 和 `transition`，末页写如何收束或转问答。听众、目标分别至少 3 个字符，每页理由、过渡分别至少 8 个字符，不能填空话。

每张内容页只保留一条可独立理解的 `claim`，用 `action_title` 写出发现或有依据的判断，不能用章节名占位。未提供标题时用主张本身，别传空标题。写 `kind` 为 `evidence`，并给 `story_role, evidence_ids, evidence_strength`。角色只从 `problem, gap, method, result, limitation, conclusion, context, interpretation, other` 选择。用实际功能表达提问、比较或机制说明，不把这些自由描述直接当枚举。逐页看问题、缺口、方法、结果、限制、结论是否连成论证。角色统计用于查漏，不强迫按此排序。务必安排专门讲边界的页，约 40 秒是编辑参考。输入确实不具备某个核心角色时用 `story_gaps` 写 `role, reason`。硬性页数冲突时先保留关键限制可见并如实记录缺口。纯封面、议程等行政页用 `kind=administrative`，`title` 必填，`claim=null`，`evidence_ids=[]`，`evidence_strength=not_applicable`，不放科学结论。无行政页时确认开头仍能定向。

投影只承载主张与最能说明它的材料，次要事实留给证据映射和备注。若次要事实本身已构成另一条结论，就回到计划重新分配，不把两个结论挤在一页。每张科研内容页优先选有来源的证据展示，只有文字证据时使用可核验的命题和来源。

页上用 `bullets` 给简短事实，核心数字须出现在实际标题或正文，不能只在图、备注或被其他标题遮住的主张里。标题限一行，正文控制在约 5–7 行以内，最多 6 条，每条至多 12 词。中文按可读性控制，不生造等价字数。正文至少 18 pt，图注和来源至少 12 pt。选最能支持该页主张的原图、子图或表格区域，读清轴、图例、条件和单位，不能改数据。图页以图占正文区域至少 55% 为编辑目标。实际构建器采用右侧固定图框，不能据目标声称已满足。看成稿，有冲突优先满足强制合同，记录尚存差异。`visual` 提供真实 `path`、同页证据的 `source_id, locator`，可给 `evidence_id, pointer, use`。图像无合适证据时不要借邻图充数。模板提供实际版式。有明确版式才填 `layout`，跨母版重名时指定精确部件路径。

`decisions` 同时记录 `included` 和 `excluded` 的真实考虑。每项写 `candidate, decision, rationale, evidence_ids, disposition`，候选、理由和去向各至少 5 个字符。把时间取舍写进理由或去向。写明主稿、讲者备注、答问、备份或省略。只在备注讲的有据事实也要能通过本页绑定追溯。被主稿、问答或备份用过的证据都要有采用记录。未用证据要有排除记录。删去某个呈现方案不等于排除仍在使用的证据。若没有整条证据被弃，可记录一个确实考察后舍弃的冗余讲法，`evidence_ids` 为空，不捏造研究内容或无关取舍。

### 写能当场讲的备注和能经得起问的回答

每页写自然的 `speaker_notes` 文本，说明屏幕之外应强调什么、为何对照重要、如何指图、哪一点容易被误读、怎样回应本页的质疑。过渡单列在 `transition`。内部构思可以区分强调、衔接和备答，但不要把字典作为讲稿传给工具。页级 `uncertainty` 有值时优先用它，否则程序会并列证据中的限定。成稿还会附加主张、听众目的、时间、指图、限制和转场。逐页检查实际备注窗格和独立讲稿，避免只念投影。

写 `O/qa.json` 的 `questions` 和 `backup_slides`。常规准备 5–8 个真实追问，包括混杂因素和外推挑战。按材料考虑竞争机制、数据与预处理、基线、样本与统计不确定性、稳健性、可重复性和局限。不要为填类别编问题。每问给 `id, question, challenge_type, answer_points, sources, uncertainty, answerability, backup_slide`。`answer_points` 是非空字符串数组。`answerable` 给直接有据回答，`partially_answerable` 划清已知、推断、未知，`not_answerable` 明说“未提供”什么以及需补的证据。最后一类仍引用能证明范围的最近限制。每个来源写 `source_id, locator`，必要时写对应 `evidence_id`。备份用 `id, claim, sources, speaker_notes, uncertainty`，与问题共享至少一个精确定位，回答口径相同。按问题组织单一主张、可读的证据图表说明和定位，写入备份说明，默认不在主稿暗添附录。若任务明定备份页数或载体，按合同另行处理并计数。

用最可能动摇听众判断的追问试一次。看 `qa.md` 中每条来源对应的 P 页，沿备份链接核对原值、单位、条件和回答边界。`Q&A only` 表示证据仅用于备答，`?` 表示尚未消歧，回源核对后补准确 ID。讲者备注中的 `Q→B` 仅提示该页有双方共用的特定证据，不表示整份回答都在那页。若回答暴露了会改变主结论的前提，把前提移回主稿。

### 制作、导出、逐页复查

把工作稿与交付稿分开保存时，要保证工具读取的是同一版。固定交付名见下文。按实际路径设置 N、T，给定模板时设置 `TPL` 为已检查的模板路径。无模板则不传该选项。以下示例从安装根执行，使用的是前面已写好的交付版输入。N 和 T 分别从外部合同核定，不从实际做出的页数或秒数反推。

```bash
python tools/deck.py build --plan "$O/talk_plan.json" --ledger "$O/evidence_ledger.json" --qa "$O/qa.json" --template "$TPL" --output-dir "$O" --with-editorial
python tools/export.py --pptx "$O/presentation.pptx" --output-dir "$O" --expected-slides "$N" --exporter auto --report "$O/render_report.json"
```

逐条执行，先看返回和报告再继续。构建成功时 `--with-editorial` 同步交付本轮编辑检查，失败查 build_report.json，不沿用旧检查。要在制作前诊断或合同要求独立执行时用下行，可省去构建的该选项，避免同版重复检查。

```bash
python tools/deck.py editorial-check --plan "$O/talk_plan.json" --ledger "$O/evidence_ledger.json" --qa "$O/qa.json" --report "$O/editorial_check.json"
```

看报告 `rehearsal.pages` 和备注累计时间，优先试讲 `tight` 页。它只估讲稿和本页转场的读时，`unknown` 表示缺可估文本，未触发提示仍须考虑指图停顿和术语解释。若紧张，先减重复口述，再把非决定性细节转入已有问答或重分配秒数。不得靠加速、删限定或改变总时长过关。程序不替你决定取舍。

构建会使用母版并清空载入副本中的全部原页。若要求保留原页或仅改局部，禁止把此操作称为保留式修改。读清用户授权范围，只能用能验证保留关系的获准方式，否则保留原件、报告缺口。不要假定存在原位编辑命令。模板明确缺失时，记录不符合模板要求，允许不带模板重建朴素版本。显式传错路径会失败。缺图时回查原件和链接，不能用伪图。无法提供时按合同披露。程序不会自行撰写、改稿或修复科研含义。

`auto` 优先可发现的 LibreOffice，否则使用能力有限的 Python 路径。选中后失败不会自动换引擎。Windows 下可显式选 PowerPoint。检查字体、缺字符、图表、公式、遮挡与分页。若发现中文变问号，即使页数正确也不能通过。保留 PPTX、计划和最后可信版本，不交伪 PDF 或过期预览。只有环境允许且有依据才另选可用路径，注明变化。

打开最终 PPTX、PDF 和每页 PNG。缩略图看标题链和视觉层级，放大看字、单位、图例、页脚和模板。对照原件逐个检查决定性数字、组别、条件和因果、显著、优越、普适等措辞。把每页备注连同过渡读一遍并尽可能实际计时。未能出声计时就明说未实测，不能把秒数求和当成排练。按听众追问检查回答和备份。必要时回到出错的最早环节，更新受影响的计划、问答、映射、备注、成稿和导出，记录新版本。修订后重看最终页面，用新观察更新审阅。没有规定自动重试次数。

只在实际查看后写 `W/page_review.json`。顶层 `slides` 按 1…N 排列，每页写 `slide`、`status`（`pass/fail/unknown`）、具体 `observations` 和 `checks`。五个键恰为 `claims_sources, notes, layout_text, images_fonts, export_consistency`，每项取 `pass/fail/unknown/not_applicable`。有失败或未知不得报通过。记录实际字体、缺字和未解决差异。没有真实检查就保留待审状态。提交审阅记录时会重新导出，确认发布图像与所审版本仍一致。

```bash
python tools/export.py --pptx "$O/presentation.pptx" --output-dir "$O" --expected-slides "$N" --exporter auto --review "$W/page_review.json" --require-reviewed --report "$O/render_report.json"
python tools/contract.py audit --case /input/case.json --output "$O" --expected-slides "$N" --expected-seconds "$T" --report "$O/audit_report.json"
```

若采用显式引擎、路径或 DPI，两次参数保持一致。初始化的 `--output` 是文件，终审的 `--output` 是目录。读总状态、全部错误、警告、角色时间和分组诊断。出现错误先撤销成功声明。导出退出 0 也可能待审。结构通过不能替你证明事实、排版或可讲性。无可行修复、缺必要输入或预算将尽时停止相应步骤，保留最近可信结果、未决问题和缺失项，不隐瞒受影响的交付。

### 核对交付

按原样保留 `case_id` 和全部合同字段，逐步填真实值，输出路径优先相对交付目录。来源清单、台账、计划、初稿、导出和终审各完成一次就更新 `result.json`。工作版本放 `W/versions`，交付历史追加到 `O/versions/change_log.jsonl`，每行记 `version, change, reason, files, status`。如有失败也要记。只发布最终可用材料并如实标识状态。

核对 `presentation.pptx` 真实可编文字、图片与备注、`presentation.pdf`、`previews/slide-001.png` 起的逐页图、`source_inventory.json`、`evidence_ledger.json`、`talk_plan.json`、`evidence_map.json`、`evidence_matrix.json`、`editorial_decisions.md`、`speaker_notes.md`、`qa.json`、`qa.md`、`backup_slides.md`、构建与编辑检查报告、`render_report.json`、`audit_report.json`、变更日志和 `result.json`。若合同另定路径或结构，按合同交付并保持与受检版本一致。审计助手按规范文件名读取，必要时在工作区以同一份文件建立受检目录，不擅改合同。最后告知用户怎样打开主稿、讲者备注、逐页依据和问答，列明真实未决问题。
