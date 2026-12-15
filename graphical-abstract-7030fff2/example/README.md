# 安装与可替换示例
解包到可读取的 SKILL_DIR，根下直接放 SKILL.md。Python 3.9+。仅在获准的环境中由部署人员提前执行 python -m pip install -r requirements.txt。工具不自动安装。脚本采用 lxml 保留 XML 命名空间，CSV 和 JSON 用标准库。绘图与统计用 Matplotlib、NumPy。仅 Excel 需要 openpyxl，旧 xls 另需 xlrd。PNG 检查用 Pillow 和 NumPy，PDF 提取和审阅用 PyMuPDF、pdfplumber。其余后端按 guide/delivery.md 选用当前已有的命令。中文建议有 Noto Sans CJK SC 或系统中文字体。安装包不附第三方库、字体或任何运行结果。

本例全是示意材料。设 K 为安装目录，W、O 为两个新目录。先读 task.md、case.json、note.md 和 readout.csv。主体、限制、条标签均可换，需同时更新证据与图例。以下从安装目录执行，示意图应呈现 A 17 ms 和 B 11 ms。
~~~sh
K="$PWD"
G="$K/scripts/studio.py"
I="$K/example"
W=./demo-work
O=./demo-out
python3 "$G" probe --input-dir "$I" --work-dir "$W" --output-dir "$O" --out "$W/probe.json"
python3 "$G" run --spec "$I/ga.json" --source-data "$I/readout.csv" --category-col mode --value-col delay_ms --work-dir "$W/a" --outdir "$O/a" --name loop
python3 "$G" run --mode edit --input-svg "$O/a/loop.svg" --ops "$I/ops.json" --work-dir "$W/b" --outdir "$O/b" --name revised
python3 "$G" result --case-json "$I/case.json" --editable-source "$O/a/loop.svg" --export-file "$O/a/loop.pdf" --export-file "$O/a/loop.png" --provenance-json "$O/a/provenance_map.json" --audit-json "$O/a/export_audit.json" --summary "示意首稿，待复核" --status partial --out "$O/a/result.json"
~~~
查 provenance_map.json 中节点 method 对应 node-method，操作后在 change_log.json 查旧字与新字。若另有更正表，复制规格到工作区，按更正表改 items 的 value、unit、结论、图注、证据和字段名，重新对表运行 A 到新目录，并重新编辑受影响的副本。禁止只改 SVG 数值文本。打开 PDF 和 PNG 检查可选文字、字形、测量边界、实际色块和比例。换单位前同时换算误差、标度和标签。最终结果按真实合同独立组装。

