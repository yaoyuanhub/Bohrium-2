# academic-paper-briefing

对宿主说「请按随附案例，用这篇论文和单位模板做组会汇报，交付可编辑稿、逐页讲稿、证据和实际预览」。有起始稿时写清允许改的页和对象。把本目录内容完整放入宿主的 Skill 目录，从 [入口](SKILL.md) 开始。正常读取案例和任务指令后，再按入口的八步工作。只在需要演示格式时查看[两个示范](guide/examples.md)。

## 本地复用

用 Python 3.9 以上版本。测量和结构核验可仅用标准库。离线环境在有相应轮包时可用 `python -m pip install --no-index --find-links ./wheels python-pptx Pillow pdfplumber pypdf`。可编辑制作需要 python-pptx 及其依赖，PDF 可用 PyMuPDF 或 pdfplumber，图像可用 Pillow。工具各按原许可独立取得，本包不分发第三方程序和字体。按实际情况使用 LibreOffice、pdftoppm、pdftotext。工作目录中临时制作的脚本由执行者按材料编写，保留以便在同软件、同字体下复跑。没有后台服务、固定制稿器或在线依赖。

以下从安装目录运行，路径为示例，实用时按案例替换。无模板跳过 layout，有原稿另测一次。先运行前两条，再按入口读材料、构思、制作与渲染，最后依次运行余下三条。无 case 去掉 --case 及参数。

```bash
python kit.py env --output /app/work/env_report.json
python kit.py layout /input/template.pptx -o /app/work/template_map.json
python kit.py result /app/output/result.json --case /input/case.json
python kit.py notes --notes /app/output/slides.md --result /app/output/result.json
python kit.py deck /app/output/deck.pptx --result /app/output/result.json --case /input/case.json
```

env 与 layout 不传 -o 时在标准输出打印 JSON。完整布局中索引从零开始，坐标为英寸，缺值为 null。无库时只用 XML 测已知属性，不能据此推断字号、布局绑定或放映次序。检查输出 errors、warnings 及计数，退出 0 仍需处理警告，1 代表内容或文件错误，2 代表调用、路径或 JSON 语法错误。检查器只按键查合同，非空章节可通过定位，推断只查直接依赖，Markdown 按全集和页序检查。请逐项确认实际合同类型、元数据、原文页码、证据归属与推导链、标题、字号和渲染。

按[数据合同](guide/data.md)写四部分讲稿和结构化结果，用[版式规范](guide/layout.md)处理对象。有受阻项先看[恢复说明](guide/recovery.md)。若实测可用且合同允许，也可用本机 PowerPoint 只读打开新保存的稿件并另导出 PDF，执行同样的新鲜度和逐页检查。没有可靠替代时诚实标缺。对照[终审清单](guide/review.md)检查实物。版本 1.0，更新工具时同步复测以上调用、无库模式与示例字段。
