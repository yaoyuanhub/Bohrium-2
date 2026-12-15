# 失败处置表
按现象从第一处出错环节重做。始终留前一轮可用文件，每轮用独立目录。命令完整语法见 delivery.md 和 spec.md。
|现象|先查|恢复与停止|
|---|---|---|
|空材料、截尾、损坏 JSON|probe 的路径、task_length、编码、末行|打开完整原件。修正自写规格，输入不可改。合同缺失就列明缺失字段|
|PDF 稀疏、扫描、无表|extract 报告 pages、ocr_status、page_images、errors|先核对页图，确认文字层或 OCR。工具不全可用 pdftotext -layout 和 pdftoppm -f N -l N -png；页码和未读部分逐项注明|
|表格类别不符或漏条|工作表、重复类别、字段、data_legend_sync|手对原始行与实际条。只对唯一类别单表用同步。单位、时间或分母不明先省该数字|
|validate 返回 1 或 2|errors、warnings、encoding|修断边与 ID，核心字段缺失回源。单独 validate 的 2 为严格提醒，encoding-check 的 2 为硬错，统一 2 看 stop。JSON 解析异常和非法 palette 查 stderr|
|色阶不可信|实际上下界、声明字段、节点值|回源修范围。缺值用普通形，不能用中点假装差异。严格倍数换坐标图|
|路径挡字、边重叠|端口、curve_offset、标题带、实图|优先明确 top/bottom/left/right 和正负偏移，调 gap 或缩短标签。长词手动换行。graphical 关系必须与证据相符|
|原图不匹配|extract 树、目标 ID、命名空间、继承样式|先复制核查子树。多行会重建跨度，保留样式需在授权内精确局部处理。翻转后查真实端点。图例 matches=0 即未命中。部分失败从原件重放|
|图表空或错序|检查列、非空行、逐格误差与图例|纠正 sheet/列名，空系列不要解释。矩阵块可能为 image，可重做数据图。缺条件停止比较|
|合成重号、裁剪丢失|原 viewBox、内部 ID、href、普通面板字母|先移除自制分件重复标签，修合法引用后重拼，必要时一列。外部原件未经授权不改|
|导出缺失或过旧|export_backends 的逐项 attempts、实际路径和修改时间|按 delivery.md 顺序退到可用后端。只审图表用 --skip-export。必须件失败用 partial，禁止拿旧件补数|
|缺字或像素异常|字体列表、pdffonts、pdfinfo、实际 PNG|明确指定安装字体。PyMuPDF 兜底的字体、CSS 和物理尺寸可能偏离，复看真实文件，必要时用获准的浏览器打印或 Inkscape。无可用方案披露偏差|
|审计 WARN 或 FAIL|检查 13 项、边暗像素、灰度与 PDF 文字|针对问题返修，整体灰度不代表局部对比，空图例须核真实内容。附加件另查|
|结果缺件、字段类型错或旧哈希|逐件读取、合同对象中的 name/field/key、首个主件|先写 partial，再完成必要交付并重算哈希。补特有字段后核对真实 ID 与状态。无可用主件写 failed|
|临近预算|剩余时间、当前可用件|优先保存实际可用 SVG、导出、证据与 result。停止非必要试验，说明未核实处|

