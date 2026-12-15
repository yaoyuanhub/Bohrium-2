# 调用索引
安装包根来自 SKILL_DIR，缺省 /skills/weekly-skill。/input 只读。/app/work 保存规格、原文提取与诊断。/app/output 只放实际交付和需要的报告。安装前根目录对应 /app/submission。所有参数从 python3 "$SKILL_DIR/scripts/studio.py" 后接子命令。环境变量未定义时用入口的 G 变量。各子命令加 --help 列实际参数。显式任务优先于工具默认。
~~~sh
python3 "$G" validate --spec "$W/ga.json" --out "$W/validation.json"
python3 "$G" encoding-check --spec "$W/ga.json" --out "$W/channel.json"
python3 "$G" draw --spec "$W/ga.json" --out-svg "$O/figure.svg" --out-layout "$W/layout_report.json" --out-provenance "$O/provenance_map.json"
python3 "$G" edit --input-svg "$I/original.svg" --ops "$W/ops.json" --out-svg "$O/edited.svg" --out-changelog "$O/change_log.json"
python3 "$G" chart --data "$I/data.csv" --chart-spec "$W/chart.json" --out-prefix "$O/chart" --out-mapping "$O/data_mapping.json" --dpi 300
python3 "$G" compose --panel "a:$W/a.svg" --panel "b:$W/b.svg" --cols 2 --preset nature_double --out-svg "$O/combined.svg" --out-manifest "$O/multipanel_manifest.json"
python3 "$G" audit --svg "$O/figure.svg" --out-pdf "$O/figure.pdf" --out-png "$O/figure.png" --dpi 300 --preset elsevier_ga --out-audit "$O/export_audit.json"
python3 "$G" audit --svg "$O/chart.svg" --skip-export --out-audit "$O/export_audit.json"
~~~
上述是独立替代命令，按所选分支运行。encoding-check 仅对实体编码需要，validate 已包含编码诊断。draw 和 chart 也接受 --width-mm，draw 另接 --preset。run 的校验、layout_report.json、pipeline_report.json 在 --work-dir，缺省 /app/work。--out-eps 与 --out-tiff 传实际目标文件路径，组合件用 --panel 标签:源文件。chart 的字体用规格 font_sans，edit 不改原始物理尺寸。不同文件干名时独立 audit。对图表使用已有三件审计，若附加导出失败看 export_backends，若必需则不得声明完成。

# 调用控制

`run --spec FILE --outdir DIR` 为默认单命令。脚本内部不发模型请求，不强制所有任务先转成摘要。支持 `--mode ga|edit|chart|compose`、`--work-dir`、`--name`（默认 figure）、`--width-mm`、`--dpi`、`--preset`、`--font-family`、`--out-tiff`、`--out-eps` 和对应分支实参。统一调用层是为四条生产路线规定的接口，按以下方式协调。

- A 按校验 → 绘制 SVG/布局/来源 → 导出与审计。源表参数及显式给出的 `--strict` 原样传递，默认关闭严格。B 按原树操作 → 导出与审计，失败操作留日志与部分图。C 按列检查与制图 → 仅审计现有三件。D 按面板验证与合成 → 审计总图。调用前的读源、写规格以及之后的审图、改稿、语义补全和 result 均由 Agent 主持。统一命令不是从未读论文直接生成结论的程序。
- 保留子步骤实际退出码和 stdout/stderr。步骤名存入 steps，诊断优先解析 JSON，无法解析时保留原错误。正常回传 `pipeline_report.json`，含 spec 或输入引用、outdir、validate_ok 或适用状态、步骤 validate/render 或编辑组合记录、export、已生成相对路径列表。汇总在写自身之前递归取本轮清单并按相对路径排序。校验硬错统一命令退出 2，制作异常退出 1，关键错误保留 stderr 尾部最多 1500 字符，早停不能依赖最终报告存在。主校验子命令的 1/严格 2 与统一状态分开记。严格模式的告警在统一调用也早停，标成严格告警，不能写成科学错误。编码子校验单独用 2 表示硬错；若遇到非结构类的子进程异常，仅凭非零退出值不能判为已检出的结构错误。此时标 validate_ok=false，若仍能绘制可保留后续草稿，若绘制也异常按制作失败处理。B 有部分成功仍保存图和日志、可导出检查，明确记录编辑失败并返回非零。导出子步骤异常保留已产出项及错误，能完成收尾时仍写步骤报告，外层可以返回 0。不可把解析异常、工具异常当作已验证，不能据目录中旧文件认定成功。
- 自动创建本次工作目录和输出目录。单任务使用 `provenance_map.json / change_log.json / data_mapping.json / multipanel_manifest.json` 中实际适用的一项及 `export_audit.json`，校验、布局和步骤记录放工作区。多次调用用不同工作子目录，分件报告在各自输出子目录或以图名区分，最终名依合同，保留本轮各工件路径。规定的 CLI 路径均可直接独立重跑。不要将旧产物、测试日志、示范输入或所有过程文件塞入正式输出。
- 参数顺序为合同与显式任务、适用的命令参数、规格、分支默认。目标宽同时传制作与校核，若按高度等比缩小须报告实际值，不能把名义宽度写成实测。实体编码沿用本页尺寸，不能因为使用统一命令就默认改为 174 mm、600 DPI、同时生成全部附加格式。单独数据图保留其默认尺寸。

