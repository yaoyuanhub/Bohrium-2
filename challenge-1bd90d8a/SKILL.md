---
name: 02-source-value-charts
description: >-
  Build, restyle or revise source-traceable scientific charts with exact source values,
  bidirectional cell and mark links, editable SVG, and verified PNG/PDF.
  Use for source_value_chart workorders, table-to-bar/line/scatter/heatmap,
  data or style updates, and source-preserving edits to existing charts.
  Statistical inference, experimental planning, mechanism or apparatus diagrams,
  graphical abstracts, decorative graphics and slides without data charts are outside scope.
---

# Scientific charts from frozen source cells

Use [mapping and output contracts](references/method.md) to freeze source records, format a chart, and deliver evidence. Use [chart composition](references/chart-patterns.md) when the task leaves encoding or layout choices open. The code handles mechanical checks. The Agent decides what the actual source supports and reviews the rendered pages.

## Begin with the case contract

Create `/app/work` and `/app/output`. Inventory every item under `/input`, including the task, case, workorder, tables, PDFs, text, source images and editable originals. Read the actual files and the runtime inventory at `/app/environment/resources.yaml` or the location given by the task. Inspect PDF tables, figures, captions and notes. For supplied images, record visible axes, ticks, labels, legends and any readable exact annotations. Record unreadable or unsupported materials and their consequences.

Before extracting or drawing, write `/app/output/result.json` with the exact case ID, all fields in the original contract shape, known paths and an honest partial status. Keep the complete output contract snapshot, including fields the Skill does not recognize. After any change in artifacts, validations or limitations, write a new complete result to a temporary file in the same directory and atomically replace the old JSON. Keep source copies, drafts and rendered inspection pages in `/app/work`.

Budget 900 seconds and 64 model calls. Target the input inventory and draft frozen data by **120 seconds / 8 calls**. Target a validated editable SVG with any successful requested exports by **600 seconds / 44 calls**. Preserve valid partial artifacts and record exact blockers as soon as they are known.

~~~sh
S=/skills/weekly-skill/scripts
O=/app/output
W=/app/work
python "$S/chart_tool.py" init-result --case /input/case.json --output "$O/result.json" \
  --contract-snapshot "$W/output_contract.snapshot.json"
~~~

### Long table with one grouping column

For CSV or first-row-header XLSX with up to four groups, prefer this direct route. Read the actual table and notes. Make a short JSON file in work with exact column names. Synthetic shape:

```json
{"case_id":"demo","source":"measurements.csv","kind":"bar","x":"Day","y":"Length","group":"Site","unit":"mm","error":{"field":"SE","kind":"SEM"}}
```

Run `python "$S/series_chart.py" "$W/spec.json" "$O/chart"` into a **fresh** directory. This already freezes, audits, strictly builds, checks group cells and rendered legends, recovers geometry and exports. Go to final review. Recheck after transfer on the same paths with the same command plus `--check`. The output spec resolves source relative to the original spec. Use a separate directory for every version.

- Required fields above except error. Use `sheet` for XLSX, `where` for exact literal filters such as `{"Batch":"A"}`. Source order determines categories, groups and lines. Use bar for categorical x, point or line for numeric x. Do not silently connect missing observations. Check sampling and order first.
- Specify symmetric width as above or absolute endpoints `{"low":"Lower","high":"Upper","kind":"95% CI"}`. Check units and definition in the source first. No aggregation or conversions. Optional x_unit, x_label, y_label, title, font_family, font_size, width, height. With custom labels explicitly include interval meaning in the chart or caption.
- source_map.json ties each SVG mark to its group cell, axes and interval cells. CSV addresses include the header, source_row counts data records. Inspect formulas, display scaling, label rendering and exact series identity. For gaps, conflicting units, nonnumeric x lines, complex axes or unsupported layout use the full workflow below. On errors preserve useful files and log the unresolved scope.

### Local edit of an original SVG

For exact changes to a supplied UTF-8 SVG use this route first. Keep the source read-only. Do not remake an original as a new data chart. List its canvas, text, IDs and one-based element paths with `python "$S/edit_chart.py" /input/original.svg`. Inspect the source and protected objects. Write a work request like this illustrative shape, using the actual source hash and instruction locator:

```json
{"source_sha256":"<inventory hash>","edits":[{"path":"1/2/1","field":"text","before":"Distance","after":"Distance (mm)","reason":"restore supplied unit","source":"task.md, axis instruction"}]}
```

