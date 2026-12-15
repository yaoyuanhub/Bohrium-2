# 字段与工具边界

| 操作 | 必需参数 | 可选项、产物及退出 |
|---|---|---|
| `tools/contract.py init-result` | `--case FILE --output FILE` | 增量建档。成功 0，合同或读取失败 2。 |
| `tools/deck.py editorial-check` | `--plan FILE --ledger FILE --report FILE` | `--qa FILE` 可选。只生成检查报告，不造幻灯片。有效 0，计划问题 1，读取错误 2。 |
| `tools/deck.py build` | `--plan FILE --ledger FILE --output-dir DIR` | `--qa FILE --template FILE` 各自可选。校验不过 1，缺依赖、无图、版式或构建错误一般 2。成功 0 表示制作完成、导出待办。 |
| `tools/export.py` | `--pptx FILE --output-dir DIR --expected-slides INT` | `--exporter auto/libreoffice/powerpoint/python`，`--soffice PATH`，`--review FILE`，`--report FILE`，`--dpi INT`，`--require-reviewed`。默认 auto、144、输出目录下 `render_report.json`。 |
| `tools/contract.py audit` | `--case FILE --output DIR --expected-slides INT --expected-seconds INT --report FILE` | 两个正整数。技术通过 0，有审计错误 1，参数或关键 JSON 读取失败 2。 |

命令语义保留，源码组织自定。以 Python 3 实现。为每条命令提供本地帮助并给出可执行示例。合同与技术审计使用标准库，编辑检查可在制作依赖缺失时独立运行。PPTX 需要 python-pptx 和 Pillow，受限渲染用 PyMuPDF 与 python-pptx，转图优先 pdftoppm。可选引擎缺失不触发联网安装。命令不另发模型请求。

**数据流**　运行者从原件写清单、台账、计划、问答和结果。构建读这三份内容 JSON，不会替用户把输入 JSON、清单或结果复制到输出。构建只生成幻灯片、两张映射、讲稿、取舍、可选问答与备份 Markdown、构建报告和日志。导出只从最终 PPTX 制作 PDF 和 PNG，读可选审阅记录。审计从磁盘重读交付目录与外部案例。重新构建不代表旧导出仍有效。整套流程无隐含的后台编排器、自动复核者或固定并行计划。

**共同读写**　UTF-8 JSON，任意层级同名键拒绝。数值比较用十进制按输入的字符串表达解析，允许可解析数字字符串，拒绝布尔和非有限时间及关键数值。JSON 按键排序，保留 Unicode，禁止写 NaN，缩进 2，末尾换行。诊断排序去重，错误可定位对象、页序或字段、有关 ID。单文件在同目录临时落盘、刷新并同步后替换，失败清临时文件。成组发布先暂存完整结果，逐项备份旧目标后替换。中途失败撤新、恢复备份，恢复异常也报告。构建与导出各自成组，非全系统事务。出错报告可以更新，不能覆盖正确主稿来伪造失败现场。注意跨卷临时目录、文件占用和路径冲突，无法发布就报告，不删除无关路径。

**初始化**　案例对象含字符串或整数 `case_id` 和 `output_contract`。根合同按 `properties` 字典优先，其次字段映射，或由字符串、含 `name` 或 `field` 的描述对象组成的数组。字段描述内优先递归 `properties` 或 `fields`。联合型初始化选首个非 null 类型，字符串为空，数组空，对象空，数值、布尔和未知为 null。忽略默认完成状态、示例值和虚构文件名。新建时仅当合同声明才把 `status`、`state` 置为 `partial`。重入要求已有结果为同一案例对象，仅递归补缺，保留自定义字段及既有值，已有空 `status` 在合同要求时补 `partial`，不把旧空 `state` 同步改写。根单键 `fields` 不能直接等同根 `properties`，按普通字段建骨架，类型检查却能识别 `fields`。此边界需披露并按真实合同补齐。不要依赖布尔与整数的语言实现巧合来定义合法 ID。

### 3.2 编辑检查的准确范围

