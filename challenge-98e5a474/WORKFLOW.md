# 科研示意图执行手册

以下命令从 Skill 目录运行。Harbor 中可改用 /skills/weekly-skill 下的脚本路径。输入材料与输出目录以实际工单为准。

## 依赖和最小调用

使用 Python 3.10 或更新版本。绘图需要 Matplotlib 3.6 或更新版本，图像解码和文字宽度测量需要 Pillow。复杂 SVG 编辑和层级组装使用 lxml。PDF 关键词定位使用 PyMuPDF。PDF 来源引用优先使用 Poppler 的 pdftotext，命令不可用或执行失败时用 PyMuPDF 读取同一物理页。所有 SVG 校验导出使用 pdftoppm。单向 marker 检查需要 Playwright Python 和 Chromium。复杂 SVG 可由 Inkscape 或 Chromium 导出，普通 SVG 也可由 CairoSVG 或 PyMuPDF 导出。仅在处理 PPTX 对象或验证可编辑演示文稿时需要 python-pptx。将外部命令放入 PATH，并为选定语言准备实际字体。

在缺少 Python 依赖的环境中，可以用执行脚本的同一 Python 安装依赖。没有可用 Chrome 或 Chromium 时，再下载 Playwright 浏览器。

    python -m pip install "matplotlib>=3.6" Pillow lxml PyMuPDF playwright python-pptx
    python -m playwright install chromium

    python example.py

示例会临时生成一张分支汇合图和一张带坐标变换的 SVG，分别检查正常反馈、遗漏反馈声明、正确的箭头端口和方向反转。示例数据和输出仅用于复核调用。

## 1. 输入、工作目录和规格

    python case_brief.py INPUT WORK/brief.json --find "Fig. 2" --find "control"

结果保留案例 ID 与原合同，列相对文件名、大小和 workorder JSON 的字段定位。PDF 匹配词要根据实际工单选择。报告给物理页号和旋转后的词框，缺少文字层的页应渲染或 OCR 后人工回查。读取 task.md、case.json、实际附件和初始源图，记录目标格式、尺寸、保护范围和异常条件。

## 2. 新建关系示意图和图表

    python figure.py diagram.json OUT
    python layers.py graph.json OUT

规格中的 nodes 数组每项需要 id、label、source。直接绘图还需要 xy，坐标在 0 到 1 之间，wh 可选择指定框宽高。edges 数组每项需要 id、from、to、type、source，type 可取 flow、activation、inhibition、association、transport。可用 bend 调弯曲、uncertain 标虚线、label 和 label_xy 放条件或关系说明。title、legend、size、font、dpi 为可选的绘图属性。示例输入如下。

    {
      "nodes": [
        {"id":"collector","label":"Collect","xy":[0.25,0.55],"source":"示例工单第 1 步"},
        {"id":"check","label":"Check","xy":[0.75,0.55],"source":"示例工单第 2 步"}
      ],
      "edges": [
        {"id":"handoff","from":"collector","to":"check","type":"flow","source":"示例工单步骤顺序"}
      ]
    }

figure.py 输出 figure.svg、figure.pdf、figure.png 和 evidence.json。SVG 标签保持可编辑，evidence.json 把实际图元 ID 对应到输入里的来源。无坐标的流程可把同类规格交给 layers.py，由拓扑顺序和最长前驱链确定列，同列按关联前驱位置排序。只有原文确证的回路才标 feedback，脚本将其送到上方独立回路线，并输出 placed.json。长跨层边的竖段与多行标签要检查实际渲染。

表格绘图可用 series 代替 nodes 和 edges。每个系列给 id、csv、x、y、label、source。csv 相对于规格所在目录，kind 可选 scatter 或 line，error 指向非负纵向误差列。规格还应给 xlabel 和 ylabel。程序直接读取给定列，分组或统计计算须有案例自己的证据。

## 3. 新建层级图

    python hierarchy.py structure.json OUT

输入 root 是一棵树，节点字段为 id、label、source。子节点放在 members，非根节点额外要求 membership_source。只有材料支持包含关系时才使用嵌套框，可用 columns 调节子节点分栏。标题支持显式换行，文字宽度按本机实际字体测量。hierarchy-map.json 用根视图坐标记录边框和父对象，hierarchy.svg 保留套组、框和文字，并从该 SVG 导出匹配的 PDF 与 PNG。几何距离和面积无物理含义时在图注说明。

## 4. 返修已有 SVG

    python svg_edit.py original.svg simple-edits.json revised.svg
    python source_edit.py original.svg evidence-edits.json revised.svg

