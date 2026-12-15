# 两行虚构距离
North 1.80 mm，SEM 0.00 mm。South 3.20 mm，SEM 0.15 mm。字段 alpha 代表距离。三个 demo 文件分别展示冻结事实、映射和解析样式。synthetic://teaching 使用全零摘要作合成标记，不能核验真实来源。调用见入口末节，不导出时应得到 figure.svg、plot_chart.py、build_audit.json、design_audit.json 和 not_requested 报告。两个类别的单系列中心为 250、550，顶部 346、304，零误差仍有两帽。真实数据改用自身字段、单位和定位，执行入口中的真实哈希检查。

## 可选的缺测示例

虚构光学读数。Reference 按 visits.csv 在第 2 小时应有读数但整行缺失。Exposed 没有该计划，第 3 小时为空白。其他各行不因间距断开。切到安装根目录，以空的工作目录演示，两步之间照常审阅 D 和选图方法。

~~~bash
cd "$K"
python scripts/author.py freeze --plan examples/selection.json --data "$W/probe.json"
python scripts/author.py bind --data "$W/probe.json" --plan examples/encoding.json --mapping "$W/links.json" --style "$W/view.json"
python scripts/validate_mapping.py "$W/links.json" --strict --verify-source-hashes
python scripts/chart_tool.py audit-source --mapping "$W/links.json" --output "$W/readback.json"
python scripts/chart_tool.py build --data "$W/probe.json" --mapping "$W/links.json" --style "$W/view.json" --out-dir "$W/probe" --strict
~~~

应有 9 个点、18 条通道绑定、5 条有效线段，两组在第 1 小时处停止连接，后面恢复。design_audit.json 的 numeric_mark_recovery.sampling 列出缺口。示范用 CSV 真实落盘，核验文件字节，业务数据完全虚构。