## 六、导出、审计和结果

### 6.1 各格式后端与失败边界

`audit --svg FILE --out-audit FILE [--out-pdf FILE] [--out-png FILE] [--out-tiff FILE] [--out-eps FILE] [--skip-export] [--dpi 300] [--preset elsevier_ga]`。缺省 PDF 和 PNG 取同干名。先 PDF 再 PNG。记录尝试、错误与成功后端。检测到的后端按序回退，不强制同时运行。通常要求进程成功且新文件大于 200 字节作为基本成功信号，需另验真实可读性。只处理获准本地输入。

|目标|顺序与关键条件|
|---|---|
|PDF|rsvg-convert → Inkscape → CairoSVG → 可用的本地 Chromium、chromium-browser、google-chrome 打印 → PyMuPDF 转 PDF → LibreOffice/soffice 临时导出。浏览器打印限 30 s、Office 限 60 s，超时按失败记录。遵循本机安全配置|
|PNG|rsvg-convert → Inkscape → CairoSVG → PyMuPDF 优先已有 PDF 否则 SVG，取第一页 → 有 PDF 时 pdftoppm 单页。rsvg 与 Cairo 用 max(1,dpi/96) 缩放，前者 3 位小数。Inkscape 指定 DPI，必要时用 Pillow 写分辨率元数据|
|TIFF|请求才从 PNG 转 RGB，Pillow LZW，写目标 DPI。PNG 缺失报该项失败|
|EPS|请求才依次试 Inkscape、已有 PDF 时 pdftops 的 EPS 模式、Ghostscript eps2write。不要将其他格式改后缀|
|跳过导出|只跳过 PDF、PNG 生成。若同时显式要求 TIFF/EPS，仍用实际输入转换。四类输出分别核实|

### 6.2 审计的准确含义

`export_audit.json` 记录 schema_version、overall_status、journal_preset、files、export_backends、svg_metrics、checks。正常路径十项 SVG 检查和三项成品检查。任一 FAIL 则 FAIL 退出 1，否则有 WARN 时 PASS_WITH_WARNINGS 退出 0，全通过 PASS 退出 0。不要把额外 TIFF/EPS 失败混作第十四项或让它被总体状态掩盖。

|检查名|通过、告警和失败边界|
|---|---|
|svg_xml_valid|XML 解析失败为 FAIL，SVG 部分可只报此项。viewBox 须四数且宽高正，缺失或不合法提示，数值解析异常单记|
|editable_text_present|无非空 text 则 FAIL|
|semantic_layers_present|带 ID 的顶层 g 少于 2 提醒|
|no_raster_fake|存在 image 提醒，矩阵图需说明其用途|
|provenance_traceability|无 metadata 又无非空 data-source-ref 提醒，存在其中之一不证明事实正确|
|bbox_within_viewbox|只测能读到四个数的 rect，跳过 canvas-bg、嵌套 SVG 和有变换的子树。越出超过 3 才 FAIL；不测文字或全部路径|
|node_overlap_check|只看顶层 layer-nodes 各直接子组的首个直接 rect，交叠宽高均大于 1 才 FAIL。与布局框检查不同|
|font_compliance / stroke_width_compliance|遍历显式 text 字号与正描边宽数字，最小值低于相应预设才 WARN，缺数并不证明印刷合格。未折算变换和全部 CSS|
|legend_presence|ID 中含 legend 即可能通过，缺失提示。空组也可能命中，须看内容|
|png_visual_sanity|无文件 FAIL。RGB 中任一分量小于 248 算着墨，比例小于 0.002 为 FAIL。宽小于 300 或高小于 150 提醒。四边各 2 像素，任一分量小于 220 算暗，四带计数相加，大于 max(20,整数截断的 0.01×(宽+高)) 提醒。查像素、DPI、模式、字节数、边界计数。检查不可用 WARN|
|grayscale_contrast_sanity|按 Y=0.299R+0.587G+0.114B，取 Y 小于 245 的前景。少于 100 像素或不可测 WARN。记 5、50、95 分位，95−5 先保留 1 位，再要求至少 75，且 Y 小于 115 的前景比例至少 1%，否则 WARN。整体灰度不判定单个标签对比|
|pdf_vector_sanity|文件缺失或零页 FAIL。PyMuPDF 读首页，尺寸转 mm 至 1 位。宽高各不超过预设上限+8 mm 且有可选文字才 PASS，否则 WARN。异常时可退 pdftotext，成功抽出字符只证明该项。记录页数与字符数。按单页任务再查真实页数、字体和版面|

