# Synthetic example

These files demonstrate the interfaces using an invented bench comparison. They are shared with the local smoke test. Run the commands from the Skill directory, with `out` as an output directory.

```bash
python -X utf8 scripts/env_and_input_probe.py --input-dir examples/minimal_ga_example --out out/probe.json
python -X utf8 scripts/source_extractor.py --file examples/minimal_ga_example/sample_paper_summary.md --out out/source.json
python -X utf8 scripts/validate_ga.py --spec examples/minimal_ga_example/sample_ga_spec.json --source-data examples/minimal_ga_example/sample_results_data.csv --category-col configuration --value-col loss_w --out out/validation.json
python -X utf8 scripts/render_ga.py --spec examples/minimal_ga_example/sample_ga_spec.json --out-svg out/ga.svg --out-provenance out/provenance_map.json --out-layout out/layout_report.json
python -X utf8 scripts/export_and_audit.py --svg out/ga.svg --out-audit out/export_audit.json --preset elsevier_ga --dpi 300
python -X utf8 scripts/edit_ga_svg.py --input-svg out/ga.svg --ops examples/minimal_ga_example/sample_edit_ops.json --out-svg out/ga_edited.svg --out-changelog out/change_log.json
python -X utf8 scripts/render_data_chart.py --data examples/minimal_ga_example/sample_results_data.csv --chart-spec examples/minimal_ga_example/sample_chart_spec.json --out-prefix out/chart --out-mapping out/data_mapping.json
python -X utf8 scripts/compose_multipanel.py --panel a:out/ga_edited.svg --panel b:out/chart.svg --out-svg out/combined.svg --out-manifest out/multipanel_manifest.json
python -X utf8 scripts/export_and_audit.py --svg out/combined.svg --out-audit out/combined_audit.json --preset nature_double
python -X utf8 scripts/build_result_json.py --case-json examples/minimal_ga_example/case.json --summary "Synthetic bench comparison; see source and mapping." --editable-source out/combined.svg --export-file out/combined.pdf --export-file out/combined.png --provenance-json out/provenance_map.json --changelog-json out/change_log.json --data-mapping-json out/data_mapping.json --audit-json out/combined_audit.json --out out/result.json
```

The narrative figure contains four panels, four entity nodes, three directed links and one three-item bar group. The edited SVG changes a relation label and legend label and adds a note. The companion chart carries the same measured values and error column. The combined figure keeps both sources as editable vector panels.
