# 数据与制作接口

## 单份页记录

使用 UTF-8 JSON。以真实合同为准，下面是默认字典。保留额外必需键，逐项复查类型和内容。未知项目留空并披露。默认文件名均相对于最终输出目录。

- 根对象含 case_id（原标识）、status（success、partial、failed 或 stuck）、status_reason（字符串，仅成功可空）、result、evidence、uncertainty、sources、change_record。
- result 是对象。task_type 写 paper_to_ppt，audience 为听众，duration_minutes 为分钟数，max_slides 为整数上限，narrative_outline 是主线对象，slides 是页数组。deck_file 和 render_file 仅登记真实文件，缺失时用空串。
- narrative_outline 包含 research_question、background_gap、methods、conclusions、limitations 五段文字和 key_evidence 数组。每个关键证据项写 ref（人读定位）、claim、evidence_refs（编号数组）。
- 每页用 slide_id 从 S01 连续编号。role 取 title、background、method、result、discussion、conclusion。title 是实际标题，claim 是可证实判断，key_points、figures_tables_refs、evidence_refs 是三个数组，没有图表写 []。speaker_notes 为完整讲稿字符串，layout_ref 用实际版式名。编辑时如实反映未修改的原画面。
- evidence 是独立事实数组。每条含唯一 evidence_id（如 E001）、source_id、claim、kind、depends_on 数组、reasoning、anchor、interpretation（前提、含义和适用范围）。reported 写原文事实，inferred 依赖非空编号且写出过程，最终能追到直接事实。anchor 对象含 page（从 1 开始的物理页，未知 null）、printed_page（可用字符串）、section、figure、table、equation、quote（短引）。至少给物理页或章节，不适用的标号和推断引文留空。一个事实可以多页引用。
- uncertainty 对象的四个数组为 not_reported（材料缺口）、uncertain（读取或解释不确定）、inferred（推断编号及说明）、conflicts（两项来源、原值、处理及影响）。没有就写 []。
- sources 数组逐条包含 source_id、path、type（paper、supplement、template、deck、external）、readable（布尔值）及 notes。change_record 数组逐条包含 step 和 reason。报告实际修改和未解决问题。

## 逐页提纲

先写主线概览，再按页写下列内容。最后依次列四类边界、模板选用和真实渲染记录。页内编号各自单独加方括号。原生备注需有实质讲解，不能只有备注页码占位符。

~~~md
### S03 标题写本页可核实的判断
角色和版式
主张
- 条件或做法
- 支持主张的读数
图表定位或无
证据 [E003] [E004]
讲稿按衔接、解释、追问及回答展开，并附相应证据。
~~~

## 在本案工作目录中制作

将初次页记录写到工作目录 draft.json，状态先留 partial。用下面的库接口处理标准版式；复杂版式可在工作区另写脚本。先读实际报告，再决定页面的 master、layout（均零基）、区域和图表。生产环境由你完成这些决策，不要求用户预填任何计划。导出后将真实文件、检查结果、证据缺口和实际状态更新至 result.json。

### 准备与依赖

Python 3.10+。五个子命令仅用标准库也能运行。可用 `--basic` 显式要求 template 或 deck 用标准库模式。不支持的依赖不要在受限环境在线安装。个人离线环境如有相应 wheel，可用 `python -m pip install --no-index --find-links 本地轮包目录 python-pptx Pillow pdfplumber pypdfium2`。参考测试组合为 python-pptx 1.0.2、Pillow 13、pdfplumber 0.11.9。原生制稿需 python-pptx 及其依赖 lxml 和 Pillow；单段替换只需 lxml。外部工具和包按各自许可独立安装，不随本包分发。选当前机器实际存在且有中文字形的字体。

在工作区创建本案脚本，使用命令行传入 S、I、W、O 四个绝对路径。把下段作为脚本起点，先按真实输入生成本案 draft.json。只有本案执行者写这个文件，用户只提供材料和需求。参考例中 T、D 由你解析实际清单后赋值，可不提供。不使用任何固定案例路径。

~~~python
from pathlib import Path
import sys, json
S,I,W,O = map(Path,sys.argv[1:5])
sys.path.insert(0,str(S))
from author import documents, paint, edit_text, render, reconcile, save
load = lambda p: json.loads(p.read_text(encoding='utf-8-sig'))
case = load(I/'case.json') if (I/'case.json').exists() else {}
data = load(W/'draft.json')
T = Path(sys.argv[5]) if len(sys.argv)>5 and sys.argv[5] else None
D = Path(sys.argv[6]) if len(sys.argv)>6 and sys.argv[6] else None
out = O/'deck.pptx'
preview = O/'deck.pdf'
# 每次使用空输出目录。编辑时从原件另存。合同另有名称时改相应路径。
assert not out.exists() and not preview.exists()
data.update(status='partial',status_reason='待完成制稿和终审')
data['result'].update(deck_file='',render_file='')
documents(data,O)
try:
    if D:
        edit_text(D,out,load(W/'permit.json'))
    else:
        paint(data,out,T)
    data['result']['deck_file']=out.name
    documents(data,O)
    info=render(out,W,preview)
    save(W/'preview.json',info)
    data['result']['render_file']=preview.name
    data['status_reason']='预览已生成，需逐页查看并终审'
    data['change_record'].append(dict(step='导出',reason=info['engine']+' 实际导出 '+str(info['pages'])+' 页'))