1. 台账顶层 `evidence` 为数组，条目 ID 非空、唯一，第二节其余六个核心字段非空字符串。来源清单唯一性、来源确实存在于清单由终审检查。定位键为去首尾空白的来源 ID 与首尾去空、内部连续空白压为一个空格的定位串，区分大小写、符号与行列。正式清单 ID 还要按原值匹配。不要用相似文本、页号相同或模糊匹配替代。
2. `constraints.slide_count` 为正整数，不能是布尔。`slides` 顺序必须恰为 1…N，禁止偷偷排序、补页或截断。`total_seconds` 和各页秒数为有限正数，逐页十进制和精确相等，无浮点容差。`constraints.audience/goal` 去首尾长度各 ≥3，所有页 `audience_reason/transition` 各 ≥8。`evidence_ids` 为无重复字符串列表，逐一解析，不许未知。`kind` 只有显式 `administrative` 走行政分支，其余按实质页处理，映射缺省 `evidence`。行政分支也检查时间、理由、过渡和非空标题。实质页 `claim` 必须是非空文本且有证据、合法强度。
3. 标题取值按字段**存在性**，有 `action_title` 即取它，即使空也不回退。否则取非 null 的 `claim`，再取 `title`。合并空白。实质标题长度至少 8 个字符。转小写后去两端空格、英文冒号、点和短横，整串匹配下列通用标签则报错。构建检查把“过短或标签”每页最多计一次，达到 3 页还报论证顺序问题。即使少于 3 页，单页错误也会阻断。
   - 两处共有标签为 `abstract, introduction, background, method, methods, materials and methods, results, experiments, discussion, conclusion, conclusions, summary, overview`。
   - 构建及独立编辑检查另含 `outline, literature review, related work, experiment, analysis`。终审的标题长度在去首尾后先判，标签检查才压内部空白。终审顺序分组只累计共有标签命中 ≥3，短标题本身不计入该分组。两处均不做强语义推断，中文空泛标题、无依据的显著性需由 Agent 纠正。
4. 叙事报告 `narrative_audit` 输出全页 `chain`（页、角色、主张），`role_slides`、`role_seconds`（按角色汇总十进制字符串）、`unlabelled_substantive_slides`、`unexplained_missing_core_roles`、`scope`。行政页列入链，不参与角色秒数或缺标。实质角色缺失或 null 记警告，不认识的非空枚举报错。六个核心角色按第二节所列前六项顺序检查，另三项不要求解释。`story_gaps` 只允许核心角色和具体非空理由。解释已经出现的角色报错。没有解释的缺角报警告，不因此造页。构建检查没有任何行政页也警告，终审不因无行政页单独警告。
5. `bullets` 未提供才取 `bullet_points`。字符串转单行列表，列表元素必须是字符串。空列表或缺失时，实质页按证据 ID 顺序使用各 `proposition`，行政页用 `subtitle`，缺则用 `audience_reason`。不要把隐藏的 `claim`、备注、图内文字、页脚或图片 OCR 充当计划正文。
6. `key_numbers` 可不写，存在则为数组，`number_id` 在全部台账唯一。`display` 与 `conditions` 非空，`unit` 必须为字符串，空只应用于无量纲，`value` 有限，可继承条目定位。按本页全部证据求指定数 ID 并集，未给 `number_ids` 时默认排序全选，显式传入必须字符串、无重复、无未知、不跨页、不缺项，保留显式顺序。逐个检索 `display` 在解析出的标题和正文中原样出现，含单位和空格。工具用连续子串，不据此验证数值等价、主体或单位真伪。若 `display` 与 `value/unit` 的含义矛盾，运行者必须回源，不能以工具放行结案。
7. 非空 `visual` 是对象。任意 `source_id,locator,evidence_id` 给出非 null 值，就要有非空来源和定位且在台账。显式 ID 必须同条同定位且在本页。无 ID 必须精确命中本页某条。实质页带路径但无绑定失败。纯行政装饰图可不带来源绑定。可有合法定位而无路径，构建此时不插图。仅有指示文字不等于已放图。图片存在性到构建才查，按真实调用工作目录解析，推荐绝对路径。
8. `decisions` 同时包含采用与排除。两类仅用第二节的枚举。每项三段文本去首尾后各 ≥5，证据列表可省为 []，不可重复、非字符串或未登记。令 U 为主稿页、问答、备份绑定的证据并集。每个使用项必须属于采用集合，且不得在排除集合。每个采用项必须已用，台账未用项必须在排除集合。对引用优先用存在且定位一致的 ID，否则在统计阶段按定位匹配所有条目。另做引用有效性检查。不要把“只进备答”算作丢失。选择理由不由程序反推。
9. `--qa` 对局部检查或构建可省，不传就没有问答覆盖和相关 Markdown，旧目录既有文件不代表本次生成。生产完整交付仍需两组非空数组。问题与备份的 ID 各自唯一，字段按第二节，备份引用必须存在。问题来源有 ID 按 ID 加定位，缺 ID 按定位。构建阶段备份来源至少校验定位对，终审再校验显式 ID。不能把这两阶段合并而改变错误时机。问与所链备份至少共享一个规范定位对，不要求来源列表相同。`not_answerable` 在回答要点和不确定性中需出现无法回答的明示信号。兼容不分大小写的 `not reported, not supplied, not available, not answerable, absent, cannot, unknown` 及 `未提供、无法、不确定`。光说“资料缺失”可能过不了。词命中不豁免说明缺什么。工具只要求非空，不强制 5–8 的数量上限或挑战种类。
10. `editorial_check.json` 含 `status, errors, warnings, narrative_audit, checks`。`checks` 列出固定数量与时间、主张式标题、听众目标、证据覆盖、图片定位、关键数、双向覆盖、非论文章节叙事、取舍、问答备份十项范围，不能把列表当分项通过结论。`build_report.json` 记录输入三路径及 SHA-256、错误、警告、叙事。验证失败可写完整诊断，构建环境失败可只写失败状态和原因。成功附模板模式与哈希、Python 与 python-pptx 版本、PPTX 相对路径与哈希、页数、总秒、范围及逐页页码、版式名和部件、标题、非空原生文本对象数、图片数、备注字符数和证据 ID。

