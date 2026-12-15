# 工具边界和输入画像

统一通过 `python3 scripts/studio.py 子命令 参数` 调用。生产工具只读实际输入，在指定工作区写临时文件，不联网取材、不自动安装、不读取账户。分别为各子命令提供 `--help`。路径允许中文和空格。诊断可输出 JSON，精简控制台不截断落盘事实。

- `probe` 参数见入口，另有 `--resources-file`。默认目录同入口。按显式、当前目录下 `environment/resources.yaml`、`/app/environment/resources.yaml`、`/input/resources.yaml` 取首个存在文件，预览 4000 字。递归按路径排序，含相对/完整路径、扩展、字节数。读 case 对象，ID 优先 `case_id` 再 `id`，保留 output_contract、expected_outputs、required_files、output_files、deliverables、target_formats 等已给提示，坏 JSON 报错不假装空任务。任务预览 12000 字并记全长。报告系统、解释器、工作目录、命令路径、缺失项、模块能否实际导入、可用字体和建议后端。建议不等于实际调用。
- 探测 Poppler 文本、图像、页图、元信息与字体工具、Tesseract、librsvg、Inkscape、CairoSVG、Chromium 系、Playwright、Office、TeX、Ghostscript、Fontconfig、MuPDF、ImageMagick；模块覆盖 fitz、pdfplumber、pypdf、Matplotlib、NumPy、pandas、SciPy、Pillow、lxml、CairoSVG、svgwrite、ReportLab、openpyxl、YAML、WeasyPrint、Playwright、pytesseract。只给实际用到的工具声明相应依赖。可探测不等于所有都必装。字体从 fc-list 的 family 去重，Windows 无该命令时可查系统字体目录。优先 Arial、Helvetica、Liberation Sans、DejaVu Sans 等拉丁字体和 Noto Sans CJK SC、Noto Sans SC、文泉驿、思源黑体等，取匹配的前 3 个拉丁和前 2 个 CJK，补一般回退栈。
- `extract --file PATH [--out JSON] [--render-pages-dir DIR] [--no-ocr]`。PDF 优先 PyMuPDF 全页取文字，记从 1 起页号、去边空白字符数、文本与 ocr_used。指定目录才常规渲染，150 DPI、前 12 页。pdfplumber 即使已有文字也尝试提表，去空行，每表留前 50 行及总数、页号与表序，主后端不可用也补文字。没有任何页记录才试 pdftotext 的布局模式，缺页图用 pdftoppm。默认仅去空白后字符数小于 20 的页尝试 Tesseract，仅成功且非空才替换。已有页图按页取，若整组无图可用才尝试 200 DPI 补图，临时图放工作区。不能推定第 13 页已 OCR。无 OCR、仅部分页图时保留可读结果并说明。文本预览或抽取不能代替查看原图。
- CSV/TSV 分别按逗号和制表符，UTF-8 允许 BOM。JSON 行对象数组按首次出现并集确定列，对象形式单独保留顶层键与内容。Excel 列工作表名，画像读首表，制图可选表。列名、行数、前 15 行样本、非空与缺失数。非空值均可转浮点才列数值极值与均值（6 位小数），否则返回按出现序去重计数与前 30 个类别。Excel 缺失和非标准数值须回源。表预览不是清洗器。
- SVG 保留 viewBox、宽高、顶层组 ID/标签/子数、元素数、marker、位图数、文字 ID/实体 ID/x/y/字号/全文、属性与内联字体。XML 无效给原因。文本按 UTF-8 读全，留行数、字符数，前 50 个 Markdown 标题、前 100 个带单位数值线索及 1 起行号、160 字上下文。匹配常见浓度、时间、温度、尺度、压力、电气、质量和倍数，仅作提示，百分数、负号、复合单位可能遗漏，控制台文本只预览 500 字。

### 4.2 从决策到中间表示

提供一个字段清晰的 UTF-8 JSON 契约和真正能填的空白骨架，分支不相关字段不用填。规格到图形不可再让模型猜数。CLI 与指令统一使用下列语义。

