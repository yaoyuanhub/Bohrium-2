# Quantitative entity drawings

Add an encodings list to an ordinary graph specification. Each target maps an existing node ID to a category in an actual table. Paths below a spec are relative to that spec. Preserve the entity shape and use the internal quantitative mark only for the measurement. For a dense comparison with uncertainty intervals use the embedded bars or a separate chart. No table is necessary for a purely qualitative diagram.

~~~json
{"encodings":[{"id":"loss","channel":"length","title":"Heat loss","unit":"W",
 "table":{"file":"sample_results_data.csv","label":"configuration","value":"loss_w","error":"sd_w"},
 "targets":{"heat":"Layered panel"},"domain":[0,60]}]}
~~~

The table accepts sheet and where filters. Provide unit_column at the encoding level if units are a column. Otherwise verify the unit in the source manually. Declare the uncertainty definition in the caption or an annotation. Instead of table use "from_bars":"heat_bars" to reuse a raw table already shown in embedded_bars. See the [working example](../examples/minimal_ga_example/bound.json).

Choose length for direct comparisons, area for nonnegative size, color for an ordered blue scale or brightness for a light to dark scale. The area of a circle is proportional to its value. Length includes zero and supports both signs. Each key displays three reference values on the same scale. Omit domain for the selected range unless data are constant or need a fixed reference. A clipped scale, mismatched unit column, duplicate category or unknown node stops rendering. Use a wider node and automatic height for longer units. Prefer signed differences in separate zero-centered bars if the mechanism already has a dense legend.

## Figure jobs

For a chart companion, set where in the chart specification itself, for instance {"where":{"phase":"final"}}. Use the original file. Its mapping gives the SHA-256, selected, excluded and incomplete record numbers (one-based without the header) and the actual observations behind the plotted points. Confirm the treatment, original units, axis range, replicates and uncertainty definition. Assign colors deliberately where a category itself denotes a color.

From the Skill root, try the example with the supplied case.

~~~bash
D=examples/minimal_ga_example
python3 scripts/produce.py --spec "$D/bound.json" --case "$D/case.json" --outdir /tmp/ga-example
python3 scripts/validate_ga.py --spec "$D/bound.json" --check-svg /tmp/ga-example/figure.svg
~~~

The check compares named marks, labels and keys against a fresh source-bound rendering. Inspect final previews for clipping, correct visual emphasis, relation directions and experimental meaning. The numeric check does not interpret freehand edits.

When several drawings are requested give --jobs /app/work/jobs.json instead of --spec. Paths below are relative to the job file. Supply actual names without extensions, using letters, digits, hyphens or underscores. Each row produces its own SVG/PDF/PNG, checks and applicable provenance, data mapping or changes. Use the lower-level commands when custom filenames, extra exports or other chart operations are needed.

~~~json
{"figures":[{"name":"summary","spec":"ga.json"},
            {"name":"response","data":"/input/measurements.csv","chart":"chart.json"},
            {"name":"key","input_svg":"/input/original.svg","ops":"edits.json"}],
 "fields":{"summary":"State the supported main finding and its scope here."}}
~~~

Use fields or --fields path.json for any required semantic fields and evidence determined by reading the material. Match original field names and types. Verify the final contract manually, especially nested structures. Edit source artwork only via input_svg plus ops. Use a clean output directory per case. Failed jobs return a nonzero exit and issues, with available files under figures. Inspect the relevant reports, correct and rerun. The aggregator only lists current-run artifacts. Extra formats and custom handoff fields remain under your control.
