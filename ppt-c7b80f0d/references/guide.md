# 使用、改稿与边界

Python 3.11，python-pptx 1.0.2，PyMuPDF 1.27.1，Pillow，LibreOffice 26.2.7。使用前确认环境。缺包且允许运行安装时可在隔离环境执行 python -m pip install python-pptx PyMuPDF Pillow。Office 由宿主提供，soffice 或 libreoffice 应在 PATH。每个案例使用独立目录，三个目录不得互相包含。不要在输入目录写文件。

## 第一次使用

在 Skill 根目录执行，demo-input 应为新目录。例子生成合成论文、简易母版和案例。只有运行示例会创建这些材料。

~~~sh
python -B examples/materials.py demo-input
python -B scripts/talk.py inspect --input demo-input --work demo-work --output demo-output --show 1:1
python -B scripts/talk.py build --input demo-input --work demo-work --output demo-output --plan examples/plan.json
~~~

示意输出为 demo-output 下的 deck.pptx、deck.pdf、slides.md、result.json。示例预期 4 页，第 2 页用原论文图 2，第 3 页用可编辑表格。按 SKILL.md 实际复核后同一组选项换用 approve 并传 --review 及具体复核结论。每个命令都要传同样的目录和计划。build 返回 0 表示已有真实预览待看。失败参见控制台及工作区 last-error.json。以本轮命令退出状态和 review.json 为准。旧错误留档不作本轮结果。

## 页计划

使用 [完整合成输入](../examples/plan.json) 的键名。case_id 与输入相同。outline 中 research_question、methods、conclusions、limitations 必填，另写 background_gap。关键结果页自动生成 key_evidence。说明方法与样本如何支撑回答。计划级可写 changes 数组和 uncertainty 对象，四类详见 [输出](output-schema.md)。outstanding 写尚未解决的限制，有值将阻止确认。不要把论文自身报告的局限混同为软件失败。

- evidence 是对象。每个 E 编号写物理页 page 和原文短引 quote。默认文件取 paper 或 case.paper_path，补充材料写 file。PDF、TXT、Markdown 可直接校核。分散的数值和图注各用独立编号。可写 claim、section、figure、table。编号字段使用 Fig. 2、Figure S1、表 3 等完整标签，须在引文中出现。自行计算必须另立推断条目，填 claim、depends_on（原文编号数组）与 reasoning（计算式、单位和条件），不要伪造引文。
- slides 是顺序数组。每页 role 为 title、background、method、result、discussion 或 conclusion。写 title、points 字符串数组、refs 编号数组、notes 讲稿、seconds 正秒数。claim 默认取标题。原数值条件和单位保留原拼写与空格，段落中出现的数值须在该页引用中能定位。中文正文可翻译，量纲、数据和专有标识须核准。程序不判断统计推断或排除夸大。
- 图和表每页选择一项。table.rows 第一行表头，其余为字符串单元格。每行在 row_refs 给一组该页的证据编号。包含数字的单元格须在该行引文找到。unit 可选，须同时出现在表头和各行证据。使用独立 caption。跨单位与合并表头先对照论文拆表。不要把差值写成作者实测。
- figure.ref 指向含 figure 标签的图注短引。clip 为 PDF 显示坐标 [左,上,右,下]，左上原点，单位 pt。inspect --show 输出的 PNG 像素除以 1.5。side 默认 below，亦可 above 或 inside。标明图注实际在哪一侧。裁区须包含刻度、单位和图例，邻近图注距离不超过 48 pt。caption 是保留原图号的可编辑说明。视觉确认原图是否被误截。无法确认的图不自行补画。
- layout 可指定从 0 开始的 [母版号,版式号]，slot 是正文占位符 idx。body_pt 可选，单位 pt，顺序为 [左,上,宽,高]。仅在实际测量不遮挡原对象后覆盖。原样式继承母版背景与主题，字号按可用空间选择，过密先压缩句子或拆页。模板已有示例页时须明确 template_samples 为 remove 才能移除示例。真正需要保留的页面用 starter。无模板且任务允许时才设 allow_default 为 true。