核对合同时如需验证字体嵌入或目标像素，可按需读取 pdffonts 的实际 emb 列（字体类型可能含空格），比较实宽与目标宽 mm÷25.4×DPI，导出取整可容 2 像素。与 13 项的通过条件分开。检查颜色空间是否符合任务。目标要求与工具提示冲突时以目标为准，不可在无法实测时填写已通过。

### 6.3 结果组装接口

`result --case-json FILE [--case-id ID] [--status completed|partial|failed] [--summary TEXT] [--editable-source FILE]... [--export-file FILE]... [--provenance-json FILE] [--changelog-json FILE] [--data-mapping-json FILE] [--audit-json FILE] [--extra-fields-json FILE] [--uncertainty TEXT]... [--out FILE]`。默认读 `/input/case.json`、写 `/app/output/result.json`。工具的状态默认 completed，运行者须按实情显式设置。工具允许显式 case-id、case_id、id、unknown-case 顺序取值。正式存在 ID 时不得覆盖，unknown-case 只标缺失。

|结果块|值与核对方式|
|---|---|
|基础|schema_version、case_id、status、generated_at_utc、summary，按真实工件说明内容、范围和审计结论|
|editable_source|files 为逐件 path、filename、exists、size_bytes、sha256。缺失时可无 filename，大小 0、散列 null。primary_svg 为首个实际存在的 SVG|
|exports|files 同上，pdf 和 png 为各自首个实际存在件，audit_status、audit_path 取相应报告。多件仍保留各文件|
|provenance_and_changes|provenance_map_path、element_count、sources、change_log_path、change_summary、data_mapping_path、data_legend_verified，分别取对应实际报告。无证据不要猜 true|
|uncertainties|命令传入说明、声明文件缺失和来源映射中的未决记录。缺材料、无法判断、执行失败分别说明|
|合同补齐|按题面保留顶层 sources、uncertainty、change_log 及版本、数据映射、人工确认情况、目标导出检查等实际要求。补齐审计摘要 audit_summary，含真实总体状态、重要问题和未核实项。不可仅有同义嵌套键。已有结构和案例要求类型不一致时按案例类型交付，额外明细另存报告|
|output_contract_check|合同是对象时依次取非空 required_fields、fields，再取除描述、schema、前两项外的键。原始数组逐项按字符串处理。若工单用字段对象，Agent 另取 name/field/key 识别真实字段并逐一核对，不能把字符串化对象当作正式键。记录 expected_keys、missing_keys。没有指定键不制造合同|

源件与导出件参数可重复。程序逐件查当前文件、字节数与 SHA-256，已声明的源件或导出件缺失时先写结果，将默认 completed 降为 partial，保留已有失败状态，退出 1。否则组装工具可返回 0，即使缺合同字段或 audit_status 失败。附加对象按顶层同名键后写覆盖，在检查键之前合入，可以独立测试覆盖行为。生产中只交由 Agent 填真实特有信息，不得利用合并覆盖正确 ID、状态或哈希。缺少关联的证据 JSON 与缺少已声明的源件或导出件分别处理，前者也必须由 Agent 核实。组合时以分件索引和清单路径补齐各子图依据。不要从按后缀猜测的文件名填入不存在的 EPS/TIFF。只有结果文件不代表已有实际图件。

终审要求能打开、能继续编辑、图文与原文一致。首轮尽早落盘。图面错误回 科学规格 或对应操作，排版错误回 布局与视觉规则，数据错误回 表格提取与对表 或 统计与编码，导出错误回 导出，缺合同字段回 结果组装。修正一个原始事实时检查相关条、通道、直标、要点、正文、图注、来源、预览、组合和哈希，非目标事实保持。Agent 负责重新选写必要文案，不能假设存在自由文本自动同步引擎。输出质量不足须在预算内返修，未能修好披露限制，不能以工具自行放行为理由提交错误成品。