except Exception as exc:
    data['status_reason']='未完成文件制作或导出，核对原件、权限与依赖后重试。'+str(exc)
documents(data,O)
~~~

新建时用 `python "$W/make.py" "$S" "$I" "$W" "$O" "$T"`；有起始稿时在后面加 `"$D"`，没有模板的编辑模式传空字符串作为第五个参数。默认实现不处理含现有页模板的删页。先确认这些页是否要保留，必要时改走原稿工作副本进行定制。单对象编辑的 permit.json 必须从用户授权与实测生成，含 page、id、old、new、box（报告中精确的三位小数矩形）、source_sha256（原稿 SHA-256）。edit_text 要求单文字 run，拒绝多处匹配、不同旧值或输入覆盖。多段文字、图像或多对象任务在本案脚本上扩展：按页和 id 核对原属性，只写授权 run；图像只替换目标对象关系，不覆盖共用媒体；另存后解包逐一比对受保护对象、母版、备注、坐标、表值、主题与页序。变化超权从原件重做。

### 页记录中的制作参数

paint 使用当前页的 design 子对象。坐标均为左、上、宽、高四个英寸值，原点在左上。用 template 报告的 data.masters[m].layouts[l] 取实际名、idx 与 box。未解析的位置不能直接送入制稿。无模板时先用 Presentation().save 创建空白母版并测量它。需要配色时在顶层写 palette（主文字、强调、次文字、浅底四个六位十六进制色）与 font，先从主题或实测取值。页 design 的最小示意如下，几何值仅说明语法。

~~~json
{"master":0,"layout":1,"title_idx":0,"body_idx":1,"heading":[0.7,0.6,8.6,0.8],"body":[0.7,1.7,8.6,4.0],"source":"研究设计 · 原文第 2 页 [E003]","folio":false}
~~~

title_idx、body_idx 只写实际可用的编号，后者用于首条要点或副标题，其余要点在实测区内独立可编辑。无对应占位符时省略。封面必须给 subtitle。可选 lead、title_pt、lead_pt、body_pt、source_box。已有页码的模板关闭 folio。默认标题、正文分别 27、17 pt。正文区按点数平分，留足换行空间。表格或图片与正文的框由本案指定，不得重叠。缺少双栏时重测正文、图表及图注的上下面积。需要其他结构时使用原生对象自行定制。

- table 为对象，box 是表格矩形，rows 是含表头的二维行数组，emphasis 是应加粗数字的零基 [行,列] 列表。可加 pt、fractions（各列宽占比，和为 1）和 caption（另留约 0.6 英寸）。不要把合成数据带进实际案例。
- image 含本案工作区内实际图片 path、box 和可选 caption（另留 0.65 英寸）。在工作区保存裁切定位和像素，交付前清掉 design 中仅本机有效的绝对路径，另以原文页码和分面留定位；不要删除正式合同字段。若同页有图和表，分别定义矩形。
- render 优先选 LibreOffice，Windows 缺它时可用本机 PowerPoint 的只读打开和 PDF 另存，禁用宏。预览依次尝试 pypdfium2、PyMuPDF、pypdf 加 pdftoppm。没有对应工具可单独转换并核实，不能伪报。若预览存在先移至工作区旧版本目录。导出报告中 previews 相对于 W。核对时间、页数和两个哈希，逐张打开。图片生成成功不等于验收。

在三条基础检查后，在同一脚本上下文用 `issues = reconcile(data,out,O/'slides.md',case,load(W/'preview.json'),preview)` 做额外核查并将结果写到工作区；无有效预览时省略后两个参数，明确缺预览。此辅助函数针对本工具的 Markdown 与命名对象，可提示证据串页、表格截图、标题或备注不一致、主体字号过小、预览过期等，不能验证论文真伪。其他版式必须实测查对象与字号，不要凭名字推断职责。按 SKILL.md 第 8 步完成人工回读，更新状态、实际导出记录与变更原因，用 documents(data,O) 同步存盘并再次运行三项检查。不改变成稿的情况下纯状态更新无需重画；正文、备注或源稿有变化按第 7 步重做。
