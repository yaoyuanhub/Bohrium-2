# 学术演示制作接口

按 SKILL.md 的顺序工作。只读当前操作相关小节。指令中的路径代表实际输入或输出，示例属于虚构的课堂数据，不用于正式选材。工单规定的页数、语言、可改范围与合同优先。工具不发模型请求。

## 运行环境

平台把 /app/submission 安装到 /skills/weekly-skill。以下命令在安装目录下执行，也可以把脚本写成绝对路径。本地将 /input、/app/work、/app/output 映射到三个独立目录，JSON 中图片相对于计划文件，其他命令行相对路径从当前目录起算。保留源文件只读，每次尝试使用新输出路径。路径有空格时加引号。

使用 Python 3.10+。先看现场资源和版本。经许可且环境支持时可运行：

```sh
python -m pip install "python-pptx>=1.0" Pillow
python -m pip install PyMuPDF
```

第二条仅在需要自动核页和逐页转图时用。另需安装并可执行的 LibreOffice，Windows 在两个命令都缺失时可用本机已授权的 PowerPoint 和 Windows PowerShell。若不能安装，保留原料与计划并说明缺什么。Windows 输出中文可设 PYTHONIOENCODING=utf-8。无须云端服务。

运行库来自同名 PyPI 分发包。python-pptx 使用 MIT 许可，依赖 lxml（BSD）、XlsxWriter（BSD-2-Clause）、typing-extensions（PSF）与 Pillow（MIT-CMU）。PyMuPDF 由 Artifex 提供，按 AGPL 或适用商业许可使用。LibreOffice 由 The Document Foundation 提供，主要采用 MPL 2.0。Microsoft PowerPoint、系统字体按各自许可使用。本包没有分发第三方程序、字体、模板或原始论文。图片、文字和模板由实际输入方授权。测试环境为 Python 3.11.7、python-pptx 1.0.2、Pillow 11.3.0、lxml 4.9.3、XlsxWriter 3.2.9、PyMuPDF 1.27.1、Windows PowerPoint 16.0。Office 版本、主题及字体可能改变换行、图表或隐藏页处理。依赖项与具体环境以实际探测为准。

## 检查

```sh
python slides.py inspect INPUT.pptx REPORT.json
```

先建立 REPORT.json 父目录。工具不保存输入。报告含源摘要、原尺寸（英寸）、母版数、默认母版的 layouts 和有序 slides。每个版式的 index 为零基，槽位含 idx、类型、名称及两位小数的框。页码从 1 起，layout 是名称，notes 无备注时为空。shapes 每层从 0 起，框保留三位小数。text 和按段落铺平的 runs 记录文字、显式字号、字体和粗体，null 可能是继承。表格读 rows，图表读 chart_type、首绘图区 categories 和所有 series。chart_data 提示读取不全时须另开成稿确认，不补猜快照。children 为组内局部坐标和索引。不要把它们当作可直接编辑的顶层序号。报告坐标有舍入，需要精确值时读取原生 EMU。检查文件一律与 source_sha256 绑定。

## 计划与建稿

```sh
python slides.py build PLAN.json OUT.pptx --template TEMPLATE.pptx
```

只用于获准新建。会清除样页，保留模板布局、主题、母版、尺寸。省略模板时采用 13.333 × 7.5 英寸默认画布，默认槽位不保证随尺寸缩放。成功后查看 OUT.pptx.report.json 的 plan_sha256、template_sha256、deck_sha256、pages，另做导出和审计。

- slides 为非空数组，逐项依序成页。required_slides 为真值才检查相等，字符串 "2" 不等于 2，0 跳过。每页必有 title。role 缺省按 body 选布局，报告未提供则记 null。body 是字符串或逐项转文字的列表。notes 写讲稿，evidence 写字符串数组，transition 写过渡。仅 notes 或 evidence 非空才建备注，顺序为讲稿、Sources: 及逗号空格分开的来源、Transition: 及转场。seconds 进入报告。受众、总时长、问答、额外证据和页记录可在计划内保留，工具不会核算或自动制作问答。
- 有 layout_index 时直接转整数索引，越界报错。使用实际零基非负值。自动模式按角色转小写，cover/title 依次找 title、cover，其他有视觉找 two content、picture，其余找 title and content、content。每个词先扫完全部版式，再试下一词；不分大小写的名称子串，最后找 blank 或取末项。没有自动翻译。
- 新页标题按类型含 TITLE 选面积最大的槽，可能命中 SUBTITLE。同面积取遍历首个。只有原始小写 cover/title 的正文找 SUBTITLE，其余找 BODY、OBJECT、CONTENT、TEXT。相同选择法。正文与标题同槽则另加框。模板命中槽继承主题。其他标题少于 48 字符取 26 pt，否则 22 pt，均粗体。独立正文槽有视觉且宽严格超过页宽 58% 时只将宽写为 42%，继承高度可能变 0。面积最大的槽可能在右边。遇重叠可指定已检查的仅标题版式或改视觉框，翻看实页。新正文框及无模板正文按面积 A（平方英寸）和含换行字数 L 取 int(16+A/7−L/95)，限制在 15–22 pt。
- 每页可给一个 visual。box 为英寸 [左,上,宽,高]，1 英寸 914400 EMU。转换后起点非负，宽高正。建稿框为空或未给时，有正文用 [0.50W,1.45,0.43W,H−2.25]，没有正文用 [0.85,1.35,W−1.70,H−2.10]。右边与下边不预裁。caption 独立成框，左和宽跟原框，在原框底下 0.04 英寸处，高 0.35 英寸、10 pt。为图注、坐标和页脚留空间。
- image 给 path，按原像素比例等比居中。只有位图就引用，不测像素推数。table 给二维 rows，最长行定列，缺项留白，首行 15 pt 粗体，其余填入格 13 pt 非粗体。bar 给 categories 和 series，系列以 name、values 按序提供，每项都需可溯源，数值个数自行对齐。成品为簇状竖柱，line 为带点折线。多系列才显示图例，有主网格。用正文、图注或标题写明单位和必要限制，检查原生数据缓存与嵌入工作簿。

