---
name: academic-slide-template-adapter
description: 将科研材料装配进可编辑的 PowerPoint 模板。用于学术汇报、起始稿版式适配、逐页证据定位、渲染和模板合规核验。
version: 2.0.0
---

# 学术汇报模板适配

在 Skill 所在目录运行入口。它读入案例和材料，按工单规划整册，保存 PPTX、渲染件及核对记录。将模板作为格式来源，将研究材料作为科学主张和数值的来源。入口在解析参数前会初始化日志。本地环境若无法写入默认的 `/app/output`，先将 `OUTPUT_DIR` 设为可写目录。PowerShell 中可用 `$env:OUTPUT_DIR = "$PWD/demo-output"`。

```bash
python3 -B scripts/main.py --input /input --output /app/output
```

## 输入与调用

| 参数 | 用法 |
|---|---|
| `--input`、`--output` | 默认读取 `INPUT_DIR`、`OUTPUT_DIR`，缺省分别为 `/input`、`/app/output`。使用独立输出目录。 |
| `--template` | 指定 PPTX 或 POTX。自动发现优先名称含 template、master、layout、theme、brand、style 的包，再取顺序最前的候选。 |
| `--deck` | 指定起始稿，否则按 start、deck、draft、current、original、source 查找，再回退到模板。可读起始稿优先作为装配底包。 |
| `--slides` | 覆盖工单页数。工单也可指定模式、源材料保留要求、页脚、是否编号、字号下限和听众。 |
| `--no-pdf` | 跳过 PDF 导出，保留 PPTX 以及可执行的检查。 |

加载 `case.json`，递归发现工单和素材。材料类型按 Markdown、纯文本、DOCX、PDF、TeX 排序，同类型优先较大文件。提取时保留已读候选中最长的文本，达到 1500 个字符即可提前结束。PDF 调用 `pdftotext -layout`。输入中的 task.md 也可能成为候选，应结合 `sources` 和逐页引句核对实际来源。发现 PNG、JPEG、BMP、GIF 时排除文件名中含 logo 的素材。

## 从材料到演示文件

1. 启动时先写部分结果。读取案例标识、工单和原始 `output_contract`。保留合同键名。字典合同中的未知字段保留其声明值，字段名列表中的未知项填 null。
2. 打开底包，读取页面尺寸、母版、版式、主题和占位符。先输出模板规格，再补每页使用的版式。选定的底包损坏、缺少主文档或没有可读底包时，直接生成宽屏骨架并标为 `synthetic`。这一规则也适用于选定起始稿损坏、同时另有模板的情况。
3. 从标题、章节、段落和原句形成封面、提纲、正文、可用的图页和收尾。显式页数控制分页；正文按可用章节和证据分配。摘句时保留数值的小数点，优先结果数字、统计或图表提示；收尾优先补充尚未使用的证据。逐页记录主张、原句、章节或页码定位和讲解文字。
4. 用底包已有版式生成新的页对象。把标题、正文、页脚与页码写入相应的模板占位符，保留版式关系和主题字形。起始稿提供装配结构，原页会替换为根据材料规划的新页。模板缺正文位时记录偏差；页脚、页码需要时可用自由文本回退。
5. 依正文框宽高和字符类型估算文字高度，按字号阶梯尝试排版；达到工单字号下限后，必要时截短并记录。图片按长宽比装入可用区域。源材料缺图注时保留不确定性。页级讲稿位于 `result.json → content_map.slides[].notes`。
6. 打包后按 SHA-256 比对底包的母版、版式和主题。若发现漂移，从原件恢复对应部件再打包。版面改动可以用相同输入重跑。
7. 用 LibreOffice 导出 PDF，再用 `pdftoppm` 生成最多前三页预览。复核整份 PDF 的页数、尺寸、字体及文字位置。保存逐页差异和归档信息，完成合同回填。

## 读取交付物

| 文件 | 核查内容 |
|---|---|
| `presentation.pptx`、`presentation.pdf`、`preview/*.png` | 可编辑源文件、实际导出件与预览。 |
| `result.json` | `case_id`、`status`、原合同字段、`editable_source`、`export_artifact`、`sources`、`content_map.slides`、`compliance_checks`、`changes`、`runtime`、`workorder_echo`、`rollback`、`errors`、`exceptions`、`degradations`、`uncertainty` 与 `pending_human`。 |
| `template_spec.json` | 模板与各部件摘要、页面与备注尺寸、主题字体色板、母版样式、占位符和最终逐页绑定。 |
| `format_compliance.json` | CI-01 至 CI-16 的实测值、结论、XML 部件与片段定位。 |
| `run_context.json`、`run.log` | 工单与各页构建上下文，逐阶段写盘的运行记录。 |
| `export_check.json` | PDF 回读、字体实测与替换、页面文字边界、预计溢出、降级原因。 |
| `page_diff.md`、`version_history.md` | 模板和成稿逐页对照、引文匹配、待复核项、检查时的文件摘要和回退方法。 |

## 判定、降级与运行条件

CI-01/02 比对页数和尺寸，03–05 检查母版、版式、主题，06/07 检查绑定和占位符，08–12 检查标题、字号、行距、字体与颜色，13–16 核对页脚、页码、溢出和讲稿。格式证据包含部件名、定位器、摘录与回读标记。对照报告对引句折叠空白后查找，也记录可核实的截断前缀。引文缺失、无法抽取和版式偏差均应结合具体页面复核。

运行使用 Python 3 标准库。将 `soffice`（或 `libreoffice`）、`pdftoppm`、`pdftotext`、`pdffonts` 和可用的 `fc-match` 放在 PATH 中。缺少渲染器时保留已有源文件与降级记录；PDF 无文本层时需要补充可抽取材料。导出字体受本机安装字体影响。字号模型依据字符宽度和行高估算，应同时查看 PDF 页内文字回读。母版样式解析以首个母版为主，讲稿交付在 JSON。运行异常会记录在结果中，入口正常返回时也要检查 `status`。真实模板、两组合规检查、成功的 PDF 导出与导出核查、无运行错误共同决定 `ok`。

平台每例预算为 900 秒、64 次模型请求。尽早运行入口并检查中间产物，导出调用有独立超时。操作 Agent 接近 780 秒时应转入收尾，交付已写盘的部分结果。此时间点由操作 Agent 掌握。

## 合成示例与自检

```bash
python3 -B scripts/main.py --help
python3 -B scripts/selfcheck.py
```

自检在临时目录生成表面降温实验短文、八页工单与可打开的合成模板，并用与正式运行相同的入口构建。它验证页数、母版、逐项证据、PDF 文件头、空目录和受损输入。各项检查与临时目录清理都成功时，最后输出 `SELF-CHECK PASSED`。Windows 会锁定仍打开的 PPTX；自检可能在全部检查通过后，于清理临时目录时报 WinError 32。要在 Windows 上复核并保留可打开的产物，可在 Skill 根目录用以下两条命令生成工作目录并运行正式入口：

```bash
python3 -B -c "import sys,pathlib;sys.path.insert(0,'scripts');import selfcheck;selfcheck.build_case(pathlib.Path('demo-input'))"
python3 -B scripts/main.py --input demo-input --output demo-output --slides 8
```

入口和装配位于 `scripts/main.py`，抽取、页规划和 OOXML 发射位于 `scripts/verify.py`；`scripts/spec.py` 实现模板、逐项合规、回退和渲染回读；`scripts/reports.py` 写运行记录。完整字段说明见 `references/artifact_schema.md`。更换模板时重跑同一入口，保留原始输入，通过工单、逐页证据与渲染件定位变化。