Use either path or id. Run `python "$S/edit_chart.py" /input/original.svg "$W/edit.json" "$O/revision"` into a **fresh** directory. Add `--check` to replay the authorized changes from the untouched original and compare the entire final byte stream, log and exports against the same original request. Retain request.json, change_log.json and actual previews. This route replaces the generated-chart layer and ancestor-ID checks for an external original. Inspect visible changes, identical unaffected regions, references, shared uses, text fit and both exports before final review.

Supported edits are simple text or tspan leaves and existing leaf attributes fill/stroke (#RRGGBB) or font-size/stroke-width (positive user units) without stylesheets or local class/style overrides. Do not edit source values, infer corrections or modify shared definitions. Complex text, ambiguous references, untrusted resources, CSS-dependent style changes or changed geometry require separate reviewed source-preserving work. Report gaps, preserve the original and any valid partial artifacts. Skip new-chart steps for an edit-only order.

## Freeze evidence and decide what will appear

Identify generation, data update, or source-preserving edit. Inventory actual bytes, SHA-256, sheet/page/table and row/column. Inspect original PDF pages, captions and footnotes where necessary. Extract raw literals and typed values separately. Keep true zero, missing and not-applicable distinct. Keep error types, multipliers, sample sizes, signs, and conditions as supplied. A figure image supplies exact numeric data only when the source itself explicitly labels those values. Label authorized digitization as estimated and preserve uncertainty.

Record plot dimensions, scales, labels, fonts, colors, styles, format requirements, allowed edits and protected regions. Use [style presets](references/style_presets.json) only as starting values. Never infer an error definition or silently change units/statistics. Build frozen chart_data.json, mapping.json and style.json using the schema and regenerate the sorted indexes from actual mappings. Use the same frozen cells and metadata in both data and mapping. Record unsourced or unplottable entries and scope limits.

~~~sh
python "$S/validate_mapping.py" "$O/mapping.json" --strict --verify-source-hashes
python "$S/chart_tool.py" audit-source --mapping "$O/mapping.json" --output "$O/source_audit.json"
~~~

For ordinary CSV/XLSX, run the physical reread before final delivery. CSV rows count data records after the header. XLSX rows use their physical one-based worksheet index, and multi-sheet workbooks need an explicit sheet. Check the exact column letter, raw token, typed value, duplicate headers/locators, zeros, missing values and nonfinite values. Review Excel display formatting and formulas without cached values against the source. For PDFs, supplementary text and non-tabular material, preserve the actual hash and record a human or Agent cross-check at the cited page, text line or image region. Retain partial status when an absent source, ambiguous series association, or unexplained error interval prevents a requested encoding.

## Render from the frozen chart and check in both directions

~~~sh
TOOL="$S/chart_tool.py"
python "$TOOL" build --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --style "$O/style.json" --out-dir "$O" --stem figure --export png,pdf --renderer auto --strict
python "$O/plot_chart.py" --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --style "$O/style.json" --output "$W/figure.rerender.svg"
python "$TOOL" verify-rerender --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --style "$O/style.json" --svg "$O/figure.svg" --output "$O/rerender_check.json"
python "$TOOL" recover-marks --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --style "$O/style.json" --svg "$O/figure.svg" --output "$O/mark_recovery.json"
python "$TOOL" reverse-lookup --mapping "$O/mapping.json" --row 'T1|R1' \
  --output "$O/reverse_lookup.json"
~~~

Use actual ID values for the lookup. The one-x/one-y renderer accepts vertical or grouped bars, points, row-ordered lines, area, interval symbols, raw text, and heatmaps. Compose separate panels explicitly if the task requires distinct axes. Keep editable SVG text, named layers and stable IDs. The checker reads from rectangles, points, paths, stems/caps and swatches, and follows those marks back to exact frozen cells. Require matches in both directions and real exports from the final SVG. When the renderer is absent, preserve reviewable SVG and report which formats remain missing.

Run both the numeric recovery and design checks. `recover-marks` reads serialized local geometry. `audit-design` also compares a fresh render, which exposes changes outside those local coordinates, such as a translated group or layer. Use the exact output of the final accepted render for all previews.

## Revise the source or presentation

For a sourced numeric correction, verify the new source file and reread the cell at the same original locator. Stage the new chart_data and mapping. Regenerate dependent geometry and repeat the checks and renders. Compare the staged inputs with the previous frozen records to ensure the approved change is the only source-data change.

~~~sh
python "$TOOL" update-cell --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --table T1 --row R1 --field response --raw '1.80' --value 1.8 --unit nM \
  --source /input/actual.csv --source-sha256 "$ACTUAL_SHA256" \
  --out-data "$W/chart_data.next.json" --out-mapping "$W/mapping.next.json" \
  --record "$O/update_record.json"
python "$TOOL" check-revision --before-mapping "$W/mapping.before.json" \
  --after-mapping "$O/mapping.json" --before-svg "$W/figure.before.svg" \
  --after-svg "$O/figure.svg" --allow-cell 'T1|R1|response' --output "$O/revision_check.json"
~~~

Change a supplied editable SVG on a work copy, preserving original layers, order, IDs, metadata, embedded evidence, style and unrequested objects. Log additions, removals and updates with affected IDs and locators. Repeat --allow-element for reviewed presentation IDs. An allowed presentation edit cannot change an unrelated number or geometry. For a PDF or raster-only original, preserve the original and label any editable reconstruction without claiming to recover its missing layers.

Keep the prior chart, mapping and hashes before a numeric update. Validate the staged `.next.json` files, compare the approved cell and its dependent mappings, then promote the reviewed files together. Rebuild the SVG, render the requested previews again, and update the result and change log. Specify each approved cell or presentation ID separately.

## Review the deliverables

Run design audit at the actual placement scale and inspect the final PNG and the rendered PDF pages. Check editable text and glyphs, axes and units, order and legend, uncertainty meaning, clipping, label overlap, physical scale, font substitutions and real export readability. When original SVG and a change log apply, pass both to validate_artifacts.py. Use --allow-images only to preserve legitimate original embedded material.

Use the literal canvas strings from the workorder. Add `--png-size WIDTHxHEIGHT` and `--expect-dpi DPI` where the task specifies them. Supply every preview listed by the export report. Require matches for paths, hashes, PNG dimensions and readable PDF page geometry. Record unknown page dimensions when the PDF stores them indirectly or in an unreadable stream and inspect the rendered pages. Use the permitted available renderer from the supplied runtime inventory.

~~~sh
python "$TOOL" audit-design --data "$O/chart_data.json" --mapping "$O/mapping.json" \
  --style "$O/style.json" --svg "$O/figure.svg" --output "$O/design_audit.json" \
  --final-scale "$PLACEMENT_SCALE" --min-font-size 7 --min-stroke 0.5 --strict
python "$S/validate_artifacts.py" "$O/figure.svg" --mapping "$O/mapping.json" \
  --plot-script "$O/plot_chart.py" --png "$O/figure.png" --pdf "$O/figure.pdf" \
  --export-checks "$O/export_checks.json" --expect-width "$SVG_WIDTH" --expect-height "$SVG_HEIGHT"
~~~

## Final review and delivery

| Check | Evidence to deliver |
|---|---|
| Task coverage | Revisit the workorder and check each requested chart, panel, size, style, format and edit against existing outputs. Keep the case partial when a requested item is missing. |
| Source integrity | Keep `chart_data.json`, `mapping.json`, `source_map.json` and the source reread report. Inspect exact literals, typed values, units, axes, categories, legend and interval definitions. |
| Editable reproduction | Deliver `figure.svg`, `plot_chart.py`, resolved `style.json` and the strict build/design/rerender/recovery reports. Independently rerun the delivered script with the frozen inputs and check its hash. |
| Actual previews | Supply each requested real export and `export_checks.json`. Record the runner and version, commands, exit status, dimensions and DPI, inspected fonts or observed substitutions, colors, hashes and remaining issues. Inspect the final PNG and rendered PDF at the intended display size. |
| Revision scope | Keep `versions.json` and `change_log.json` with relevant input, parent and output hashes, before/after values, locators, required confirmations and the scoped revision report. |
| Comparison evidence | Record elapsed time, manual corrections, reruns and settings only for actually executed comparable runs. |

Use the original contract to surface the case status, existing deliverable paths, source and revision evidence, remaining uncertainties and any outstanding human confirmation. [Method and evidence](references/method.md) covers runtime dependencies and failure outcomes.

Check the rubric at completion. Actual effect needs evidence from source cells through editable marks and export. Use gain needs a run that can be replayed from identical frozen inputs. Innovation is shown by reverse provenance, vector readback and evidenced cell updates. Reliability needs explicit outcomes for missing/nonfinite values, unit or legend conflicts and unavailable renderers. Ecosystem evidence is the documented runnable interface, validated example and reusable style resources.

Run the [synthetic example](examples/README.md) to see the frozen data, style and mapping generated from an invented CSV before using any real data.