## 修改

```sh
python slides.py revise START.pptx EDITS.json NEW.pptx
```

先渲染、检查原件。动作数组逐条生效，后项看前项结果。每项给 page、type、evidence，另把理由、来源、主张、视觉和讲稿连到页记录。shape_index 是顶层所有形状中从 0 开始的位置，不是 ID、槽位 idx 或图表序号。页码传正整数，行列传非负整数。库可能接收负列号、负布局号和布尔页码，勿依赖。缺证据的程序报告会留 null，必须另外说明。成功保存 NEW.pptx 后写 NEW.pptx.report.json，含起点、动作、新稿摘要、页数和按序 page/type/evidence。用实际前后对象、XML 及预览核准旧值、新值和理由。

| type | 字段和边界 |
|---|---|
| replace_text | before、after 为字符串。先按页和可选索引找包含 before 的唯一文本形状，再查恰好一个段落有一次非重叠匹配。区分大小写。不能跨段或传空旧串。跨 run 时新串继承首个相交片段，保留首尾及未命中样式。 |
| table_cell | 先找唯一表，再以 row、column 取格，before 必须等于整格。按上述段内规则替换成 after。空格或多段内容可能无法改。 |
| notes | 真值 before 要能命中，会替换所有非重叠匹配。缺失或空串将用 after 重写整段备注，能新建备注。自行保留来源、转场，不保证备注富文本。 |
| chart_data | 指定唯一图。把检查报告原有的 categories 和 series 完整复制成 before_categories、before_series。旧值逐项严格比较。另给新 categories、series，类别可变，系列数必须不变。不会联动文字、表格与备注。先确认是受支持的原生类别图，检查是否共享、含外部链接、公式或特殊关系。 |
| add_table、add_bar | 追加 rows 或 categories、series。省略 box 用 [7,1.6,5,4.5]，显式框按传值。无自动让位或图注。 |

出现歧义、同路径、旧值错误或不支持的动作即停。全部成功才保存，空数组可另存。事先已存在的目标可能仍在，写盘和报告不保证原子性。旧值校验失败须重新定位。不支持组内编辑、换图、增删系列、重排、删页、自动迁移母版。仅在获准且环境支持时另行原生处理，复核未授权对象及共享部件。无法保障时保留未完成状态。

## 渲染与审计

```sh
python slides.py render INPUT.pptx NEW_PREVIEW_DIR
python deckcheck.py INPUT.pptx REPORT_DIR
```

每版使用新的空预览目录。按 PATH 先找 soffice 再找 libreoffice，使用目标内独立 .lo-profile。找到却失败不切换。Windows 双缺才由 PowerShell 驱动 PowerPoint COM 只读导出。渲染子进程限 180 秒，仍受案例剩余时间约束。PDF 与 PPTX 同名。能导入 fitz 时核页数，再以 1.4 倍生成无透明通道 slide-01.png 起的逐页图。无 fitz 时只保证 PDF，另查页数与内容。隐藏页可能造成页数不符。工具不清旧产物也不判同名 PDF 是否新鲜。记录版本摘要、命令、返回码和新生成文件，禁止沿用旧预览。

审计只查顶层。deck-audit.json 中零页、越界超过 9525 EMU、显式文字低于 8 pt、普通图片比例相对误差严格超过 5% 为硬错。浮点先判后舍入。无 TITLE/CENTER_TITLE 槽仅告警。至少三页且不足 N−1 页出现纯数字短文本也告警，至多三字符，不等于真实页码。text_runs 统计非空文本形状。多母版时 layout_count 覆盖所有母版。组内、表格、坐标轴、字体继承、裁切、遮挡和科学事实仍须看原件。告警如违反工单仍要处理。

命令成功返回 0，用法错误返回 2，其他问题非零并给诊断。审计有硬错返回 1，也写报告。一个制作命令不代替其他步骤。实际内容、工单、时间、来源和状态由运行者按原合同复核和填写。

## 仅供理解接口的最小示例

example-source.txt 是虚构记录，example.json 是作者预先写好的两页计划。示例假设不要求模板。目录名可改，用新版本路径。若使用模板，必须先按实际布局重新核对索引 0 和 5。

```sh
python slides.py build example.json demo/v1.pptx
python slides.py render demo/v1.pptx demo/pre-v1
python slides.py inspect demo/v1.pptx demo/before.json
python deckcheck.py demo/v1.pptx demo/check-v1
```

示意输出为两页可编辑稿、v1.pptx.report.json、pre-v1/v1.pdf、有条件的两张 PNG、before.json 和 check-v1/deck-audit.json。第 2 页图中列值为 84 与 29 毫秒，查看工作簿与原始行。假设只授权换一种说法，在看过本版后将下列数组另存为 demo/edits.json。

```json
[{"type":"replace_text","page":2,"before":"每种状态只测一次","after":"两种状态各测一次","evidence":"example-source.txt L5"}]
```

运行 `python slides.py revise demo/v1.pptx demo/edits.json demo/v2.pptx`，应有 changes=1。对 v2 另做渲染、检查、审计，逐页核对。示例没有正式 case_id，不冒充现场结果。
