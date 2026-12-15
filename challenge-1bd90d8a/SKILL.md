---
name: traceable-science-charts
description: >-
  从真实数据表制作或修订有来源定位的科研数值图表。适用于 source_value_chart、柱图、时间曲线、散点、热图、数据刷新、样式调整与保留原稿的编辑。交付按单元格可查的图元、可编辑 SVG、可重画脚本和实际要求的 PNG/PDF。排除统计方法选型、重新分析、猜显著性、实验设计、非数据机制或装置图、图形摘要、无数据图的幻灯或海报及纯装饰。
---

# 制作与修订可核查的科研数据图表

你是实际执行者。根据这次拿到的任务和原件制作。合成教学例只说明接口，不能给本次图表提供事实。各步都保留可观察的操作、证据和实际输出，无需给出私有思维过程。

### 先保护输入和合同

按当前工作单判断是否适用。混合任务只承担其中的数据图表。创建工作区与输出区。先读 `/input/task.md` 和 `/input/case.json`，列出整个 `/input` 树，实读每个相关表、文本、数据、PDF、图像、可编辑稿和脚本，记录不能读取的对象。PDF 查看相关页面的表、图、图注、脚注，图像看坐标、刻度、图例和标签，不能仅由文件名猜内容。核查 `/app/environment/resources.yaml` 或运行环境说明指定的 `environment/resources.yaml`，只用许可且实际可用的工具。任何抽数、作图或页面渲染之前读本包 `references/data.md`，并先按下述命令建立结果。需要渲染才能读的内容在初始化后立即补看，完成盘点再冻结。

以下为 Bash 调用。按真实合同替换文件名和实际参数。非平台本地运行时把 K、W、O 以及 /input 和资源路径映射到本次实际隔离目录。变量在同一 shell 生效，换会话需重设。执行每条后看退出码、日志与实际文件，不能无条件串行跑到最后。

```bash
K=/skills/weekly-skill
W=/app/work
O=/app/output
C="$K/scripts/chart_tool.py"
M="$K/scripts/validate_mapping.py"
A="$K/scripts/validate_artifacts.py"
mkdir -p "$W" "$O"
python "$C" init-result --case /input/case.json --contract-snapshot "$W/output_contract.snapshot.json" --output "$O/result.json"
D="$O/chart_data.json"
J="$O/mapping.json"
S="$O/style.json"
N=figure
V="$O/$N.svg"
```

逐项比对 `case.json` 的 case_id 和完整 output_contract。保留原值、类型、嵌套和陌生字段，不另套壳。快照须保留整个合同。初始结果为 partial 或合同等价状态，写已有路径和未决项。工具占位若覆盖保留字段、类型不符或非标准合同不支持，依据合同修复能确定的部分，无法满足则记明冲突，禁止改 case_id 迎合检查。每次新增成果、结果、失败或不确定性就用同目录临时文件原子替换 result.json。命令不会替你维护最终结果。

盘点阶段可用目录清单和文本查看工具。程序不会自动读资源许可、抽取 PDF、选表、选图、编写图注或代签终审。工作区留原件副本、提取和页图、草稿、前后版本、日志、对照。输出区放有效版本和可交付的证据。900 秒及 64 次模型调用为上限，单次回复含推理不超过 16384 tokens。争取 120 秒或第 8 次调用附近已有清单和初步冻结表，600 秒或第 44 次附近已有已核 SVG 和能生成的真实预览。这两个进度点用于调整节奏。接近预算先保住合同、已有正确成果与审计，停止无依据的补全。

### 决定本次画什么、保留什么

先判新建、改数据、改样式或局部编辑。涉及数据就走数据路径，即使同时改样式。编辑一开始复制原件和可用的旧数据、映射、样式与哈希到工作区，不写 `/input`。逐条摘出所需图、面板、尺寸与单位、像素、DPI、颜色、字形、输出名、改动授权和不能动的对象。给真实文件稳定 ID 和字节 SHA-256。建立 source_map.json，指向表名/工作表/行/列、PDF 页与表图注、文本行或图像区域，记录主体、字段、条件、原字面、类型值、量纲、倍率、样本量、误差含义、顺序与脚注。区分有据采用、尚待确认、明确不适用并给出理由。可用本地临时程序整理来源和编制 JSON，不能代替下述固定绘制与审计，不能把提取任务交回用户。

