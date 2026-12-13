---
name: scientific-schematic
description: Create editable scientific relationship, process and containment diagrams, or make source-grounded changes to an existing SVG. Use for work orders that require traceable entities, connectors, values and genuine exports.
---

# 科研示意图生成与编辑

先读实际工单、原始材料和已有图稿。运行 case_brief.py 清点输入，按需定位原文。用原工单简列新增、修改、保留、单位和导出要求。科学关系记录端点、方向、含义和来源，内容不确定时在结果里标明。

按工单走一条主路，具体调用见 [WORKFLOW.md](WORKFLOW.md)。

- 新建关系、流程或数据图：需要分层用 layers.py，有坐标或表格规格用 figure.py。用 relations.py 与 evidence.py 核对科学对象及实际标注。
- 包含关系或空间图：有来源的父子归属用 hierarchy.py。原材料的坐标或空间形态决定图意时，保留该几何关系。回读位置、分组及证据。
- 返修已有图：保留原图的画布和非目标对象。核对旧值后用 source_edit.py 局部修改，简单改字可用 svg_edit.py。按需用 ports_audit.py 测量指定箭头的方向与端点，用 evidence.py 回查数值和单位。

仅当工单明确要求按 CSV 批量同步原图的多图元配色、标签及图例计数时，用 table_sync_plan.py 生成 source_edit.py 的原生编辑计划。普通绘图和单值返修沿用上述主路。

首版可验证主稿已有时，按原合同用 verify.py --draft 保存含真实路径的 partial，写清缺项。返修步骤留在 /app/work。

最终交付依次做三步：

1. 确认工作目录的目标格式预览通过。目标含 PDF 时优先看最终 PDF 转出的 PNG。核对文字重叠和裁切、箭头方向和端点、图例与主图、关键数值及单位、保护对象。结合证据与原稿差分确认后修正具体问题。
2. 将已核查的同版主稿、导出及对应报告同步至 /app/output，按工单命名。对照开头的五项工单要求和结果草稿，记录实际交付与缺项。
3. 以原 case_id 和 output_contract 在 /app/output 运行最终 verify.py --draft，确认 result.json 指向已同步版本。

Harbor 输入位于 /input。example.py 提供离线合成示例。
