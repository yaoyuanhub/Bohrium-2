# Choosing and arranging source-bound charts

| Workorder evidence | Suitable encoding | Review |
|---|---|---|
| Discrete treatments or groups | Bars or grouped bars | Baseline, categorical order, series grouping and noncolor cues. A nonzero baseline requires explicit sourced justification. |
| Continuous values on both axes | Points | Exact source units and ranges, repeated coordinates and occlusion. |
| Ordered measurements | Points with connecting lines or supported area | Use the source ordering. Do not imply interpolation across unreported observations. |
| Row and column category pairs | Vector heatmap | Verify each cell and color scale. Label the scale and omit unsupported cells. |
| Reported uncertainty | Supplied symmetric magnitudes, asymmetric magnitudes or endpoints | Retain exactly the source definition. Compare caps, direction, interval bounds and sample size. |
| Multiple axes or chart panels | Distinct panels with explicit scales | Use consistent units and final-size type. Avoid inventing secondary relationships. |
| Distributions with source-defined summaries | Box or violin plots if the source supplies the needed summaries or distribution | Check which quartiles or density summaries are actually given. |
| Exhaustive categories with a known total | Stacked bars, including percent bars where appropriate | Preserve the denominator and account for the full total. |

Put titles and panel identifiers where they clarify the figure. Copy the scientific source's axis unit and multiplier literally. The data mapping records every encoded source value and the legend agrees with the series. Verify that a grouped-bar hatch is distinguishable without color. For heatmaps document the monotonic endpoints and pair display with an explicit color legend when the workorder requires it. For cramped labels, adjust layout or figure size before shrinking type. Long category and legend strings should still be legible at delivery scale.

Use the supplied chart, paper or dataset as the factual authority. Independently inspect uncertainty, sample counts, significance notation and layout at output size. Significance and statistical distribution summaries require supplied evidence. This engine does not select tests, estimate intervals or invent a missing source.

For a single panel, keep the plot, axes, legend, title and source note legible at placement size. When panel comparisons require small multiples, align ranges and category order and present shared units once per row or column where legibility permits it. Use a bounded inset for a local detail and label its scale. Keep the baseline visible for bars unless the task specifically requests and documents truncation. Confirm error direction, cap placement, and reported sample count. Add significance only with the supplied test and threshold. On an editable original, preserve the IDs and geometry outside the logged change scope and rebuild from the frozen ledger after sourced numeric changes.
