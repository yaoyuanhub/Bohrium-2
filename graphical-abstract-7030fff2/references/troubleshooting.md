# Diagnose local results

| Symptom | Evidence to read | Recovery |
|---|---|---|
| An input table or PDF is missing, unreadable, or has no measurement | Input probe, extraction warnings and original page | Record the missing field. Show only data traceable to a visible input. |
| Category or measured value disagrees with the figure | `data_legend_sync` and `value_mismatches` | Confirm the column and units before changing the chart or key. |
| Spatial entities or causality look ambiguous | Source evidence, locations, SVG entity and relation IDs | Use the correct compartment, port, relation marker, and uncertainty label. |
| Crowded labels or overlap | Validator warnings, layout report, SVG and PNG | Shorten on-figure wording or move evidence details into a caption. Use more canvas space, or put the complete quantitative chart into a companion panel. |
| Unexpected namespace or an unmatched editing target | SVG inventory and change log | Locate the stable ID in the original file. Retry only the failed edits and verify unchanged groups. |
| CJK glyphs, clipping or grayscale contrast look wrong | Font probe, rendered image, text audit and grayscale measures | Use an installed CJK family, enlarge or shorten long text, and reinforce color with labels or shape differences. |
| PDF, PNG, TIFF or EPS export fails | `export_backends` explains each attempted backend | Select an installed renderer, provide a PDF for EPS conversion, and preserve successful outputs with an explicit partial result. |
| Source content is readable but expected case fields are missing | `output_contract_check.missing_keys` | Populate evidenced case-specific values in an extra-fields file. Rebuild and inspect the content rather than substituting placeholder claims. |
