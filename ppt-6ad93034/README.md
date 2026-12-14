# 使用材料、模板和原稿交付可编辑学术演示

由案例提供论文或研究材料、目标 PPTX 模板、任务说明，以及编辑任务的原稿。可调用 `python <脚本> --help` 查看支持的参数。默认复用已安装的 Python 3.10+、python-pptx 1.x、lxml、Pillow、PyMuPDF；python-pptx 原生图表需要 XlsxWriter。LibreOffice 或 Windows PowerPoint 用于真实 Office 渲染。若安装了 jsonschema 可完整校验标准 JSON Schema；缺少相应能力时按实记录限制。软件准备可用 `python -m pip install "python-pptx>=1,<2" lxml Pillow PyMuPDF XlsxWriter jsonschema`，比赛案例中使用预装工具。

## 最小可运行示例

在本目录执行以下命令，将 `TEMPLATE.pptx` 换成有权使用的真实模板。配套的 `example-paper.txt` 和 `example.json` 是同一组合成材料，仅演示接口。计划将两组数值与原文行绑定，结果页含可编辑柱图，最后一页写出单次观察的限制。

```sh
python evidence.py index work/index.json example-paper.txt
python slides.py inspect TEMPLATE.pptx work/template.json
python slides.py build example.json out/demo.pptx --template TEMPLATE.pptx
python evidence.py check work/index.json example.json out/demo.pptx out/page-evidence.json
python deckcheck.py out/demo.pptx out
python slides.py render out/demo.pptx out/previews
```

示意结果为三页 PPTX、构建报告、页级证据和结构报告，以及渲染器可用时的 PDF 与三幅 PNG。图中读数为 12、18 mg，原生图和嵌入工作簿均可编辑。查看每次调用的真实状态。正式案例先用 `workflow.py begin` 留存带 case_id 的初始结果，再用 `workflow.py check` 按当次合同联合核验；完整命令在 [SKILL.md](SKILL.md)。

## 生成或迁移到目标模板

- `slides.py inspect TEMPLATE REPORT.json` 横跨全部母版编号布局，列出占位符几何、字体、主题配色、部件摘要和样页局部图案。无法解析的占位符范围在清单中标为 null。根据模板真页核实样式、页眉页脚、页码及局部装饰。
- `slides.py extract START.pptx PLAN.json` 获取逐页文字、备注、图像资源、原生表格、受支持的柱图和折线图。原稿相对路径、摘要和来源页一起保留。审查分组、方程、连接线、动画、任意裁图、误差线及其他不支持的对象，必要时使用原生编辑器完成迁移。
- `slides.py build PLAN.json OUT.pptx --template TEMPLATE.pptx` 使用真实模板及其可用占位符、继承文字样式与版心。图片等比放入容器。字号有限缩小，内容过密时检查告警并调整布局或内容。生成的报告记录模板、原稿、计划及输出摘要、每页主张、版式/母版、证据与警告。保存原始计划以便复现。模板样页局部图案需单独检查。
- `slides.py render OUT.pptx PREVIEW_DIR [--timeout SECONDS]` 调用真实 Office 导出，核对 PDF 页数、逐页生成 PNG 并记录文件摘要。Office 导出最多 120 秒。缺依赖或导出失败时保留 PPTX 和可复核的失败记录。

计划顶层为 `slides`、`required_slides`，可附 `audience`、`duration_seconds`。每页填写 `title`、`role`、`body`、`notes`、`seconds`、`evidence`、`citations`；按需附 `footer`、`transition`、`source_page`、`layout_index` 和 `bindings`。布局索引从 0 开始。支持 `visuals` 数组以及单个 `visual`。图片用 `type:image` 和相对计划的路径；表格用 `type:table` 和矩形 `rows`；柱/折线图用 `type:bar/line`、`categories` 和带 `name,values` 的 `series`。图形可附 `caption` 或以英寸指定 `box`（左、上、宽、高）。

## 原稿局部编辑和最终检查

只需改讲稿、某个标题、表格单元格或页序时，按原稿对象 ID 定点修改，保留复杂图、母版及其余包部件，输出独立版本和差异记录。按 [局部编辑接口](native-edit.md) 操作。

核对论文页/行/数据行、原生图表缓存与嵌入数据的要求见 [证据接口](evidence-format.md)。组织方决定正式案例的输出字段。草稿、每页实际目检记录和完成状态的规则见 [交付接口](delivery-format.md)。保留当前编辑稿、证据表、导出件、局部改稿 diff 或构建版本记录、检查结果和未解决问题。不得将合成示例用作正式案例答案。