|对象|接口与默认行为|
|---|---|
|摘要根|schema_version、case_id、diagram_type、title、subtitle、panel_label、journal_preset、layout、canvas、font_family/font_size/sub_font_size、sources、panels、nodes、edges、embedded_bars、insets、scale_bar、legend、annotations、uncertainties，按需 data_encoding。常用版本 1.0.0|
|来源|sources 列 id/file/notes。source_ref 用 file/location/evidence 三项，证据简短但能判明主体和条件。未决项含 element_id、severity、reason。与数值有关的行号和来源版本要找得到|
|层级|按先非空优先读 panels/stages/compartments，面板 id、role、title，可写 takeaway、fill、stroke、header_bg、text_color。节点集合 nodes/entities，id、panel、label、entity_type，可带 sublabel、badge、rank、shape、尺寸或自由坐标、显式样式、encoding。panel 作标准归属，横排可读 stage，区室可读 compartment。节点无归属按首板排，内条必须显式指板|
|关系|edges/relations。id 缺时按 1 起顺序生成 e 加序号。source/target 引节点或面板。relation_type 优先，其次 flow_type，缺省 causal 仅是绘制回退，Agent 不得让未知关系落到此值。可选 label、source_port、target_port、curve_offset、stroke、stroke_width、stroke_dasharray、marker_end|
|量化与辅助|条组 id/panel/title/unit/max_value/items，项 label、数值 value、可选 error/color。局部框 id/target_node/title/details。尺度 label/width_px。图例 kind/label 及通道参数。注释 id/text 可配 x、y。均按实际添加来源|

`validate --spec FILE [--out FILE] [--strict] [--source-data TABLE --category-col NAME [--value-col NAME]]`。顺序与结果需一致。

1. nodes 须为列表，总体至少有节点或条组。面板、节点 ID 非空，各类内部唯一，边 ID 在边内唯一。节点标签非空，已声明面板时引用须存在。边端点必须存在于节点或面板集合。条组不能空，所指面板须存在于已声明集合，条值须为数值。以上为错误。不要把渲染时跳过坏边当作合法输入。
2. 以下为提醒。无标题，four_stage 缺 problem/method/results/conclusion 之一（mechanism 计入 method），长标签去边空白后大于 48 字符，未识别的边类型，待证关系未登记，节点、边或条组既无来源也无同 ID 未决记录，有关系或条却无图例。节点数大于 22 或边数除以 max(1,节点数) 四舍五入到 2 位后大于 2.2 提示拥挤。来源存在性可识别非空字符串、至少一项非空的字典、非空列表。程序的粗检不验证面板、尺度与所有证据真实性，生产仍按完整证据执行。
3. 只在源文件和类别列同时提供时运行同步检查。支持 CSV/TSV 和 JSON 行数组或含 rows/data 的对象，此接口不直接接 Excel。类别去首尾空白、除空、按首次出现序去重。同类最后一个成功解析的数值供比较，别据此证明多时点正确。类别列不可读或无类别报错。图例仅取 kind 为 node、series、category、bar 的项，取 data_category 否则 label。如果存在任何这类项，以其为准，否则用非空条标签。分别报原表有而当前列表无、当前列表有而原表无，均为错。并非重复次数检查。
4. 指定数值列且读出有效数值时，逐个已有条按 label 匹配同名源值，绝对误差严格大于 `max(0.001,0.01×|源值|)` 才报错，等于阈值放行。源列拼错、无可比值、条缺失或只有正文声称某数，不能靠此检查排除错误。保留工具层有限范围，Agent 必须另外看真实图，不在无证据时宣称数值已验。
5. 报告 status、errors、warnings、metrics、data_legend_sync。指标含布局、角色、面板/节点/边/条组数、密度、拥挤、节点/边来源覆盖率（4 位、分母空按 1）、比例尺标志。同步块含 source_categories、figure_categories、missing_in_figure、extra_in_figure、value_col_checked、value_mismatches，不触发为空。FAIL 退出 1，有提醒 PASS_WITH_WARNINGS 默认 0，严格时 2，干净 PASS 为 0。不要默认开严格。编码错误另按 编码校验 区分。

## 原树编辑

`edit --input-svg FILE --ops JSON --out-svg FILE --out-changelog FILE`。接收数组或包含 operations 的对象，按 op 或 action 顺序执行，操作带 reason。保留在用的 SVG、xlink、inkscape、sodipodi、rdf、dc、cc 命名空间语义。重新序列化不要求字节相等，不能以“ID 还在”替代未授权属性、文本和结构的核查。无目标时不要偷偷另找同名对象。

