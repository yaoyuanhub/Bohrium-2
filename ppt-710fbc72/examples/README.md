# 合成调用样例

本例用虚构数据演示接口。把 `template.pptx` 替换为本机实际可打开的学术模板。先新建 `out` 目录，在 Skill 根目录运行：

```bash
python scripts/probe_template.py template.pptx --out out/template_report.json
python scripts/pptx_build.py examples/deck.json out/deck.pptx template.pptx --report out/template_report.json --log out/layout_log.json
python scripts/pptx_build.py examples/deck.json out/baseline.pptx
python scripts/fit_audit.py out/deck.pptx --deck examples/deck.json --report out/template_report.json --baseline out/baseline.pptx --log out/layout_log.json --out out/fit_audit.json
python scripts/pptx_verify.py out/deck.pptx examples/deck.json --evidence examples/evidence_map.txt
python scripts/render_preview.py out/deck.pptx --outdir out/previews
```

示意输出为一页可编辑的 `out/deck.pptx`，一条含 12.5% 的证据，以及对应的继承链和验收报告。两套报告分别记录结构检查与模板对账。渲染可用时，预览目录会保存 PDF 和 PNG。
