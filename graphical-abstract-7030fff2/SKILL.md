---
name: editable-graphical-abstract
description: Generate an editable, single-page scientific graphical abstract from primary research evidence, revise a supplied SVG, chart measured results, or assemble vector panels. Supports data-bound entity graphics and complete figure jobs. Use for source-traceable diagrams, spatial mechanisms, quantitative encoding and publication exports.
---

# Editable graphical abstract

Open the case's `case.json`, `task.md`, primary papers, source tables and supplied artwork. Record the case ID, requested figure names, output formats, original result fields and constraints. The installed Skill lives at `/skills/weekly-skill`. Use `/app/work` for drafts and `/app/output` for case deliverables. The commands below use the Harbor paths. Replace example filenames with the paths in the work order.

## Produce figures directly

After reading the actual inputs, use the following for a new summary. Use the required name, inspect the exported page and fix any missing scientific fields. See [runnable spec](examples/minimal_ga_example/bound.json). The specific drawing, editing and audit commands below remain available independently.

~~~bash
S="${SKILL_DIR:-/skills/weekly-skill}/scripts"
python3 "$S/produce.py" --spec /app/work/ga.json --name figure --case /input/case.json --outdir /app/output
~~~

If a measurement belongs to an entity, use `encodings` to link its ID to an original table row. This draws a quantitative mark and direct value inside the node, with matching units and a keyed scale. Keep unsupported effects qualitative. For exact schema, optional fields, chart companions and original edits in one call see [measurements and multiple figures](references/quantitative.md).

## Inspect the inputs

```bash
S="${SKILL_DIR:-/skills/weekly-skill}/scripts"
W=/app/work
O=/app/output
mkdir -p "$W" "$O"
python3 "$S/env_and_input_probe.py" --input-dir /input --work-dir "$W" --output-dir "$O" --out "$W/probe.json"
```

Read the probe's input inventory, output contract, fonts and available exporters. Run the extractor on each relevant primary file. For a PDF, keep the rendered pages and check the cited figure, caption, axes and text visually. For a table check sheet, column names, units, replicate structure and missing cells. For an SVG inventory the original IDs, live text, dimensions and layers.

```bash
python3 "$S/source_extractor.py" --file /input/paper.pdf --render-pages-dir "$W/pages" --out "$W/paper.json"
python3 "$S/source_extractor.py" --file /input/source.csv --out "$W/table.json"
python3 "$S/source_extractor.py" --file /input/original.svg --out "$W/artwork.json"
```

## Choose the operation

| Work order | Procedure | Record to keep |
|---|---|---|
| Create a single-page summary or spatial mechanism | Author and validate a specification, then render it | Element-level provenance and a layout report |
| Change a supplied figure | Edit the original SVG tree by ID. Inspect each reported change | Original element IDs and the before/after change log |
| Plot source measurements | Map the actual table columns and groups into a chart | Data-to-mark mapping with units and source rows where available |
| Combine a diagram and charts | Place the editable artwork in one document with distinct panel labels | Source file and placement of each panel |

### Draw a new figure

Use the [specification starter](references/ga_spec_template.json), [visual grammar](references/ga_visual_grammar.md) and [style and size presets](references/ga_presets.json). Replace the starter's example instructions with actual evidence. Choose a narrative or spatial reading order from the case. A narrative communicates the problem, method, measured result and conclusion under its tested conditions. A biological mechanism should use the entities, compartments, relation directions and qualifiers in the primary paper. For example, location or co-occurrence alone does not establish activation. A short strip can use three stages. Grid and free positioning are available when the work order dictates geometry.

When the work order calls for a compartment figure (including figure03), read the primary figure and caption to identify which entities belong in each zone and which transitions are evidenced. A membrane, extracellular space, cytoplasm and nucleus can each be its own panel if the source distinguishes them. Receptors, proteins, kinases, genes, cells and phenotypes have distinct glyphs. Select phosphorylation, inhibition, translocation or transcription as appropriate to the cited mechanism.

Start with the target publisher's physical dimensions. The available presets include `elsevier_ga` (180 × 135 mm maximum), `acs_toc` (165 × 95 mm), `cell_ga` (150 × 155 mm), `nature_double` (183 × 247 mm), and `slide_16x9`. Give each panel an ID, role, title and evidence. Assign nodes to panels and specify edge endpoints and relation types. Use the embedded bars for a compact measurement series, an inset for local detail and a continuous colorbar only for a continuous scale. The [preset file](references/ga_presets.json) gives the entity glyphs, relation markers, palettes and physical limits.

Use concise labels, preferably one to five words, with the essential condition, number and unit. Move definitions, sample sizes and methodological caveats to annotations as space permits. Bind each scientific panel, entity, relation, inset, quantitative group and scale to a file, location and piece of evidence. Record unverified relationships with `unconfirmed` and an uncertainty explaining the gap. Draw scale bars only with supported calibration.

Use signed bars for differences across zero. For unsigned values carry through the source's uncertainty definition. Match category names, series order, units, direct labels and legend symbols to the source. Use the Okabe–Ito palette and pair color with distinct shapes, line styles or markers. Verify the result through the grayscale audit and direct labels. Put a dense quantitative comparison in a companion chart if necessary.