|动作|字段、命中顺序、作用域和边界|
|---|---|
|update_text|target_id 命中 text 直接改，否则在组中找首个 text，再回退 ID 加 -label，原目标不存在也试该后缀。new_text。单 tspan 单行仅换文字，已有多段需重建时沿用首段 x 或父 x 或 0，首行 dy=0，后续 14，逐段样式可能丢失。原无 tspan 直接设文本。需要保留多段样式先选择安全范围，不能安全完成须披露|
|replace_text|全图 text，find/replace，regex 默认关。按读序，tspan 之间以换行拼接，只有实际变化算命中，记录计数和前后。只在授权全局时用|
|update_style / update_attr|按 target_id。style 对已有内联声明逐键合并，否则写展示属性。attrs 逐键改属性，null 删除。只记涉及键|
|add_node|layer_id 默认 layer-nodes，无则建。有 id 用其值，否则按操作序号命名。默认左上 60,60，148×48 圆角浅蓝框，字号 11.4、标签取 label 或 ID，支持 fill/stroke/source_ref|
|add_edge|默认 layer-edges，(x1,y1)=(50,50)，(x2,y2)=(180,50)。按给定坐标加直线，默认宽 2，负向关系 inhibits/suppresses/feedback_negative 画橙红 T 端，其余默认蓝实箭，可指定 stroke、relation_type 或 flow_type、source_ref。不是自动按节点路由|
|flip_edge_polarity|按组 ID 取首 path 或 line。new_relation_type 或 new_flow_type 默认 inhibits，设置 data-relation-type 与线色。支持将直接子级 -marker-end 三角端按顶点与底中点的方向换为垂直 T 端，保留标记 ID。其他端点仅可保证改色，T 反向不保证自动变为三角。不能据状态宣称端点已换，查真实几何、旧说明与图例，必要时在授权内补局部操作或报部分完成|
|add_annotation|默认 layer-annotations，x=34、y=24、字号 9.5、颜色 334155，带文字与来源|
|update_scale_bar|new_label 只更新 scale-bar-label，不自动重算长度。需重标定且有依据时另改线与端帽|
|sync_legend|默认 layer-legend，items 内先找 target_id，再按 match_label 精确找第一项。改首文字的 new_label、首 rect/line/circle 的 fill 或 stroke。层缺失失败。层在但无匹配项可能只给空前后列表，Agent 要查实际命中，不默认已同步|
|translate_element / remove_element / update_viewbox|保留已有 transform 后附加 dx、dy 平移。删除须存在父级，记录原片段至多 400 字符。画布仅写有传入的 viewBox/width/height|

逐项记录 0 起 index、动作、状态、reason、可用的目标、前后或错误。已识别的未命中或不支持操作记 failed 后继续，末尾仍写原树修改副本与 change_log.json，有失败退出 1，否则 0。坏 XML、缺必需操作参数或非法正则可能中止，不保证有部分文件。日志含版本、输入输出、source_preserving、summary 与 operations，计 total_operations、applied、failed、preserved_id_count、modified_id_count、added_id_count、removed_id_count，分别列修改/新增/移除 ID。保留计数按原末 ID 交集减显式修改集，只是近似指标。

### 5.2 实表图

`chart --data FILE --chart-spec FILE --out-prefix PATH [--out-mapping FILE] [--dpi 300]`。Matplotlib 非交互 Agg，SVG 字体 none，PDF/PS 字体 42，axes.unicode_minus 关闭。SVG、PDF、PNG 由同一绘图会话直出。默认 174×105 mm、约束布局，可设 width_mm、height_mm、font_sans。表格式同 表格提取，但 JSON 绘图仅支持行数组，Excel 用 sheet 或首张。chart_type 默认 grouped_bar。横纵必选 x_col/x、y_col/y，分组 group_col/group/hue，误差 err_col/yerr/error_col，按左侧优先。指定列须真实存在，错误提示可用列。按源中非空横类和系列首次出现序建轴，未分组用 series_label 或纵列名。跳过空横类、无效纵值，空串、NA、NaN、null、none、不可转数值均作缺失。分组和横类先建后筛，可能有零观测系列。图例/数值映射须看真实观测。

颜色优先 color_map，再按 0072B2、E69F00、009E73、D55E00、CC79A7、56B4E9、333333、882255 轮换，标记依次圆、方、上三角、菱形、下三角、实加、实叉、星。报告记录颜色、标记、有效观测等适用字段。

