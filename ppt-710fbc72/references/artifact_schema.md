# 产物字段与复核方法

## 模板规格

`template_spec.json` 的 `template` 保存 path、bytes、sha256、package_parts、kind。kind 标识实际输入模板或内建骨架。`slide_size` 含 cx_emu、cy_emu、width_in、height_in、ratio、ratio_value、orientation 和取自文件的 evidence。另存 notes_slide_size。counts 统计母版、版式、主题、原页和媒体。
    
masters 的每项包含部件路径、摘要、占位符、clr_map、tx_styles、字号与正文行距、声明的版式数。占位符记录类型、索引、名称、EMU 与英寸矩形。layouts 包含 index、part、sha256、name、type、placeholders、placeholder_types、clr_map_ovr、show_master_shapes。theme 提供部件标识、颜色方案和 major/minor 的 Latin、EA、CS 字体；theme_fonts、palette 便于直接读取。

protected_parts 的键为包内文件名，值为部件 SHA-256。生成前 layout_map_status 为 pending_build。生成后 layout_map 按 page 列出 role、layout_part、layout_index、layout_name、layout_type、placeholders_filled、placeholders_available、placeholders_used_of_available、invented_placeholders 和 freetext_boxes。结果标为 resolved，layout_map_summary 给出页数、用到的版式数和新增占位符数。workorder 与 parse_notes 保存工单和读入时的例外。

## 格式合规

`format_compliance.json` 的 items 是有序检查记录。每项含 id、item、requirement、actual、status、evidence 和 note。evidence 进一步给出 part、locator、snippet、verified_in_part 等实际取证字段。聚合字段为 total、passed、failed、fail_ids、pass_rate、pass，另记模板名、模板类型、生成时间。合成模板的保护核验仅衡量本次装配前后的内部一致性。

| 检查 | 读取目标 |
|---|---|
| CI-01 / CI-02 | 工单页数、实际页数以及两端页面尺寸比例 |
| CI-03 / CI-04 / CI-05 | 母版、版式及主题各部件摘要 |
| CI-06 / CI-07 | 逐页版式关系、占位符使用和自由文本 |
| CI-08 / CI-09 / CI-10 | 标题层次、显式字号与工单下限、行距与继承 |
| CI-11 / CI-12 | 字体使用与主题色板 |
| CI-13 / CI-14 / CI-15 / CI-16 | 页脚、页码、空间容纳与讲稿证据 |

## 导出和渲染

`export_check.json` 区分 PPTX 事实（slides、size_in、ratio）和 PDF 事实（路径、文件头、页数、字节数、尺寸、MediaBox、嵌入字体、图片和加密状态）。consistency 比对页数与宽高。fonts 包含主题字体、PDF 字体表及其来源、字体判定、中文使用情况。替代字体可能记录为 metric_substitute 或 substituted，未调用的脚本字体可记作 not_exercised。render_text 包含工具、分页文字数、墨迹边框、越界文字数和最小边距；overflow 给出估算模型、相关页和估计比例。rules 汇总页数、尺寸、溢出、文字边界和字体嵌入五项。pass、status、degradations 反映可完成的实际检查。

## 差异、版本和日志

`page_diff.md` 先比对模板规格，再逐页列出角色、标题、版式、占位填充、字号、页脚、页码、估算比例和偏差。下一表以页号连接 claim、locator、quote 与实际匹配结果。最后记录待复核页。result.page_diff 引用文件摘要，并给出 rows、pages、quote_hit、quote_miss、deviations。

`version_history.md` 保留 v0、v1、v2 三个阶段标签、装配与检查记录、生成该报告时可见的产物字节数和摘要前缀，以及回退方法。`result.json` 在报告完成后还会回填，历史表中的中间摘要属于当时的版本。

`run.log` 每行记录 UTC 时间、运行秒数、级别、阶段和消息。result.run_log 记录路径、行数和阶段序列。重复阶段按发生次序保存。

## 保护与回退

result.rollback 含 strategy、source_of_truth、protected_parts、checked、drift、repaired、verified、method、manual_path 和 level。将检查对象与装配前同一部件对照，发生漂移时使用原件字节重新打包。页内容重新生成，PDF 和 PNG 随后重新导出。
