# 离线工具使用手册

## 安装和调用

把这些文件平放在同一安装目录 K。Python ≥3.10，Matplotlib ≥3.6。开发验证组合为 Python 3.11.1、Matplotlib 3.10.6、Pillow 11.3、lxml 5.3、PyMuPDF 1.27.1、python-pptx 1.0.2、Poppler 25.12、Playwright 1.52 与系统 Chrome。按需在获准的准备环境用 python -m pip install matplotlib pillow lxml pymupdf python-pptx playwright 安装，浏览器可预装 python -m playwright install chromium。Poppler 的 pdftoppm、pdftotext、pdfinfo 和可选 Inkscape 要在 PATH 内。可另备 Cairo 系统库与 pip install cairosvg。生产时只用可用环境。检查字体可用 matplotlib.font_manager.findfont(FontProperties(family="DejaVu Sans"),fallback_to_default=False)，再用 matplotlib.ft2font.FT2Font(路径).get_charmap() 比对字符码和实物。字体替换可能改变文字位置，留意嵌入权限。

以下命令均在工作区执行，省略公共前缀 python "$K/diagram.py"。例子互相独立。路径含空格加引号，先建报告文件的父目录。规格与报告用 UTF-8 JSON，输入兼容 BOM。普通运行错误返回 1，参数错误 2。非零先查 stderr 和本轮写出的诊断，勿拿同目录旧稿冒充本轮成功。缺依赖只影响使用它的操作。示例值须替换成真实来源、对象与工单约束。

## inventory 清点

    inventory /input brief.json --find "Panel D" --find "Yield"

先看 case_id、output_contract 与 files 的相对 path 和 bytes。递归路径排序，跳过符号链接。workorder 只展开名字含 workorder 的 JSON，忽略名称大小写，按原序深搜，file、pointer、value 保留空容器，数组从 0 开始，根指针为空，~ 和 / 写作 ~0 和 ~1。坏 JSON 会中断，另读 task.md 及其他文件。无检索词不打开 PDF。词两端去空、精确去重，空词报错。PyMuPDF 在各物理页连续同块内合并空白，不区分大小写，词端为 ASCII 字母数字时要求对应外侧非 ASCII 字母数字。pdf_sources 按路径给出 pages、pages_without_text、matches。每词 total 计全量，hits 至多 12 条，page 从 1 起，context 前后至多 100/160 字，box_display_pt 是旋转显示坐标下词框并集。不要据此证明完整数值。password_required、解析错误或缺库看各文件 issue，空页另看原页或自行 OCR。

## draw 与 layers

    draw scene.json direct
    layers route.json placed

合成示例。记录 log.txt 第 2 行说明先对焦再曝光。保存 route.json 如下。

    {"nodes":[{"id":"lens","label":"Focus","source":"log.txt L2"},{"id":"shot","label":"Expose","source":"log.txt L2"}],"edges":[{"id":"next","from":"lens","to":"shot","type":"flow","source":"log.txt L2"}]}

实际调用 python "$K/diagram.py" layers route.json placed 将留下 placed/placed.json、figure.svg、figure.pdf、figure.png、evidence.json，后四件也在 placed 下。预期两列，一条向右依赖，三项来源。若只说明同场出现，回源重新判定。把节点各加 xy 如 [0.24,0.5] 和 [0.76,0.5] 即可另存 scene.json 直接 draw。按工单改字先定位 shot-label 内真实文字，没 ID 时精确改叶节点并自行记差，重导保护 lens 和 next。

draw 使用 Agg 和约束布局。size 英寸默认 [9,5]，dpi 220，font 默认 DejaVu Sans，可给 title、legend（整图左下 0.02,0.01，9 pt）。SVG 可选文字，PDF 字体类型 42。ID 兼作 gid，全图登记唯一，source 须有值，evidence.json 直接按 ID 查来源。节点 xy 取左下为原点的单位正方形中心坐标，wh 默认 [0.22,0.13]。尺寸须正，名义边框可贴边，另有 0.006 留边需看裁切。fill 默认 #e7f1f3，fontsize 11。标签 ID 追加 -label。节点、文字分别在第 3、4 层，边在第 2 层。