|chart_type|计算与绘制|
|---|---|
|bar / grouped_bar|同算法。每组每横类取均值，有可用误差列值先取其均值，否则重复观测用样本 SD，ddof=1；单观测无误差则不造误差，系列有其他误差时该点填 0。缺组均值缺失。位置步长 min(0.75/组数,0.36)，对称偏移，实际宽为步长×0.92，端帽 3|
|stacked_bar|按组次序逐类均值累加，宽 0.58，缺格以 0 作为堆叠占位，不得解释为实测零|
|box|先横类后组，仅非空组。宽 0.52，箱透明度 0.55，不画重复离群符号，叠全部观测点，NumPy default_rng 种子 42，横抖动均匀分布在 ±0.14。记中位数|
|heatmap|必须有分组列作行，x 作列，格取均值，空格留空。只有最小值小于 0 且最大值大于 0 才默认 coolwarm，否则 viridis，可显式 cmap。标注 2 位小数，色条带字段单位，映射留 4 位。Matplotlib 的矩阵色块可能为 image，须说明编辑粒度|
|line|均值与误差同普通柱。横轴全部可转数值才用数值坐标，仍按首次出现序连线，不自动升序。否则用分类索引。缺值断开。线宽 1.8、点 5.5|
|scatter|按组扫描原始记录，横纵均可转为数值才画点，不先取均值。点面积 38，透明度 0.88|

非热图去上右边框，纵向量值配浅虚网格。标题 11，轴标题 9.5，分类刻度通常 8.5，分图号 13。支持 x_label、y_label、x_unit、y_unit、title、panel_label、y_lim、legend_title、legend_loc。箱线与热图不另开系列图例。其他多系列总显示，单系列默认显示，可用 show_legend=false 关闭。data_mapping.json 含 schema_version、source_data、row_count、chart_type、axes、series_count、series、outputs 含 dpi、legend_bijection_verified。柱线保留 x_values、y_means、y_errors 等，缺均值为 null，通常 6 位小数。普通柱的 error_definition 是系列级，遇混合来源必须说明实际各格误差。图例生成标志是程序声明，不能作为逐项核验凭证。

### 5.3 矢量合成

`compose --panel LABEL:FILE` 可重复，另接 `--cols 2 --preset nature_double --width-mm N --title TEXT --out-svg FILE --out-manifest FILE`。常见 2–6 幅，非硬上限。第一个冒号处分开，保留其后盘符。缺路径或无文件报错。优先有效 viewBox，备选宽高首个数字、再 800×600。每件从 1 起加 p序号_ 前缀，长 ID 先处理，内部 url(#id)、href 和 xlink:href 随改。去声明和外根，保留可编辑内部矢量内容。默认仅去掉 ID 以 figure-panel-label 结尾的 text，其他文本不能盲删。注意单引号、外层样式继承、非标准 CSS、额外前缀和同名标签不保证自动解决，检查实图与引用。

列数夹在 1 到件数，行数向上取整，按行排。列宽 560，间距与边距各 28，标题带有标题 44 否则 8，每行高取最大等比高度加 24 标签带。组按位置平移、等比缩放、补偿非零 viewBox 原点。总宽 2×边距+列宽总和+列间距，总高为上下边距、标题带、各行、行间距之和。正的显式 mm 宽优先，预设无匹配回 180。按比例算物理高，组合器不自动限高。清单含版本、宽高、viewBox、行列及各 panel_label、panel_id、source_svg、placement 的 x/y/宽高。


### 路由参数提示
probe --input-dir DIR --work-dir DIR --output-dir DIR --out FILE [--resources-file FILE]。extract 仅列样本，务必另读全表。以非空字符串作 ID。编辑样式用 style 对象、属性用 attrs 对象、位移用 dx 与 dy。图例颜色用 color 或 fill，关系项 kind=edge 与 relation_type，连续项 kind=colorbar 与 colors。scale_bar 用 label 和 width_px。面板对象节点挂 panel，不同分支不要求给空值。
~~~json
{"operations":[{"op":"update_text","target_id":"figure-title","new_text":"修订后的标题","reason":"按作者指定措辞修改"}]}
~~~
~~~json
{"chart_type":"line","x_col":"time","y_col":"response","group_col":"arm","err_col":"sd","x_unit":"min","y_unit":"mV","width_mm":174,"height_mm":105}
~~~
sheet 可为表名或从零开始的序号。只在确有这些列时使用上述字段。分类色由 color_map 对象给定。箱图记 medians，散点保留 x_values 与 y_values。误差逐格见 error_by_cell，未实测为空。每个系列的 row_indices 是从 1 开始的数据行序号，不含表头。

