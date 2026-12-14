# Case outputs

In Harbor place the runtime files in `/app/output`. Read each case's declared paths and filenames. Editing may have its own original artifact. Never replace that original file with the edited copy unless the task explicitly names the same path.

1. Keep an SVG with native vector geometry and real text. The figure reports semantic layers, stable IDs, data-source attributes, physical dimensions and a provenance map.
2. Produce real PDF and PNG previews. Supply TIFF or EPS when the work order calls for them. Confirm bounds, resolution, text, background, contrast and available font coverage.
3. Preserve `provenance_map.json`, `data_mapping.json`, `change_log.json` and `multipanel_manifest.json` where the corresponding operations ran. The export audit lists renderer attempts and measured findings.
4. Use `build_result_json.py --case-json ... --editable-source ... --export-file ... --out ...`. Artifact flags can be repeated. Pass the sidecar files and set a factual `--summary`. Supply case-specific populated fields using `--extra-fields-json`. Missing files or keys are reported. The builder records the status you supply, checks the declared files on disk, computes hashes and lists missing contract fields. Inspect these results and the audit before reporting completion.

Provenance includes the exact case ID, source locations, data-to-legend results and applied changes. If a requisite artifact cannot be produced, retain the valid work and state the specific gap.

A missing declared artifact downgrades a completed status. If an audit fails, a required field lacks evidence or an edit is incomplete, set the case status to partial or failed as applicable and explain the gap in the uncertainties.