### 3.3 构建细节

**输入与布局**　显式模板必须存在且可读，记录实文件哈希。未传用库默认版，标明若模板必需则不合规。以模板尺寸、实际母版、版式和主题为基础，在内存副本中解除全部旧幻灯片关系并清空旧页，逐页重建。没有对象级原稿修改命令。选布局横跨所有母版，保留遍历顺序。

1. 显式非空 `layout` 先去前导斜线按 partname 唯一精确匹配，再用原始名称精确匹配。部件或名称多命中、指定但缺失都失败，重名时提供可选部件，不静默选第一个。
2. 未指定时，第一页不看行政标记，优先找名称小写含 `title` 且不含 `content` 的首个版式。否则及后续页找首个含 BODY 或 OBJECT 的版式。仍无则取全表零基索引 min(6, 数量−1)，无版式失败。中文模板没有英文关键字时正常进入后续规则。
3. 标题沿用实际标题占位符及其坐标。无标题位才自建。正文找首个 BODY、OBJECT 或 SUBTITLE，重设其位置与尺寸。没有才加原生文本框。保留模板继承，不能拿整页图片充可编辑页。清空文字框，开启换行，每个条目一段，段后 6 pt，段和各个 run 同设字号。不擅加项目符号、统一替换主题色或字体。原生图表重绘、自动缩字、自动换页都不属于该制作接口。

令画布宽高为 W、H（本表单位英寸，内部用 EMU），正文安全宽 A=W−1.30，安全高 B=H−2.05。左上为 (0.65,1.30)。

| 对象 | 左、上 | 宽、高 | 规格 |
|---|---|---|---|
| 缺标题位时 | 0.55, 0.30 | W−1.10, 0.65 | 28 pt，既有标题位同字号 |
| 无图正文 | 0.65, 1.30 | A, B−0.35 | 18 pt |
| 有图正文 | 0.65, 1.30 | 0.50A, B−0.35 | 18 pt |
| 有图容器 | 0.65+0.54A, 1.30 | 0.46A, B−0.25 | 按图片原始像素比例居中完整放入 |
| 来源行 | 0.65, H−0.62 | A, 0.35 | 12 pt，有证据才写 |

