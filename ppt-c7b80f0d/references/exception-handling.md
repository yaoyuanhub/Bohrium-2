# 在材料、模板或渲染受限时交付

每次降级都应可见。依照 `output-schema.md` 第 1 节设置 `success`、`partial`、`failed` 或 `stuck`，用真实的读取情况和实际输出解释状态。

## 输入材料

| 情形 | 如何确认 | 处理 | 状态 |
|---|---|---|---|
| 扫描 PDF 或缺文本层 | 页面能看到图像，文字提取为空 | 仅在具备 OCR 时识别，并声明识别风险。对照渲染页人工核实关键数字，严禁猜测。 | `partial` |
| 文件加密或无解密权限 | 解析时出现加密或解密错误 | 记下位置和影响范围，对未读部分停止推断。 | `partial` 或 `failed` |
| 缺页或损坏 | 解析中途失败或目录与物理页数对不上 | 列出缺失页码和依赖这些页的实验结论、图表。 | `partial` |
| 关键公式、图表仅有位图 | 无法提取矢量文字或 LaTeX | 登记页码、图表号、分辨率限制。只写可读的趋势或明确标为近似的读数，不补造精确小数。 | `partial` |
| 补充材料未提供 | 正文多次指向输入中缺少的 Appendix/Supp | 在 `uncertainty.not_reported` 和 `sources` 登记缺件，写明无法复核的内容。 | `partial` |

## 模板、制稿和渲染

- 没有双栏或占位符数量不足时，选最贴近需求的通用内容布局；按 `pptx-layout-rules.md` 的安全边界建立双栏文字区和图片区。保留母版背景及页脚，在 `change_record` 说明。
- 大表提取关键行列为至多 6 行 × 5 列的对照，并标出原文全表位置。难以排版的公式可高清裁图，旁注变量含义。
- 局部改稿直接修改原 `Presentation` 对象中指定页的占位符，以免从空白稿重建时破坏母版。
- 缺少 `python-pptx` 时交齐 `slides.md` 和 `result.json`，包含各页布局和坐标规划。设为 `partial`，说明缺少 python-pptx 导致未生成 PPTX，严禁创建空文件充作成品。
- 若宿主缺指定中英文字体，导出 PDF 后检查实际替代字体（例如 DejaVu Sans），确认是否造成出框，把变化写入 `change_record`。
- 缺少 LibreOffice 时在 `change_record` 记录“环境无 LibreOffice 未导出 PDF”。用 `validate_pptx.py` 的几何容量检查评估溢出风险。

## 叙事、语义与约束

- 论文叙事松散时，将不确定之处写入 `uncertainty.uncertain`，选证据最充分的核心实验串起页序，动机仅取自论文。
- 正文引用与图表编号错位时，按图表所示的实际内容解释，在 `uncertainty.conflicts` 记录正文笔误。
- 方法、流程的示意图（Schematic）用于解释结构和机制。性能改善须有实测图（Empirical Plot）等定量依据。
- 比较表清楚标注 `Baseline` 与 `Ours`，写明每个数值由谁报告、属于哪个方法。
- `case.json` 与 `task.md` 冲突时，依次采用 `output_contract`、`task.md` 明确指令、`case.json` 通用参数，在 `uncertainty.conflicts` 写明冲突。

## 如实记录

严禁虚构 `deck.pdf`、软件版本、渲染日志或终端输出。引用外部背景时在 `sources` 另建 `type: "external"` 的记录并给出来源，不能登记成 `P1`。标为 `not_reported` 只说明论文未报告，不能据此宣称论文证明某事物不存在或某方法无效。