优先使用真实表格。正文、提取文本与页面冲突时同时保留观察并标未决，不自动平均或选一个。只有明确要求且不得不从图读值时才可数字化，标估计、方法与不确定性，和精确单元格分开。保留缺测行，空白、NaN、无穷和溢出都不画，不写成零。缺列或材料时说明缺的是哪一列或哪份材料，受影响处留空并维持部分完成。来源单位、倍率或尺度不一致时停止相应编码，明确要求换算才保留原值及可审阅推导。不得替换统计方法、推导未给的统计量或编造星号。

如需批量处理已选定的规则 CSV/XLSX，可在冻结前读 `references/author.md`，用 `scripts/author.py freeze` 代替手写各格。两个阶段只展开你的决定，不要额外启动模型或添加固定循环。由你冻结源表，随后在定图形和拼面板前读 `references/choice.md`。按任务表达目的和数据结构判断。类别与单指标用竖柱或横柱（内置 bar 直接绘竖柱），不要用多扇区饼图挤压类别。时间或有顺序的过程用线或点线，避免将连续过程暗示为相互独立的类别，两连续量无顺序用散点，双类别矩阵用有单位和范围的连续有序色条热图。分布仅在已有定义充分的摘要时考虑箱形或小提琴，组成必须有真实总体才考虑堆叠或百分比图。不得将顺序无关的数据随意相连、用三维扭曲或用不完备组成画饼。要求与工具能力不合时保存可证实部分并说明。默认一条数值轴，只有来源规定才考虑双轴。单次构建只用一组 x/y，必要时明确分面并分别构建，不能伪造已合成的版面。同指标直接对比的面板共用尺度、类别顺序，每行或列标单位。插图要有边界和自身尺度，不能遮掉主图问题。

柱默认从零开始，只有明确要求才截轴并披露。把主体、类别、系列、颜色、符号、线型、纹理与图例一起规划，保留来源指定的次序和原标签，按明确的任务要求调整才变更。若文件行序与要求的连续时间顺序不一致，保存原行标识并按真实时间值安排点位和连线。颜色编码类别必须可对照图例。轴上有确切单位及倍率。误差仅按给定定义、方向、端帽、样本量使用，证据不全或冲突就省略相关误差并说明，绝不把未知改称 SD、SEM 或 CI。显著性需给定检验和水平。只有要求或精读必要时才加数值标签。安排标题或图注、绘图区、轴、图例和来源说明，过程定位放记录。理解图所必需的限定不能只藏在 JSON。用户指定的语言和版式优先，其他措辞与空间分配自行据证决定。拥挤时先处理非必需标签与布局，不能因此删系列、改单位或压掉异常数据。可查 `references/appearance.json` 选起点，核对可用字体和物理尺度，不能默认声称期刊合规。

### 冻结、更新与制图

按 `references/data.md` 填 D、J、S。重复系列可按 `references/author.md` 用 `author.py bind` 展开已选字段、图元、图例和索引。对有序线或面积图，实际存在缺测格或独立采样表时，在决定连接关系前读该页 sampling 规则，按系列核计划、单位、顺序和未画位置。无依据不按间隔推断缺测。D 只放本轮的 case_id、sources、tables。J 带相同冻结内容和完整编码。为每一个 x、y、颜色、误差通道绑定原格和尺度，计算预期位置或长度，从映射重新生成两个方向的索引。以系列 row_ids 明示顺序，核对跳过缺值是否会把两段错误连起来。记录未画和未覆盖的格。不可把颜色轴题、误差解释或未实现的渲染能力藏在元数据里冒充可见内容。S 写全实际解析后的视觉参数。不要将另一套值写进脚本。

已有映射的数据更新先回到实际新源。逐个已映射且新值有效的格执行以下分支。以当前已核 D、J 为起点，先设 T、R、F、RAW、JSON_VALUE、UNIT、SRC，含义依次是表 ID、行 ID、字段、逐字原文、带 JSON 类型的值、列单位、实读新文件路径。字符串的 JSON_VALUE 自带双引号。对多次更新使用不同的记录名和候选文件名并串接上次候选，全部改完再核新版全表。

```bash
H=$(python -c 'from pathlib import Path;import hashlib,sys;print(hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest())' "$SRC")
python "$C" update-cell --data "$D" --mapping "$J" --table "$T" --row "$R" --field "$F" --raw "$RAW" --value "$JSON_VALUE" --unit "$UNIT" --source "$SRC" --source-sha256 "$H" --out-data "$W/chart_data.next.json" --out-mapping "$W/mapping.next.json" --record "$O/update_record.json"
```