每英寸 914400 EMU。先将尺寸转换为 EMU，比例项乘后取整。图像与目标尺寸为正，比例取框宽/像素宽与框高/像素高较小者，实图宽高向下取整，剩余距离整除 2 居中。插入可选中的图片对象，名称含三位页码，无路径不放图，坏路径失败。页脚按本页证据顺序给 Sources 标签、每项证据 ID、来源 ID 和定位，多项用竖线隔开。右侧 **46% 是框宽**，与运行正文的 55% 面积目标分别验收。默认构建不能凭空保证那个目标，不要私自改变默认几何。标题占位居中或很低时可能让正文落到标题上方。运行者可依据成稿显式改选实际可用版式重做。

**真实备注**　按键存在性优先取 `speaker_notes`，否则 `notes`，只作为文本去首尾，不合并两个字段。对象当字符串会出现字典样式，生产传自然语言。逐行按序加入提供的文本、非行政页的讲述主张、听众用途、分配秒数和预留转场提示、可用的指图、限制、过渡。操作字段标签保留 `Delivery claim`、`Audience purpose`、`Timing`、`Point at`、`Caveat`、`Transition` 以便检查。指图按键存在性取 `pointer → use → locator`，结果空则不加。限制优先非空页级值，否则按证据顺序拼接，仍空写明无额外限制。写入真实 notes body，12 pt。映射与讲稿保存相同正文。行政页仍有用途、秒数、限制与过渡。

**重复制作**　相同输入、依赖和模板在两个空目录制作的 PPTX 要字节稳定。固定 core 创建与修改为 2000-01-01 00:00:00，修订号 1，清最后修改人，以案例标识作标题，缺失时用中性标题，主题与说明用描述用途的固定文本。ZIP 条目按名排序，统一 1980-01-01 时间、DOS 创建系统和固定权限 0600，Deflate 压缩。只要求自身重复稳定，不比较外部包字节，不对 PDF 时间戳或累计日志作同样断言。

### 3.4 从成稿回查数据

| 交付位置 | 内容与联动 |
|---|---|
| `evidence_map.json / slides` | 每个主稿页一条，顺序相同。含 `slide, kind, claim, action_title, story_role, evidence_strength, evidence, key_numbers, visual, planned_seconds, speaker_notes, uncertainty`。证据元素按页引用顺序给 `evidence_id, source_id, locator, supports`，最后一项为台账命题。选定数字补证据 ID、来源和继承定位。图片只投影 `evidence_id, source_id, locator, use, pointer, path`，空则 null。行政页证据和数字均空，限制须有明确文本。 |
| `evidence_matrix.json` | 有 `case_id, slides, evidence_coverage, scope`。页数组与映射完全相同。反向以全部证据 ID 为键，逐条给 `source_id, locator, excerpt, main_slides, qa_questions, backup_slides, editorial_dispositions`。取舍元素只写 decision 和 disposition。按输入顺序累计。问答有已知 ID 时按 ID，无时按规范定位对展开。相同定位可能对应多条。不要把同一问的同一来源重复写两次，构建逐绑定累计而终审按每问是否命中重算。 |
| `speaker_notes.md` | 页码、解析后标题、与真实备注相同的补充内容，逐页排列。 |
| `editorial_decisions.md` | 各候选原序列，去留、理由、去向、证据列表或明确无对应项。 |
| `qa.md / backup_slides.md` | 按问答和备份各自顺序。逐问含 ID、问题、挑战种类、可答性、合并答点、来源定位、未知与备份 ID。逐备份含 ID、主张、来源定位、讲者备注、未知。备份是规格说明，不能悄悄扩充正片。 |
| `versions/change_log.jsonl` | 保留历史行。构建成功追加当次记录，包括变更、理由、文件清单、全体受影响页，状态 `built_export_pending`。构建成功不改成最终成功。后续阶段由运行者补记。 |

若一条事实改变，从对应原件重新核对清单、摘录、主张、条件、数值、图和共享引用，重看涉及该事实的标题、内容、限定、指图、讲稿、过渡、问答、备份与取舍，再生成映射、主稿、预览、审阅、哈希和结果。无关证据 ID、未改变的事实和未授权原件保持稳定。仅更换排版不能续用旧的页审和预览。仅追加日志无须重新制作全稿。


