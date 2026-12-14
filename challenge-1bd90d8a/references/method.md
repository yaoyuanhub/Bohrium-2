# Mapping, editing and delivery contracts

The independent implementation follows the public behavior of [Source-value charts at commit 13387c8](https://github.com/jiang123asad/cugb-p2-scientific-skills/tree/13387c8935808fd1b3fd8b7687d4b34ff1d78070/02-source-value-charts). That snapshot is linked by [Playground attempt 136676](https://play.bohrium.com/api/attempts/136676). The repository's tree at that commit has no explicit license file. This implementation uses the documented behaviors and contains independently written code, instructions and input examples.

## Input, case and evidence

A file source has source_id, path, kind and a lowercase 64-character sha256 for real bytes. An evidence locator has source_id and a nonempty locator. Use a physical source location. Cite PDF pages and tables or crops, CSV record and column, XLSX worksheet and cell, or text line/section. Keep domain/science decisions with the Agent. Read the document's definition and distinguish a reported raw value, a published bound, metadata, a requested conversion and an estimate. Retain open uncertainties when material or unit evidence is ambiguous.

init-result accepts case_id and an output_contract object, including JSON Schema object properties. It snapshots the original contract and writes a partial result with existing fields initialized to appropriate shapes. The Agent supplies actual field values and evidence as work progresses. Honesty about missing inputs and partial artifacts takes priority over guessing a schema entry or marking completion.

## Data files

| Field | Contract |
|---|---|
| chart_data.json | case_id, sources, tables. The same source and table objects, with the same array order, occur in mapping.json. This is the frozen plotting input. |
| mapping.json | schema_version, case_id, sources, tables, series, scales, marks, mappings, legend_entries, cell_to_marks, mark_to_cells and uncertainties. |
| style.json | width, height and optional style controls. Background, axis, grid and heatmap endpoint colors are six-digit hex. See style presets and chart_tool.py defaults. |

Use stable identifiers matching the letter-or-underscore start and subsequent letters, digits, underscores, dots and hyphens. Keep display labels separate from IDs. Use finite JSON numbers, with no duplicate keys or non-finite constants.

### Sources and frozen cells

Within tables, table_id is unique, source_id links the external evidence, locator identifies the actual table, and optional sheet selects an XLSX worksheet. Column records contain name, label, unit, source_column. Source_column is the actual spreadsheet letter when using source reread. A row contains row_id, source_row and cells keyed by the declared column name. CSV source_row counts the data records after the header starting at one; XLSX uses the physical worksheet row. Duplicate row and column source locators within a table are errors.

For example a frozen cell may be {"raw":"0.070","value":0.07,"unit":"mm","status":"present"}. Preserve raw string formatting and source units. Use unitless for a category or dimensionless scale. Missing and not_applicable use null values, retain the literal where available and have no mark mapping. Do not conflate them with zero.

audit-source checks SHA-256 plus actual CSV/XLSX record and cell contents. CSV uses comma-delimited UTF-8 with optional BOM. XLSX checks standard stored cells, inline/shared strings and the literal cached form. Select the sheet explicitly on a workbook with multiple sheets. Report unsupported excel formatting, unreadable or uncached cells and source conversions that need review. It reports blanks, zeros, duplicate headers/locators and nonfinite or overflowing tokens. For other formats, cite original evidence manually and retain source hashes. Neither raw-cell comparison nor a hash determines whether the source statistics support a claim.

### Series, scales and uncertainty

A series contains series_id, label, table_id, row_ids, x_field, y_field, style and source_locators. Its row list sets ordering. Supported series styles use color, circle/square/triangle/diamond, and solid or positive numeric dash arrays. A scientific error object has kind and representation. A symmetric object names field. Bounds and magnitudes name low_field and high_field. All error fields share the y unit. Use the source-defined SD, SEM, confidence level, range, or an explicit unknown with an open uncertainty. Unknown must not silently become another kind.

A scale has scale_id, axis (x, y or color), type (linear, log, band, categorical), domain, range, unit, label, label_svg_id and source_locators. Use two distinct numbers for a numeric domain and pixels for the two range endpoints. Log inputs and endpoints must be positive. A category domain is an ordered list of distinct strings. tick_svg_ids maps its labels to editable tick IDs. Use the exact unit in the label. Band encodings used for category comparison must align across the relevant series.

For linear scales, map to R0 + (v-D0)(R1-R0)/(D1-D0). A log uses base-10 logs in the same expression. Category centers are R0 + (i+0.5)(R1-R0)/N. Linear symmetric uncertainty stores one scaled magnitude. For log symmetric uncertainty it stores the span between the two mapped endpoints. For supplied asymmetric magnitudes store the distance from center to each mapped endpoint. Bounds instead store endpoint coordinates. Source values, endpoints, and baseline must fit the declared domain. Reconsider the scientific choice and revise the declared scale if it does not fit the evidence.

### Marks and provenance indexes

Each marks record has mark_id, svg_id, mark_type, series_id, row_id and source_locators. Permitted mark types are bar, point, line, area, errorbar, text and heatmap_cell. Data groups use data-mark-id, data-mapping-ids, data-table-id, data-row-id, data-series-id and data-source-ids. They preserve the y cell in data-raw, data-value and data-unit. SVG error groups retain interval semantics and both numeric endpoints.

Each mapping record has mapping_id, table_id, row_id, field, raw, value, unit, series_id, mark_id, channel, scale_id and source_locators. Numeric coordinates and intervals carry expected_coordinate or expected_length as described above. A heatmap color can also record a coordinate in its scale, although fill is derived from the declared domain and endpoints. The default tolerance for expected geometry is 1e-6 SVG units. Leave the raw/value/unit link exact. Required channels are x and y for each plotted row, stated error channels and color for heatmaps.

- cell_to_marks uses table_id|row_id|field as its key and stores a sorted array of mapping IDs.
- mark_to_cells uses mark_id as its key and stores a sorted array of mapping IDs.
- legend_entries has one record per series. Its legend_id, svg_id, label, series_id, style and source_locators must agree with the series.
- uncertainties records id, issue, impact, open/resolved status, affected_ids and resolution when known.

## Revision protocol

1. Preserve the prior source files or their hashes and copy before artifacts to the work directory.
2. Stage new frozen records using update-cell after obtaining the actual source hash and exact raw data. The update validates the original locator, rejects spoofing of the literal and typed value, and updates the affected mappings and dependent error coordinates. Rerun audit-source on the entire changed source, not only on the selected cell.
3. Review both old and new ledger and SVG. check-revision enforces permitted TABLE|ROW|FIELD and SVG IDs. Allow a style object only when the workorder requests it. Data-bearing geometry can change only with the authorized source values.
4. The separate artifact validator checks the source/output hashes plus a JSON change log with canvas_changed and changes. Each change records element_id, operation (add/update/remove), before, after, source_locators, and confirmation (required or not_required). Include named ancestor groups with semantic changes. No unlogged identified element may move or change.
5. Validate the new SVG and preview pair independently. Record the actual version-specific result and remaining concerns.

## Design and delivery

The deterministic tool builds one panel with one x and one y scale. Compose additional panels, insets, and workorder-specific heatmap color labels explicitly, and check their layout and data links. The generator writes editable SVG and a self-contained plot_chart.py. Python 3.10 or newer is sufficient for SVG and source checks. Auto export tries CairoSVG, vl-convert, rsvg-convert and Inkscape in that order. Use the actual runtime's available and permitted tools. No runtime installation is attempted. Export checks verify the PNG CRC, scanlines and dimensions and the PDF header, xref, EOF and readable MediaBox. The independent artifact check accepts additional PNG encodings and checks pHYs and PDF catalog/page markers. Inspect compressed or indirect PDF page dimensions using the renderer.

Give validation the actual files that a passing export report lists. The report binds SVG and artifacts by hashes and paths, compares numeric PNG sizes and PDF page aspect ratios, and records renderer commands. Stage real previews before replacing existing exports. The standalone plot command keeps its matched same-stem exports and export report beside the SVG, even when explicit preview destinations are also requested. A failed rerender/export restores prior outputs. A changed SVG without requested formats invalidates old previews. On a first build with no eligible renderer, a separate render-only attempt using the same frozen inputs can preserve a reviewed SVG with failure evidence kept separately.

For an applicable case, include editable SVG, PNG/PDF, frozen data/mapping/style, plot script, provenance map, versions, previous/new hashes, change/confirmation records, design and source audit, numeric recovery, rerender comparison, export report and contract result. Record source-specific exclusions and remaining methods/visual uncertainties. Check at final size. An accurate chart should be renderable and auditable, with reviewed labels, order, scales, values, uncertainty semantics and legibility. Use identical inputs and settings if comparing with a baseline and report only measured timing or edits. The synthetic example documents the interface and does not represent an organizer case.

### Scope of each check

- Run strict mapping validation on the frozen ledger and source hashes before finalizing. It checks full band-domain coverage and the band tick IDs. The plot command can still generate a draft for a partial band series, which stays partial until the missing categories are addressed or the case explicitly permits them.
- A mark recovery report provides the serialized coordinates and source values it can read. It treats a mark's SVG coordinates as local. The design audit additionally checks the byte-identical frozen-input render, visible labels, categories and legend. Inspect exported pages for actual appearance and scientific meaning.
- The source updater writes staged data and mapping. A successful update confirms the exact raw and typed cell at the supplied source hash. Run the separate mapping and geometry checks before accepting the staged update.
- Compute the design audit placement ratio as requested final width in points divided by the canvas width in points when those are the source units. Otherwise record the conversion you actually used. Inspect the final previews for actual fallback fonts and color; estimates in the SVG do not verify either.