查定位、原始字面、受影响映射和几何，对候选使用下列校验，合格才成对替换并保留回退点。删值、换单位、改列或新增行超出单格命令时，从实据重新冻结受影响的表和映射，更新两份来源哈希、缺失状态、尺度、几何和两个索引。不能只修 SVG。样式调整涉及脚本图时优先保留映射和 ID，更新样式及必要的系列和图例，重新生成。

```bash
python "$M" "$J" --strict --verify-source-hashes
python "$C" audit-source --mapping "$J" --output "$O/source_audit.json"
```

新版候选阶段把 J 换成候选路径，替换后只使用已核版本。逐格回读对 CSV/XLSX 必做，复查列字母、行基准、工作表、标题、脚注、零、缺失和类型。非表证据按页、区域和文本实查，记录无法机械验证的范围。不能用合成源、错误格式或放宽检查冒充回源。必需步骤非零就停止该路径的最终放行，按证据修复后再进。没有依据则保留部分状态。

为新图和带绘图输入的改图实际运行包内构建器。以下为要求双格式、资源允许自动发现、单位缩放为 1 的常规调用。按实际要求缩减格式或改名。若无实际导出，省略 --export。只有状态表明本轮导出成功的报告才和实际预览一起交给文件校验器。新图反查前给 T、R 赋实际表 ID 和已画行 ID。先设 Q 为实际显示比例，当坐标单位为点时取目标成图宽度 pt 除以 S.width，否则记录单位换算。只在请求且可用时传导出参数。若仅部分后端获准，显式选获准者。

```bash
Q=1
I=(--data "$D" --mapping "$J" --style "$S")
B=(--final-scale "$Q" --min-font-size 7 --min-stroke 0.5 --strict)
python "$C" build "${I[@]}" --out-dir "$O" --stem "$N" --export png,pdf --renderer auto "${B[@]}"
python "$O/plot_chart.py" "${I[@]}" --output "$W/check.svg"
python "$C" verify-rerender "${I[@]}" --svg "$V" --output "$O/rerender_check.json"
python "$C" recover-marks "${I[@]}" --svg "$V" --output "$O/mark_recovery.json"
python "$C" reverse-lookup --mapping "$J" --row "$T|$R" --output "$O/reverse_lookup.json"
```

将 Q 的示例值换成实值再展开 B。路径或文件名有变时重新绑定 V 与 I。可用 --mark 或 --cell 替代 --row 查具体对象。比对独立运行的 check.svg 与 V 的实际 SHA-256（例如运行 sha256sum "$W/check.svg" "$V"，缺该工具用 Python hashlib），再检查程序重画、反读报告的 status、问题和计数。必须核对真实图元几何，不能只信 data 属性。构建失败先盘点落盘文件、恢复版本及本次日志，首次构建失败可能没有 SVG。若仅导出不可用且图本身可验证，可另在干净目录省略导出保存已核 SVG 和脚本，披露失败并保持请求未满足的状态。旧预览和失败报告中的路径不可当成本轮输出。

### 原稿编辑分支

对原生可编辑图只改工作副本中获准、有依据的对象。保留原 ID、组、可编辑字、样式、画布、viewBox、元数据、内嵌资产和无关几何。现成脚本图按上述路径更新。任意原稿没有足够映射和脚本时不伪造输入，不以整图重画冒充局部修改。记录能做的实际编辑、无法运行的检查及交付限制。只有 PDF 或位图时仅作有根据的增补或可说明的重建，原件留证，不能声称找回原始图层。用已有的最终 SVG 独立导出时调用如下，两种格式按需调整。

```bash
python "$C" export --svg "$V" --formats png,pdf --out-dir "$O" --renderer auto --audit "$O/export_checks.json"
```

有前后映射和图时做修订比对。将旧稿、旧映射分别保存在下列原件路径。每个获准数据格重复一个 --allow-cell，仅对获准非数据元素及其确有必要的容器列明 --allow-element，不使用无条件整层白名单。纯数据修改且能用原样式重画旧稿时先读 `references/author.md` 末节，在下列命令同时加 `--data-style "$S" --edit-log "$O/change_log.json"`，核上一段端点及所有未授权对象，再按该页给文件验证器补齐回放参数。以下为通用单格更新示意。

