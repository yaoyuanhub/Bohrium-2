# 选定数据后批量生成绑定

Python 3.10+ 标准库。只在需要时读。示例的原始 CSV 与两个 JSON 均由本项目虚构。每个阶段可独立使用。此工具负责展开你已决定的选项，不会挑列、选图、推断单位、补值或生成结论。输出只写新路径，已有候选另取名，先在工作区验收再交付。

## 先选来源

先按 SKILL.md 完成合同初始化、原件和许可盘点。看 examples/selection.json。另写本次选取说明，不沿用虚构数据。case_id 用实际字符串。每表指定技术 ID、准确路径、原件位置 locator、行和列。CSV 记录从标题后第一条算 1，XLSX 写 sheet 和 header_row，数据用物理行号。rows 用整数数组，确认全部适用才写 "all"。每列写 name、source_column 大写列字母、header 精确列头、label 可读名称、unit、type 为 text 或 number。正数与零保留原文，空白记缺测，不能精确还原的数字停下。非空缺失码、单位换算、复合标题或 PDF 表可回到常规 D/J 路径。不可绕过来源冲突。

~~~bash
python "$K/scripts/author.py" freeze --plan "$W/selection.json" --data "$D"
~~~

对照行数、表头、源列、首尾与异常格。D 的来源 ID 为 src_ 加表 ID，行 ID 为 r 加真实行号。照常核对主体与注脚并写 source_map.json。随后读 choice.md 决定图型、误差与视觉表达。

## 后定编码

参见 examples/encoding.json。x、y 写 type、单位、可见标题、域、画布范围和 source_locators。每个系列由你填 series_id、table_id、label、row_ids、mark_type、x_field、y_field、style 和来源。支持 bar、point、line、area、errorbar、text。系列的 row_ids 按绘制顺序填写，"all" 沿用冻结顺序。误差按 data.md 的 error 对象传入，确保 y 与误差单位一致。无证据时省略，不补成零。style 必填画布宽高，其他视觉参数按任务给出。未决项写 uncertainties。

只有明确按数值顺序连接并需要处理缺测的 line 或 area 才设置 sampling。此时 row_ids 包含所有相关观察行，包括空白 y，x 严格递增。多组长表按实际主体分别选行，不得混用组别。
- 只有观察表时用 "sampling": {}。仅显式缺测断线，时间间距不作证据。
- 有独立计划表时，先在 D 冻结该表。sampling.schedule 指定 table_id、field 及该系列预定时点对应的 row_ids 数组。数值与单位须能直接比对。计划外观察、重复时点、缺失 x、整系列无实测或单位不一致都要回到原件处理。禁止由点距臆造计划。
- 结果系列 row_ids 只留实测，sampling.observations 保留选择，gaps 给出计划格和缺测格，整行缺失时 observation 为 null。break_after 指定停止连接的行。终审在 recovery 的 sampling 逐条核查并向图注写明缺口的时点、理由与证据，不用补零或直线填空。未启用采样规则时沿既定顺序连接，手工构建 J 可同样填写 sampling.observations 后调用 refresh。

~~~bash
python "$K/scripts/author.py" bind --data "$D" --plan "$W/encoding.json" --mapping "$J" --style "$S"
~~~

回到主入口执行映射、回源、绘制、文件检查和终审。计划与选取记录保存在工作区。plot_chart.py 重画仍仅依赖 D/J/S。现成的 J 请先核验，不能通过重新编制掩盖错绑。

## 原有制图输入完整时的纯数据编辑

仅限有原始映射、固定样式、本工具可字节重现的旧图与新版真实表的数值修改。先按入口 update-cell 并回源和构建，在原来的 check-revision 调用上增加下面两个参数，日志用新路径。不要同时给元素授权。

~~~bash
--data-style "$S" --edit-log "$O/change_log.json"
~~~

从旧账本只替换授权格的新原文和类型值并重算，重画两版比字节，另查完整源表。返回 dependent_geometry 指出上一点持有的相邻线段或面积片。日志记录祖先和叶元素，confirmation 保留 required。检查完整图稿和两版源表，不代替人工确认。文件验证器在原有编辑参数外同时追加以下参数，每个授权格重复 --allow-cell。

~~~bash
--before-mapping "$W/mapping.before.json" --data-style "$S" --allow-cell "$T|$R|$F"
~~~

混合编辑分开留存数据版及经单独授权的样式版。有证据冲突、旧稿不复现或授权不符时保留旧版并报告，禁止降低检查强度再放行。