### 3.5 真实导出与人工复核

- **发现、选择**。记录 OS、Python、soffice、libreoffice、pdftoppm 可执行路径及 python-pptx、PyMuPDF 或 fitz、Pillow 版本或缺失。`auto` 依次看显式 `--soffice`、PATH 中 soffice 和 libreoffice，任一存在就走 LibreOffice。都没有走 Python。显式 `libreoffice` 缺工具则失败。自动选中后启动错误、超时或输出无效，直接报错，不隐式换引擎。`powerpoint` 只显式调用。报告中记录实际命令及可得版本，字体和观感由运行者在页审或说明补充，不捏造工具探测。
- **外部导出**。LibreOffice 使用无界面、独立临时用户配置 URI、转换为 PDF、临时输出目录和真实源文件。识别以输入 stem 产生的 PDF，规范到 `presentation.pdf`，验证文件与 `%PDF-` 头。Windows 且 pywin32 可用才走 PowerPoint 独立 COM 实例，无窗口打开，SaveAs PDF 格式 32，结束时关文稿、退出本次实例、清理 COM。外部子进程（Office 命令、Poppler）各限 180 秒，记录命令、退出码和 stdout/stderr 各末 4000 字符。启动错误、超时、非零返回报错。不能将子进程时限误用为每个 Python 函数或 COM 的时限。
- **受限导出**。读真实最终 PPTX，页面及形状坐标 EMU 除 12700 得 PDF pt。白底，按形状迭代，缺有效几何跳过并警告。图片等比，裁切需外部核验。非空文本用段落与 run 显式字号的最大值，缺省 18。Helvetica、深灰 (0.08,0.08,0.08)、左对齐，框放不下给警告。表格均分行列，单元格 12 pt。图表不能可靠绘出则警告。单形状异常记录后继续。保留局限，特别是主题、组合或 SmartArt、动画、CJK 字形、字体和换行。标题元数据取输入 stem，创建与修改时间固定在 2000 年初，压缩保存。该路径有真实 PDF 也不能声称 Office 保真。
- **转 PNG**。正整数页数，DPI 至少 72。优先可发现的 `pdftoppm -png -r DPI`，按数字页序重命名。没找到才用 PyMuPDF 逐页输出无 alpha 位图。已找到但命令失败则报错。只在页数正确时发布 `previews/slide-NNN.png`，三位补零，从 001 起。清理该专用目录多余 PNG，保留其他无关文件。PDF、报告、PNG 及旧预览清理一并可回滚。
- **页审**。先查 PPTX 文件存在，再于任何导出和覆盖前验证可选 review。页记录精确有序，观察非空，五项键集合必须相等，状态和取值见正文。`pass` 页内仍有 `fail/unknown` 为无效输入。无 review 时真实导出，逐页 `unknown`，仅 `export_consistency` 记 `pass`，表示数量检查，不能当视觉通过。有合法但 `unknown/fail` 的页照常发布，报告 `review_required`。全部页 `pass` 才为 `pass`。无强制开关时以上成功导出均退出 0，加 `--require-reviewed` 后未通过也先发布再退出 1。输入、渲染或发布异常退出 2，报告 `fail`，记录错误与工具，命令与页数组可为空。旧 PDF/PNG 保留。CLI 参数解析失败可在报告前退出。上次成功报告不代表这次成功。
- **导出报告**。包含 `status, exporter, tools, commands, warnings, pptx_sha256, pdf_sha256, pdf, previews, slides, limitations`。再次带 review 调用会重新导出，不是单改状态。最终版如变必须重新看，不靠复用通过记录。

### 3.6 终审从交付目录重新读取