简单编辑计划是操作数组，每项用 id、field、old、new 绑定原对象，文字应定位到实际 text 或 tspan 叶节点。带审计的计划是含 protected 和 edits 的对象。protected 是待检查的原对象或原组 ID。每项再加 source 和 reason，可替换 marker-start、marker-end、路径、颜色和几何属性。marker 的引用必须指向图内有效定义。若改线性纵轴的矩形柱，可用 bar 对象给 ticks 两个值与本地 y 坐标、value 和 baseline，同时提供 old.y 与 old.height。柱的 y 和 height 由拟合后的像素坐标计算。对数、堆叠或转换轴需另按真实映射处理。source_edit.py 生成 revised.edit-log.json，可回查原件哈希和保护对象。

下面是合成编辑计划的两种操作。示例中的两个对象 ID、marker 定义和保护组都必须在实际原图里存在。

    {
      "protected": ["context-panel"],
      "edits": [
        {"id":"connector","field":"marker-end","old":"url(#generic)","new":"url(#flow-tip)",
         "source":"示例工单第 2 项","reason":"采用已定义的流向标记"},
        {"id":"trial-bar","old":{"y":"40","height":"40"},
         "bar":{"ticks":[[0,80],[10,30]],"value":6,"baseline":0},
         "source":"示例源表第 2 条记录","reason":"按线性纵轴重算矩形高度"}
      ]
    }

## 5. 回读对象、方向及数值

    python relations.py revised.svg topology.json topology-check.json
    python ports_audit.py revised.svg ports.json ports-check.json
    python evidence.py INPUT claims.json revised.svg evidence-check.json

topology 给 objects 和 edges。对象条目有 id、label、source，可选 label_id 绑定实际文字。边条目写 id、from、to、type、source。关系检查会发现不存在的 ID、标签不符和无来源对象，图中位置仍需结合几何或预览。

ports 是边数组，条目包含 id、from、to、marker、tolerance、source。from 和 to 各含 id 和 anchor，anchor 的两个数是本地包围框的比例。以实际框或形状作为端口基准。审核器将端点和预期端口投影到根画布，读取浏览器计算的单向 marker。容差使用根 viewBox 单位。直接画出的箭头轮廓或外部样式需要从原图或实际预览核验。

    [{"id":"connector","from":{"id":"inlet","anchor":[1,0.5]},
      "to":{"id":"detector","anchor":[0,0.5]},"marker":"flow-tip",
      "tolerance":1.5,"source":"示例工单第 2 项，入口指向检测器"}]

端口报告核验 marker 的引用和它位于路径哪一端，不能判断 marker 图形自身的尖端方向。原图遇到固定 orient 或方向不明确的 marker 时，打开 PDF 或 PNG 核对图例和真正看到的箭头尖端。

claims 是主张数组，条目给 id、source、target。source.file 写材料目录内的文件，source.quote 写要核对的片段。用 pointer 指 JSON，record 与 column 指 CSV 数据行和列，record 从表头之后的第一条记录计为 1。page 是 PDF 物理页。SVG 的 target.id 是实际对象，PPTX 用 target.page 与可选 shape_id。target.text 可指定应当读到的字样。写关键面板、关系和图例的来源，不要只留整份文档级引用。

对于比较值，可在 claim 内增加 calculation。给 operation、value、reference、places 和 label_template。操作数各自带材料定位与 unit，可用 CSV 的 where、unit_column 或 JSON 的 unit_pointer 增加条件与单位核对。operation 支持 difference、ratio、relative_percent、relative_decrease_percent 和 percentage_points。相对增减以 reference 为分母，两个百分数的直接差用百分点表达。label_template 包含一个 {value} 槽和单位或主张文本。审计结果里有 review_ids，保留证据、显示值不符、真实材料缺项等具体问题。

    [{"id":"displayed-rate","source":{"file":"data.csv","record":2,"column":"rate","quote":"6"},
      "target":{"id":"rate-label","text":"Rate gain 20.0%"},
      "calculation":{"operation":"relative_percent","places":1,"label_template":"Rate gain {value}%",
         "value":{"file":"data.csv","record":2,"column":"rate","unit":"mL/min","unit_column":"units"},
         "reference":{"file":"data.csv","record":1,"column":"rate","unit":"mL/min","unit_column":"units"}}}]

## 6. 真实导出和交付验证

    python svg_proof.py revised.svg OUT --dpi 300 --before original.svg --protect original-panel
    python verify.py INPUT/case.json OUT --draft WORK/result-draft.json