```bash
python "$C" check-revision --before-mapping "$W/mapping.before.json" --after-mapping "$J" --before-svg "$W/original.svg" --after-svg "$V" --allow-cell "$T|$R|$F" --output "$O/revision_check.json"
```

逐个记录有 ID 的变化，包含变动子图元和祖先层，另查无 ID 的根、元数据和画布。区分数据变化、依赖几何与用户未授权的变化。若相邻线段等导致保护检查未过，报告具体冲突，不虚增单元格授权，不通过修改报告放行。

### 成品终审和停止

对再生成图运行严格设计审计。按真实交付组合调用文件验证。下面的 EX 示范双格式，未请求或未产生的文件不传，明确记录缺项。有输出报告的已渲染项目必须全部带齐。脚本、映射不能伪造。仅在对应条件成立时加入契约尺寸、像素、DPI、原件和修改记录。没有图可重建的纯原稿编辑不调用依赖冻结数据的构建与设计命令。文件校验的前置映射缺失时，按实检查原件、修改与导出，记录 A 未执行及其原因。

```bash
python "$C" audit-design "${I[@]}" --svg "$V" "${B[@]}" --output "$O/design_audit.json"
EX=(--png "$O/$N.png" --pdf "$O/$N.pdf" --export-checks "$O/export_checks.json")
python "$A" "$V" --mapping "$J" --plot-script "$O/plot_chart.py" "${EX[@]}"
```

执行最后一条命令前按要求向 EX 追加 `--expect-width`、`--expect-height` 的原样字符串，`--png-size` 的宽x高和 `--expect-dpi` 的数值。编辑追加 `--original-svg "$W/original.svg" --change-log "$O/change_log.json"`，只有披露并保留原件中的证据图像才可补 `--allow-images`。缺运行前提的检查记未验证，不得宣称通过。

打开终稿 SVG 和最终大小 PNG，把 PDF 真正逐页渲染再看。沿原始表头和注脚逐系列、逐数据点比对主体、条件、坐标、单位倍率、类别顺序、误差定义和方向、样本量、图例样式与源对象。逐页查字号、线宽、遮挡、裁切、错位、字体替代、缺字、无色区分和编辑范围。文件结构通过、计数齐全、重画相同都不能替代这一步。看不到页面或不具备字体证据就明确写未确认。出现不一致先回到最早出错的原件判断、数据、映射、样式或局部编辑，修复后重跑受影响的全部审计、重画、导出及目检。未变的已核原件可复用。无依据、无资源或预算不足时保留已有正确产物、失败日志和未决项，禁止占位预览、虚报检查、代签确认。

最后再读 task.md 与合同快照，一项项落实到真实存在且属于当前版本的文件。按适用性整理 figure.svg、figure.png、figure.pdf、chart_data.json、mapping.json、style.json、plot_chart.py、source_map.json、versions.json、change_log.json、export_checks.json、构建与各项核查记录和 result.json。写明源、父版、各输入和输出的实际哈希，重画命令、工具和版本、退出状态、实测尺寸、DPI、字体与替代、颜色、问题及待确认对象。只有实际要求且运行过对比才填写同输入设置下耗时、人工改动、重画次数与哈希。检查任务对象、适用的空间关系、编码、标签与图例、可编辑性和导出。必需工作、回源、审计或最终成品检查仍缺失就保持部分完成。全部适用条件满足才原子更新为合同允许的完成状态。返回有效路径、重画和编辑办法、未决限制。

### 仅在演示或自测时

examples 下的 demo-data.json、demo-map.json、demo-style.json 为教学用合成输入。创建空的演示目录，设 K 为实际安装根目录，设置 DEMO 为该空目录。仅在演示中用以下调用，一般工作单不运行。合成 URI 不作为真实证据。

```bash
python "$K/scripts/validate_mapping.py" "$K/examples/demo-map.json" --strict
python "$K/scripts/chart_tool.py" build --data "$K/examples/demo-data.json" --mapping "$K/examples/demo-map.json" --style "$K/examples/demo-style.json" --out-dir "$DEMO" --strict
python "$K/scripts/validate_artifacts.py" "$DEMO/figure.svg" --mapping "$K/examples/demo-map.json" --plot-script "$DEMO/plot_chart.py"
python -m unittest discover -s "$K/tests" -v
```

预期在演示目录得到编辑层齐全的两类单系列柱图、可重画脚本和本次检查记录。演示不主张已有真实导出和目检。