1. 读案例及 `result.json`。递归检查原字段存在、案例值相同、显式声明的字符串、数组、对象、布尔、整数、数值、联合类型正确，数字排除布尔。允许额外字段和部分未完成的 null 叶值，不等于已交付。嵌套声明仍需结构。处理对象及描述数组，不宣称实现了完整 JSON Schema。终审不会替运行者填结果状态。
2. 核对非空 `presentation.pptx, presentation.pdf, source_inventory.json, evidence_ledger.json, evidence_map.json, evidence_matrix.json, talk_plan.json, editorial_decisions.md, speaker_notes.md, qa.json, qa.md, backup_slides.md, render_report.json, versions/change_log.jsonl`，另查结果和预览。构建与编辑检查报告也随包交，但不把它们加入这组刚性文件判定。缺文件可能先被登记，若随后必须解析缺失 JSON 则退出 2，不能假定一定产出本轮完整报告。Markdown 文件非空检查不证明文字对齐。
3. 对 PPTX 查 ZIP 与 CRC，按 presentation XML 顺序沿关系获取真实幻灯片部件，解析绝对与相对目标。页内所有 DrawingML 文本节点以空格拼接，备注沿第一个非外部 notesSlide 关系读 body 占位符，无正文节点时回退读备注页全部文本。页数固定，实质页可编辑文字非空，每页备注非空、压空白后包含整个映射讲稿，不能等于整页文字。逐页重查关键显示串。拆成不同 run 的数字可能被插空格，脚注命中或过长数值的子串也可能误过。程序未判断文字是否被遮挡、主体是否正确、图像像素是否与出处一致。以人读成品作为最终质量判断。
4. PDF 头、末 2048 字节 EOF 及原始页对象数量（`Page`，不计 `Pages`）须正确。压缩对象流可能无法识别，披露限制。PNG 名单、个数、文件签名、每块长度与 CRC、唯一 13 字节 IHDR、正宽高、IEND 且无尾随内容。尺寸不同仅警告。终审更新计算最终 PPTX 和 PDF 两个哈希与渲染报告比对，要求命令非空、按序每页有具体观察、页状态通过、五项齐全且只含通过或不适用的判定。此处检查五个必需键是否齐全，不沿用导出加载时的严格键集合比较。只改合法 PNG 的页面内容仍需视觉查对。
5. 清单检查非空 ID、无重复、非空路径、64 位小写十六进制哈希。工具不重算原材料内容。台账逐条检查来源存在、证据 ID 唯一、定位、摘录、命题、类型和不确定性有效。按第三节核页序、证据、角色与时间，用 CLI 固定页数和秒数核约束及总数。终审的全局听众目标与过渡只做非空，逐页内容理由与具体取舍理由另进分组。逐条核决策字段、列表、重复与未知 ID。图片精确绑定到本页。
6. 映射必须逐页匹配计划的主张、解析标题、角色、强度、时间、证据 ID 顺序及图片六个字段，核行政与内容页各自约束、非空讲稿和限定。数 ID 无重复且集合等于计划，逐个检查证据 ID、来源、定位、显示、单位、条件和原值。问答、备份分别非空且 ID 唯一，问题字段、非空答点数组、可答性枚举和备份引用正确，两侧均核来源和显式 ID。终审对元素类型的部分检查弱于构建，不能跳过制作检查。
7. 矩阵页数组须与映射深度相等，反向键精确覆盖台账。逐证据重算主稿页、来源和规范定位、按问与备份是否命中得到的有序 ID 列表、取舍及去向。反向摘录本身、映射中支持文字与原文完全一致性不由此保证。必须回源。
8. 独立建立六个编辑分组 `action_titles, audience_goal_fit, evidence_coverage, non_paper_section_order, inclusion_exclusion, qa_backup_answerability`。每组由触发规则直接写入诊断并输出 `pass/fail`，不得从错误消息猜分类。按顺序检查标题、实质页听众理由和取舍理由、实质页证据非空、共用章节标签计数、采用排除覆盖集、不可答的缺证说明及问答与已找到备份的定位交集。失效的备份 ID、损坏的 PDF、错误哈希等可在全局报错而分组仍通过。不能把分组全绿当总审成功。
9. 日志逐行忽略空行，至少一条合法对象，五个基本字段俱全且非 null、非空字符串、非空数组。重复 JSON 键拒绝。日志解析坏时归审计失败。其他错误存在且 `result.status` 忽略大小写属于 `complete, completed, success, succeeded` 时追报错误成功声明。总报告给 `case_id, status, expected_slides, expected_seconds, errors, warnings, editorial_checks, narrative_audit, scope`。有错误失败，无错误可带警告通过。签名、数量、结构与来源可追查均不能推导出用户一定能讲好。