优先检查文件能打开、图元仍可编辑、文字字形完整，以及实际尺寸、箭头、标注、重叠和图例。svg_proof.py 记录渲染器、实际像素、可编辑 ID 和成品哈希。提供原件时，还会输出修改 ID、保护检查以及同尺寸渲染的像素差分。用目标规范核对真实预览，尤其是外部字体、印刷色彩和精确像素要求。

首版主稿通过基本检查后，可用同一个 verify.py --draft 保存 partial。仅填写真实产物路径，预览及其他未完成项写入合同对应字段。返修与重导先在 /app/work 进行。工单要求 PDF 时，优先查看 svg_proof.py 从该 PDF 生成的 PNG；若最终 PDF 来自另一个导出器，用 pdftoppm 从那份最终 PDF 转出预览。确认新版主稿、目标导出和必要报告均可打开后，一起更新 /app/output，再用最终草稿运行 verify.py --draft，核对 result.json 引用的文件版本。失败时保留已有可用成果和如实说明。

受保护 ID 的检查基于该对象自身的规范化 XML。若外层变换、共享样式或 marker 定义也必须保持，应保护相应的祖先或定义，并核验像素差分。单独保护子组只能覆盖该子组的内容变化。

验证器接受列表或字典形式的原合同，检查 case_id、必填字段、声明的顶层类型和引用的实际文件。它从 editable_source、export_artifact 自动发现主产物。对 content_map 和 compliance_checks 里引用的审计副产物，可将文件路径作为额外位置参数传给 verify.py。用 --draft 时，通过后再原子写入 result.json。保留实际失败原因和未核验项，图面科学判断与期刊格式合规结果由执行者记录。

下面是与示例编辑和导出相配的草稿形状。实际合同若使用其他字段或类型，保持其原样。

    {
      "case_id":"synthetic-revision",
      "status":"complete",
      "editable_source":{"svg":"revised.svg"},
      "export_artifact":["revised.pdf","revised.png"],
      "content_map":[{"id":"trial-bar","source":"data.csv record 2","review":"evidence-check.json"}],
      "compliance_checks":[{"file":"export-check.json","observed":"已核对实际尺寸和受保护对象"}],
      "exceptions":[]
    }

    python verify.py INPUT/case.json OUT evidence-check.json export-check.json --draft WORK/result-draft.json

## 7. 按 CSV 同步已有图的配色、标签和图例

适用于工单给定数值分段、单位及源表条件，同时要求修改多个已命名图元和图例计数的任务。第一条命令把原生编辑计划写到标准输出。第二条及后续核验沿用原有返修流程。

    python table_sync_plan.py original.svg INPUT/rates.csv WORK/mapping.json > WORK/edits.json
    python source_edit.py original.svg WORK/edits.json WORK/revised.svg
    python evidence.py INPUT WORK/claims.json WORK/revised.svg WORK/evidence-check.json
    python svg_proof.py WORK/revised.svg WORK --before original.svg --protect keep

映射需要显式声明键、数值及单位列，给出阈值与图例含义的出处。targets 按所选行键指定各个图形与叶子文字的 ID。一个键可以绑定多组图元；图例计实体数，每个 CSV 行键只计一次。where 可省略。protected 沿用原编辑器的 ID。数值区间含下界、排除上界，最后一段开放。缺失数值、重复键、单位不符、目标重用、选中数据缺少对应目标或目标属于保护组时，计划生成失败，可据报错核查材料。外部样式、特殊颜色或任意文字排版按实际导出复核。

    {
      "columns": ["pump", "flow", "unit"],
      "where": {"condition": "trial"},
      "unit": "mL/min",
      "basis": "合成工单第 2 项，分界为 10 mL/min",
      "targets": {"A": [["a-fill", "a-label"]], "B": [["b-fill", "b-label"]]},
      "bands": [
        {"below": 10, "code": "LOW", "color": "#9ecae1", "legend": ["low-fill", "low-label"]},
        {"code": "HIGH", "color": "#fdbb84", "legend": ["high-fill", "high-label"]}
      ],
      "protected": ["keep"]
    }

计划另保留原图和表的 SHA-256、CSV 记录号、实际分组、各组计数及图元 ID。用现有证据工具回读关键值，打开最终 PDF 的 PNG 核对有效色标、文本、计数和保护区，再按第 6 节交付。

    python table_sync_example.py

离线合成示例使泵 A 从 6 变为 11 mL/min，同时更新图元配色、数值标签和两组图例计数。示例生成并实际检查两套 SVG/PDF/PNG，保留泵 B 和指示线的内容。示例运行在临时目录。
