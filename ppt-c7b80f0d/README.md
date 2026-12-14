# paper-to-academic-ppt

用实际论文和指定模板制作可讲、可编辑、逐页能查回论文的学术汇报，交付 `deck.pptx`、`deck.pdf`、`result.json` 与 `slides.md`。适用于 Bohrium 论文转学术 PPT、科研组会、学术会议、开题或毕业答辩。

## 1. 方法

- 以 Assertion-Evidence 组织报告。每页只放一项主张，用标题直接给出结论，辅以 2–4 个短要点，图文页分栏。
- 用诸如 `[E001]` 的编号把主张、数字和图表连回物理页、印刷页、章节、图表或公式号及短引文。分别标记论文陈述的 `reported` 和多条证据支持的 `inferred`。
- 两个检查工具探测环境、测绘模板，三个校验器检查 JSON、Markdown 讲稿和真实 PPTX，包括页数、证据对应关系、标题和潜在溢出。这 5 个脚本支持 Python 3.9+ 及标准库。
- `references/scoring-rubric.md` 是供 Agent 修改稿件、科研团队互评使用的 100 分自评量表。

## 2. 文件

| 相对位置 | 用途 |
|---|---|
| `SKILL.md`、`README.md` | 加载入口、输入仲裁与八步执行流程；使用说明和自测。 |
| `references/output-schema.md` | result.json 字段、值域与引用关系。 |
| `references/pptx-layout-rules.md` | 字级、版心、双栏、图片比例及防溢出。 |
| `references/quality-checklist.md` | 四项成品检验标准。 |
| `references/scoring-rubric.md` | 分项评分与扣分。 |
| `references/exception-handling.md` | 处理输入、模板、语义与导出异常。 |
| `templates/slide-outline.md` | 逐页大纲及三段讲稿格式。 |
| `scripts/inspect_env.py`、`scripts/inspect_template.py` | 探测软件和外部命令，读取模板的布局、占位符和位置。 |
| `scripts/validate_result.py`、`scripts/validate_notes.py`、`scripts/validate_pptx.py` | 分别核对结构化证据、讲稿与 JSON 的对应、演示实体与结果的一致性和容量风险。 |
| `assets/example/example.md` | 输入样式、逐页映射和讲稿的完整示例。 |
| `assets/example/real-paper-demo.md` | 以 Attention Is All You Need 演示真实论文转换和冲突记录。 |
| `GITHUB_URL.txt` | 公开分享作品时，根目录中存放本作品公开 GitHub 地址的文件。 |

## 3. 调用示例

> 请用 paper-to-academic-ppt 处理本次案例。先读 /input/case.json 与 /input/task.md，核对论文、模板和起始稿、页数上限、受众及输出合同。运行 inspect_env.py 与 inspect_template.py 确认工具和占位符。提取五段式主线及关键图表，规划一页一主张的页序，通过 [E001] 等编号建立双轨证据映射。生成 /app/output/deck.pptx、/app/output/result.json、/app/output/slides.md，导出 /app/output/deck.pdf，逐页查看渲染。最后用 validate_result.py、validate_notes.py、validate_pptx.py 核验结果。

## 4. 依赖和降级

五个工具可在 Python 3.9+ 的标准库环境下运行。制稿与改稿推荐 `python-pptx`，读 PDF 与高清裁图可用 `pymupdf`、`pdfplumber` 或 `pypdf`，计算图片比例可用 `Pillow`，PDF 导出用 LibreOffice。实测依赖缺失时依 `references/exception-handling.md` 降级，并在 `status`、`uncertainty`、`change_record` 如实登记成品、缺口与检查情况。

## 5. 本地自测

从 Skill 根目录按实际输入路径运行。前两条生成工作报告，后三条用于交付前校验。

```bash
python scripts/inspect_env.py -o /app/work/env_report.json
python scripts/inspect_template.py /input/template.pptx -o /app/work/template_map.json
python scripts/validate_result.py /app/output/result.json --case /input/case.json
python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json
python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json
```

## 6. 公开地址

公开分享本作品时，在打包前把可直接访问的本作品 GitHub 地址写入根目录 `GITHUB_URL.txt` 的第一行。