```bash
python3 "$S/validate_ga.py" --spec "$W/ga.json" --out "$W/validation.json"
python3 "$S/render_ga.py" --spec "$W/ga.json" --out-svg "$O/figure.svg" --out-provenance "$O/provenance_map.json" --out-layout "$W/layout.json"
```

When the main page needs a comparison from a table, use the raw columns directly. Set the bar group's `table` instead of transcribing `items`. For example `{"id":"delta","panel":"results","title":"Change","unit":"K","error_definition":"SD","table":{"file":"/input/data.csv","label":"group","value":"delta","error":"sd","where":{"run":"final"}}}`. Replace all names, conditions and definitions from the material. Omit error fields if not provided. Preserve signed differences, observed zeros and uncertainty crossing zero. Both commands above read the same table. Check the row numbers and displayed values in `provenance_map.json`. Reconcile duplicate categories or missing measurements from the source. Record gaps and use a supported subset or companion chart when necessary.

For legacy hand-entered items only, add `--source-data /input/source.csv --category-col GROUP --value-col VALUE` to validation, substituting actual headers. Resolve errors before rendering. Inspect the reported warnings, layout, live text and provenance.

For each documented link, follow its start, shaft and endpoint in the exported preview and compare with the primary source. Check return signals separately. Leave connector geometry automatic unless the source fixes it. The renderer keeps clear connections direct, detours around intervening entities and data, then places labels against the complete set of paths. Read `routing_issues` from stdout or `routing.issues` in the layout report. For a conflict, adjust only the affected spacing, port or label and recheck. Preserve the scientific direction and artwork constraints. Describe any unresolved ambiguity in the case result. A clean layout report alone cannot verify the science or rendered fonts.

### Revise an existing SVG

Inventory the original text runs, marker definitions and reused symbols before editing. Use `{"protected_ids":["unchanged-panel"],"operations":[...]}` when the brief protects named objects. A text or tspan ID can be edited directly. For a polarity change, target the edge group or shaft with `flip_edge_polarity` and specify `new_relation_type`. Confirm both the symbol and direction on the actual preview. Verify any corresponding labels and legend entries separately. Shared definitions must not change. Review failed operations, the exact changed subtrees and both file hashes. Resolve the issues or use partial status.

Write an operation list for the smallest changes that satisfy the case. [The SVG edit schema](references/ga_visual_grammar.md) covers text and attribute changes, node and edge addition, relation polarity, annotations, scale and legend updates, translation, removal and viewBox adjustment. Retain unaffected layers, editable text, namespace bindings and IDs. For an incomplete edit, identify the failed targets in the log.

```bash
python3 "$S/edit_ga_svg.py" --input-svg /input/original.svg --ops "$W/edits.json" --out-svg "$O/revised.svg" --out-changelog "$O/change_log.json"
```

### Plot or combine panels

Chart choices include bar, grouped bar, stacked bar, box, heatmap, line and scatter. Select the representation and the columns from the case. Match the chart specification to the source's statistical meaning. Check the exported mapping alongside the table. Inspect separately exported charts with `export_and_audit.py --skip-export`, supplying the SVG, PDF and PNG paths from the chart run.

```bash
python3 "$S/render_data_chart.py" --data /input/source.csv --chart-spec "$W/chart.json" --out-prefix "$O/chart" --out-mapping "$O/data_mapping.json" --dpi 300
python3 "$S/compose_multipanel.py" --panel "a:$O/figure.svg" --panel "b:$O/chart.svg" --cols 2 --preset nature_double --out-svg "$O/combined.svg" --out-manifest "$O/multipanel_manifest.json"
```

## Export, inspect and return the case result

```bash
python3 "$S/export_and_audit.py" --svg "$O/figure.svg" --out-pdf "$O/figure.pdf" --out-png "$O/figure.png" --dpi 300 --preset elsevier_ga --out-audit "$O/export_audit.json"
python3 "$S/build_result_json.py" --case-json /input/case.json --status completed --summary "Replace with the observed result and its scope" --editable-source "$O/figure.svg" --export-file "$O/figure.pdf" --export-file "$O/figure.png" --provenance-json "$O/provenance_map.json" --audit-json "$O/export_audit.json" --out "$O/result.json"
```

The example uses completed for a finished case. Select the status from the inspected deliverables and audit before assembling the result. Use the relevant output stem, size preset and DPI. Supply `--out-tiff` or `--out-eps` when requested. Inspect the actual PNG and PDF for reading order, clipping, overlaps, polarity, series identification in grayscale, label legibility and physical bounds. Check the thirteen audit findings and open the editable SVG. Pass the relevant change log, data mapping and case-specific fields when assembling the result. Recheck the exact case ID, required field values, artifact paths and hashes. Report `partial` or `failed` with specific missing evidence or outputs when appropriate.

The evaluator allocates 64 model requests and 900 seconds per run. Save a first usable figure, exports and structured result early, then refine the highest-impact issue seen in the preview. Use the [result guide](references/output_contract_guide.md), [troubleshooting guide](references/troubleshooting.md) and [complete synthetic example](examples/minimal_ga_example/README.md) for the corresponding task.