## 选择证据的展示方式

对于普通无品牌母版，方法和结论页可用 labels 数组写与 points 一一对应的短标签，如对照条件、处理条件、适用限制。脚本只在空间足够时分行排布。自定义母版默认沿用原有主题。每页可用 style 设为 inherit 关闭额外分隔线和页序，或用 editorial 显式启用，需实际核对模板规范。

只有数据同量纲、比较口径相同且条形长度有意义时，才在 table 里写 "plot":true。仅支持两列、2 至 5 组、非负原始读数和一个显式 unit。数值按表中显示单位写入工作簿，百分数写百分数读数，不二次乘百。原生图与原生表格共用一组数据，重新打开校验分类与读数。百分比相减时单独核算百分点并记作推断。不同条件、跨数据集或多指标比较宁可保留完整表头。不要为了增加图形重复结论。

原稿页脚中存在 [E001] 这类证据标识时，保留其编号和对应原文，加入该页 refs。程序能检查是否遗漏，原始语义须回到原文确认。重建失败后 current.json 会记录失败，不可确认旧预览。切换案例须另用新目录。

## 原稿与合同

指定 starter 为输入相对路径，或由 case.starter_path 自动读取。保留所有原稿页和顺序，再按需要追加页面。每个旧页写 original 为 inventory 中的 slide_id，points 对应修改后的真实页面文字；仅更新备注可传空数组。用 protected 数组给出绝对锁定的页码（从 1 开始），锁定页的原备注也要相同。已有图表直接保留，原页不传新 figure/table。下例把第 8 号形状内唯一的旧文本片段换成新文本，必须是一个完整 run，别用子串。

~~~json
{"original":257,"replace":[{"shape":8,"old":"观察条件","new":"恒温下的观察条件"}]}
~~~

输出以 [result.json](output-schema.md) 为默认结构。自定义合同的顶层字段用 extra，result 内用 result_extra，禁止覆盖系统字段。files 可指定 deck_file、render_file、notes_file 的文件名，分别用 pptx、pdf、md。检查器支持简单字段表、必填列表和常见 JSON Schema 类型的递归检查。复杂联合类型、枚举、额外产物和强制精确结构需按原合同写专用转换并独立复核，不把字段存在当成满足任务。

## 无法直接构建时

先保存已有结果。在 /app/work 编写只针对该案例的少量适配逻辑。模板与起始稿母版不一致时先按目标布局映射原稿逻辑页，对照每个保留对象、原生表格、公式、备注与锁定条件；遇到不相容的锁定要求需标明无法满足之处。跨 run 修改、多图版式、全页重排、复杂公式或 SVG 采用局部定制。不可退回截整张幻灯片作为可编辑源稿。用 scripts/inspect_env.py、inspect_template.py 检查环境和真实布局。将定制交付物按下列方式再验。

~~~sh
python -B "$S/ground.py" --case /input/case.json --work /app/work --result /app/output/result.json
python -B "$S/publish.py" --case /input/case.json --work /app/work --result /app/output/result.json
python -B "$S/validate_result.py" /app/output/result.json --case /input/case.json
python -B "$S/validate_pptx.py" /app/output/deck.pptx --result /app/output/result.json --case /input/case.json
python -B "$S/validate_notes.py" --notes /app/output/slides.md --result /app/output/result.json
~~~

逐条检查并处理失败。定制模式不用旧 review.json 或 approve，手动记录实际复核与状态。没有 Office 时保留原生源稿和讲稿，明确缺 PDF。无法打开论文、加密、扫描或图号有歧义时，记录读不到的页与原因，不得改报成功。缺少可用材料时仍按原合同和 case_id 交代状态。限制在 64 次请求、900 秒内完成，最后保留一次真实导出与复核的时间。
