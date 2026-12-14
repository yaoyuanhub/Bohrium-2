# Figure and chart specification

Make the reading direction explicit. A four-stage summary shows the research question, intervention or mechanism, primary evidence, and conclusion with its validity conditions. A three-stage summary can combine two related phases. A compartment diagram uses the actual spatial hierarchy and should put translocation or signaling arrows at the corresponding boundaries. Grid and free placement suit small figures with few groups.

## Figure JSON

Use [the starter](ga_spec_template.json) and the [style presets](ga_presets.json). The renderer accepts `panels` / `stages` / `compartments`, `nodes` / `entities`, and `edges` / `relations`. The drawing uses ten named SVG groups for background, panels, relations, entities, data, relation labels, insets, annotations, legend and titles.

| Key | Fields |
|---|---|
| `layout` | `mode` is `four_stage`, `three_stage`, `compartment`, `grid` or `free`. Set `h_gap`, `v_gap`, `panel_width`, `node_width`, `inner_h_gap`, `panel_gap`, `cols` and `show_stage_arrows` as appropriate. |
| `canvas` | `width_mm`, `max_height_mm`, `min_width`, `min_height`. Presets supply default sizes. Adjust `font_size`, `sub_font_size` and `font_family` at the top level. |
| Panel | `id`, `role`, `title`, optional `takeaway`; overrides `fill`, `stroke`, `header_bg`, `text_color`. Define spatial panels in intended vertical order. |
| Entity | `id`, panel assignment, `label`, `sublabel`, `entity_type`, `rank`, optional `badge`. Overrides include `shape`, `width`, `height`, `fill`, `stroke`, `stroke_width`, `text_color`. Set `x`, `y` in grid/free modes. |
| Relation | `id`, `source`, `target`, `relation_type`, `label`, optional ports `left`, `right`, `top`, `bottom`. Set `curve_offset`, `stroke`, `stroke_width`, `stroke_dasharray`, `marker_end` when required. |
| Embedded bars | Group `id`, `panel`, `title`, `unit`, optional `max_value`, `items` with `label`, finite `value`, optional `error`, `color`. Signed values use a centered zero line. |
| Scale and insets | `scale_bar` has calibrated `label` and `width_px`. Each inset has `id`, `target_node`, `title` and a list of `details`. |
| Legend | Use `kind` equal to `edge`, `node`, `series`, `category`, `bar` or `colorbar`. Supply `label`, `relation_type` or a swatch, and `colors` with `min_label` and `max_label` for a ramp. |
| Annotations | Records have `id`, `text`, optional `x` and `y`. The bottom band holds details supporting the graphic's concise labels. |

Attach `source_ref` with `file`, `location` and `evidence`. Record uncertain claims with `element_id`, `severity` and `reason`. Treat causal, activating, inhibitory, binding, translocating, indirect and unconfirmed relations as different visual semantics. Use `? `-style unconfirmed marks and record why the relationship could not be verified.

Entity styles distinguish a receptor notch, a gene promoter, a double-lined finding or device, a pill for small molecules, an ellipse for cells, a vessel for samples, and a KPI stripe for measured outcomes.

## Connection geometry

Keep the source's spatial order with panel assignments and ranks. For a return path use two separate directed relations. A self-link needs room beside the entity. The default router considers other entities, embedded plots, header text, badges, anchored notes and existing routes. A zero or omitted `curve_offset` permits detours. A nonzero offset keeps the specified curvature. Explicit ports pin the side, and opposing arcs can use different positions along that side. The SVG retains the original relation ID, citation, label and marker. To adjust geometry, edit the specification and render again.

Inspect `routing.connections` for the route of each link and `routing.issues` for unresolved collisions or missing endpoints. A constrained drawing may leave crossings. Bounds approximate text and glyphs with rectangles, and manual curves use sampled positions. Check the rendered preview at final size for actual font metrics, line crossings, contour contact, and the polarity of each tip.

## Chart JSON

Set `chart_type` to `bar`, `grouped_bar`, `stacked_bar`, `box`, `heatmap`, `line`, or `scatter`. `x_col`, `y_col`, optional `group_col` and `err_col` reference source columns. Use `x_label`, `y_label`, `x_unit`, `y_unit`, physical `width_mm` and `height_mm` and optional `panel_label`. Set `sheet` for Excel, `cmap` for heatmaps, `color_map` for exact group colors and `font_sans` for font fallbacks. Bar and line aggregation records means and supplied errors or sample SD. Box plots overlay observed rows and scatter displays raw numeric pairs. Missing cells are empty. The mapping records the source columns, category order, series and plotted aggregates. Use the input table to identify the underlying measurements.

For heatmaps the default SVG and PDF keep axis labels, ticks and text editable and sample the color field as an image. Use the mapping and source table to check the plotted rows and columns.

## SVG edit operations

Use `{"operations": [...]}` or a list of edits. Set `op` and optional `reason` on each record. Provide `target_id` for targeted text, style, attribute, geometry, and deletion operations. Use `update_text` with `new_text`, `replace_text` with `find`, `replace` and optional `regex`, `update_style` with `style` and `update_attr` with `attrs`. Add elements with `add_node`, `add_edge` or `add_annotation`. Set `new_relation_type` for `flip_edge_polarity`, `new_label` for `update_scale_bar`, `items` with `target_id` or `match_label` for `sync_legend`, `dx` and `dy` for `translate_element`, and `viewBox`, `width` or `height` for `update_viewbox`. `remove_element` uses `target_id`. Read the resulting log for per-operation status and before/after details.

The scale-bar edit updates its label. If a case separately calls for a change to its calibrated geometry, identify the corresponding original line and update the coordinate attributes using the source calibration.

## Compact comparisons from source columns

For stage or compartment panels use an embedded group with a table binding. A file path is absolute or relative to the specification. CSV, TSV, JSON record arrays and XLSX are supported. Set a sheet name for a specific Excel worksheet. The fields label, value and optional error name source columns. The optional where object selects rows by equality on every specified column. Source record numbers start at one after the header. Unique categories must be observed under the chosen conditions. The data map identifies each included record, the original file digest, selected cells, discarded record numbers, drawn bar endpoint and interval. Check that units and uncertainty definitions come from the material. Raw replicates require a justified summary or a companion plot. A fixed maximum that clips a measurement raises an error.

## Local edit safeguards

Use target_id for the exact text or tspan. A replacement within a single text run preserves its sibling styles. For changes spanning differently styled runs, address them separately. The optional protected_ids array locks named subtrees, ancestor attributes and local references. Each operation is provisional until reference and duplicate-ID checks pass. A failed operation is rolled back. The JSON log lists actual changed subtrees including containing groups. The original and output SHA-256 values identify the exact files.

For a single shaft, a polarity edit draws the new terminal locally, retaining its stroke unless specified and leaving shared definitions intact. Supported shafts are lines, polylines and absolute M/L/Q/C paths with a nonzero final tangent. The PyMuPDF fallback expands direct local marker-end references on supported shafts in an in-memory export copy only. Verify legend, text, transformations and color after editing. Complex stylesheets, relative paths, clip regions and external references may require another exporter or local changes with an explicit diff. Verify untouched areas in the exported preview.