边必须有 id、source、from、to 和 type。flow 与 activation 都为实心箭，inhibition 端括号，association 无头，transport 开箭。未知类型或悬空端点失败。弧线按框裁切，bend 默认 0，uncertain 真取虚线。return_y 指定框顶之间的上绕高度，同中心左右分开 0.035。单给 feedback 不改变 draw 路线。可加 label 与 label_xy，未给坐标用中点或回线路径高度，8 pt 上移 3 pt。

layers 只接有依据的有向图。拒空图、节点重号和未知端点。feedback 真才移出前驱集，默认补 bend 0.38。其余去重按最长前驱深度分列，CycleError 停止核查。父位置取上一阶段各父节点行中心比例均值，同值按输入次序。若有 F 条反馈则 m=min(0.28,0.08+0.04F)，否则 m=0。第 j 条反馈高度 1−m(j+0.5)/F。C 列，最大行数 M，本列 n 项，零基列 c 行 i 的中心为 ((c+0.5)/C,(1−m)(1−(i+0.5)/n))，尺寸 (0.72/C,0.49(1−m)/M)，覆盖旧坐标。节点按宽 21 包行，不按连字符拆。缺 size 用 [max(6,2.6C),max(4,1.6M)]。先存 placed.json 再 draw，失败也可能有布局。

数据例另存 scene.json 如下。

    {"xlabel":"Time (s)","ylabel":"Power (W)","series":[{"id":"s1","csv":"run.csv","x":"time","y":"power","error":"sd","label":"Batch A","kind":"line","source":"run.csv all rows"}]}

series 键存在就优先，空数组只得空轴。CSV 相对规格所在目录，首行列名，按原行读取，缺列、无数据和非有限数失败。kind 缺省 scatter，line 用圆点连线，其他类型另写代码。可选 error 是非负纵误差列，灰色帽宽 3，独立轴图例。误差与标签不另登记。

## tree

    tree parts.json groups

    {"root":{"id":"probe","label":"Probe","source":"drawing A","members":[{"id":"tip","label":"Tip","source":"drawing A","membership_source":"drawing A inset"}]}}

每层 id 唯一无空白，label、source 及非根的 membership_source 非空白。仅有 members 子项时检查 columns 为 1 到孩子数的整数，不收布尔，默认最多两列。可填 fill，外层可设 title、font、dpi。Pillow 用 Matplotlib 定位的 15 px 字形测显式行，标题区 16+21×行数，宽至少最长行向上取整加 32。叶最窄 108，标题下 16。组按行排，列取最大宽，行取最大高，间距 12，左右及底部各 16。画布外空 12。hierarchy.svg 嵌套平移组与 hierarchy-map.json 的 objects 记录 parent、label、source、membership_source、绝对 box_viewbox。自动 proof 一次，默认 180 dpi。若导出失败可从源稿修复，勿把嵌套面积解作比例。

## patch 与 simple

    patch original.svg change.json revised.svg
    simple original.svg small.json alt.svg

change.json 示例，要求目标为具有独立 ID 的叶文字。

    {"protected":["scale"],"edits":[{"id":"caption","field":"text","old":"Lamp","new":"Lamp A","source":"task.md L3","reason":"identify channel"}]}

small.json 示例为 [{"id":"caption","field":"text","old":"Lamp","new":"Lamp A"}]。两者都需 lxml，禁止同路径，依次按当前精确字符串检查旧值，text 不能含孩子。全部成功后才写。simple 仅要求每个目标唯一，支持 text、x y transform fill stroke stroke-width d style width height，无日志与保护。patch 全局 ID 去重，source 和 reason 不得空白，可另改 stroke-dasharray marker-start marker-end points cx cy x1 y1 x2 y2。属性原不存在可省 old。直接 marker 只准 none 或指向真 marker 的 url(#tip)，整串 style 另核计算样式。受保护子树按含注释 C14N 的 SHA-256 核定。输出同名 .edit-log.json 记原件摘要、保护摘要与各步 after。

对线性纵轴 rect 可用 {"id":"col","source":"axis and data row A","reason":"recalibrate","old":{"y":"30","height":"60"},"bar":{"ticks":[[0,90],[4,10]],"value":2,"baseline":0}} 替代一项。bar 优先，用两个不同数据值和不同本地 y 做有限线性插值，基线也按数据值换算，小 y 和绝对差按十位有效数字写入。回读应为 50 和 40。

## links 与 ports

    links placed/figure.svg topology.json links.json
    ports wire.svg pins.json ports.json

上方 route.json 将 nodes 键名改为 objects 就是 topology.json。对象给 id、source，可加 label 及 label_id。未指定标签 ID 先找对象 ID 加 -label，找不到读对象子树，各非空片段去边空后空格连接，再查原样子串。edges 给 id、from、to、type、source，端点必须在声明内。SVG 重号会停止。elements 中 observed 和 observed_markers 包括可能隐藏的文字和子树内含 url( 的标记或样式，未列关系与实际方向自行查。有 issues 写报告再报错。

另一个例子，wire.svg 内光路从 a 框右中至 b 框左中，定义 tip 已核对，设计接口误差不超过 0.2 个根单位。pins.json 如下。

    [{"id":"beam","source":"optical plan A","marker":"tip","tolerance":0.2,"from":{"id":"a","anchor":[1,0.5]},"to":{"id":"b","anchor":[0,0.5]}}]

数组非空，连接器唯一，比例各在 [0,1]，容差有限非负。Playwright 优先自带 Chromium，再查 chromium、chromium-browser、google-chrome，最后 chrome 通道。离线 data 文档禁脚本，拦截网络。通过每个元素屏幕矩阵和根逆矩阵换算边框 getBBox 锚点和弧长两端。计算样式只有起头时反序，两头或无头时 marker、distances 为空值。报告 from、to、ends、marker、distances 与 issues，标记不符或欧氏距离严格超限等写后非零。找不到唯一元素、无面积、无长度、关键引用无效或浏览器故障可能无表。不要用轮廓箭代入。

## claims

    claims /input facts.json final.svg review.json

    [{"id":"delta","source":{"file":"read.csv","record":2,"column":"t","quote":"6"},"target":{"id":"note","text":"Change 2 s"},"calculation":{"value":{"file":"read.csv","record":2,"column":"t","where":{"mode":"on"},"unit":"s","unit_column":"unit"},"reference":{"file":"read.csv","record":1,"column":"t","where":{"mode":"off"},"unit":"s","unit_column":"unit"},"operation":"difference","places":0,"label_template":"Change {value} s"}}]

例中 off 为 4，on 为 6。根内 file 按 pointer、record、PDF page、全文优先顺序取 quote。JSON 指针见清点，数组下标不可有前导零，空指针取根。CSV record 从表头后 1 起。PDF page 从 1 起，需 pdftotext，勿用布尔。每进程缓存 32 个 JSON、32 个表和 64 个文本或页条目，换源另起命令。NFC、空白归一、区分大小写，拒空及截断符号、千分组、小数或指数的数字片段。普通词可子串匹配。target 用 SVG id，或 PPTX 的 page 与可选顶层 shape_id，例 {"page":1,"shape_id":3,"text":"Lamp"}。后者需 python-pptx，递归取组、文字、表和图表系列名及值。没给 text 和计算只能说明对象存在，隐藏文字也可能命中。

可选 calculation 的两操作数必须同单位、有限，CSV 用 where 精确核主体、unit_column 核单位。JSON 可用 {"file":"a.json","pointer":"/t","unit":"s","unit_pointer":"/unit"}。x=value，y=reference。difference 求 x−y，拒 %。percentage_points 只收 %，求 x−y 并显示 pp、百分点或 percentage point。ratio 求 x/y。relative_percent 和 relative_decrease_percent 分别为 100(x−y)/y 与其相反数，均显示 %。分母不可为零。模板恰一个 {value} 且还有非空上下文。places 为整数 0–12，Decimal 半入远离零，保留尾零并消除负零。只在计算时统一数学负号。

核对 artifact、artifact_sha256、claims 中的 locator_check、issues、recomputed 的操作数、单位、未舍入值与 display、display_found。review_ids 有项目时写后非零。空表、重复主张或 SVG ID、主源越根、缺键或 PDF 子进程失败可能直接退出。计算越根与一般定位失败逐项回查。

## proof

    proof revised.svg release --before original.svg --protect scale --dpi 200

每次从源文件导同 stem PDF，pdftoppm 从第 1 页转 PNG，Pillow 解码与白底求差，全白失败。独立默认 200 dpi，须正整数。优先 Inkscape。无此程序且含 marker、pattern、mask 或 filter 就用上述浏览器，即使未引用也如此。简单图用 CairoSVG，仅导入缺失才用 PyMuPDF。运行故障不自动换引擎。浏览器只接受 data: 或片段图像。无符号十进制宽高裸数等同 px，in 为 96 px，pt 为 4/3 px，pc 为 16 px，cm、mm 依此换算，缺值或百分比取 viewBox 尺寸。非正、非有限、解码失败会停止。CSS 零边距原尺寸打印背景。不同引擎可能改变页框、字体和标记，实际打开检查。

export-check.json 给 source、sha256、dpi、editable_ids、renderer、pixels、ink_bounds。重复 ID 拒绝。有 before 才按 ElementTree 规范化子树比较 added、removed、modified 和 protected_changes，保护项消失、原不存在或变动写后报错。reference-render 下有 before.pdf 和 before.png，同像素给 difference.png 与 changed_pixel_bounds（相同为空），尺寸不同仅加 original_pixels。保护摘要不能排除祖先、引用或共享规则影响。

## verify

    verify /input/case.json /app/output map.json --draft draft.json
    verify /input/case.json /app/output map.json

若合同确需这些字段，草稿例如 {"case_id":"optics","status":"complete","editable_source":"beam.svg","export_artifact":["beam.pdf","beam.png"],"mapping":"map.json"}。ID 按案替换。列表合同逐键必需，字典先取 required，只有 properties 时不另推必需项，两者都无则取所有键。properties 的 type 支持 JSON 七类及并集，布尔不算数。另核深层条款。

显式文件相对输出根，加上 editable_source 与 export_artifact 字符串及数组，嵌套对象只走 path/file/filename/files/artifacts/pdf/png/pptx/svg/preview。自动收 pptx svg pdf png eps jpg jpeg tif tiff。必需字段在 success、completed、complete、ok、成功、完成（忽略大小写）时各自须有实物。所有声明包括部分交付都查根内真实非空文件，按路径去重。SVG 需根与可编辑元素，PPTX 验 ZIP 和各页，PDF 通过 PyMuPDF 逐页读，缺库才用 pdfinfo。位图验格式再解码，EPS 只查文件。两字段各恰一 PPTX 与 PDF 时验页数，仍要核角色与图面。带草稿通过才以输出根临时文件原子替换 result.json，拒非有限 JSON。否则只读既有结果，成功打印实查数量。失败不代表历史结果已删除。

## demo

安装者按需执行 python "$K/diagram.py" demo。合成示例由 example.py 在临时目录构造，采集画面分到色调与纹理再融合，拒收才重采。独立子命令检查 9 项来源、回路高度、标签 ID、无标志环拒绝，以及曲线 CSS 反接后两端距离各 180。成功清理临时目录，失败按 stderr 位置查 steps.log 和各段材料。此测试需要绘图和浏览器环境，不参与日常任务。

