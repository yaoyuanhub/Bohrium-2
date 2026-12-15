# Bio-Pathway Figure • F local candidate

Follow SKILL.md for the new semantic entry and references/composition.md for options. The original Canvas, table, edit and export interfaces remain available. The fictional example in SKILL.md requires the matching facts in task.md and the actual case contract. The separate quantitative example uses the lower-level Canvas.

## Runtime

Use Python 3.11 with Pillow, NumPy, PyMuPDF, lxml and openpyxl for the full workflow. The preferred renderer is an installed Chromium browser via Playwright. Check scripts/_render_backends.py for the available offline fallbacks. Some PDF fallbacks rasterize. Native text, browser font availability, mxGraph geometry and PDF output require visual review. Do not install services or rely on network access during a case.

## Local practice

In a clean case directory create input and work. Put the example CSV in input/quant.csv, a one-line description in input/task.md and a case.json containing {"case_id":"practice","output_contract":["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]}. This disposable contract is for practice only. Keep the supplied contract in a real case.

Set the Python script import path and S to the actual scripts folder. Use the two shell commands in SKILL.md with input and output in place of /input and /app/output. Inspect the printed preview and result. Seal using the printed command from that same directory. Reuse only that case's work directory. Use an empty output directory for a fresh case.

## Boundaries

- A requirement tag links an obligation to visible objects. Check each instance and the unstructured work order. File/row or physical PDF page existence is a locator check.
- Binding supports UTF-8 CSV, TSV and XLSX with a known header depth, identity values and explicit units. Keep IDs as strings in source files. Excel display formatting or formula recalculation is outside scope. Use separate scales for separate meanings. A chart with an unsupported transformation needs explicit reasoning and manual review.
- Only one active illustration per invocation. Select a unique --role when several outputs share a format. Unfilled roles stay incomplete. Do not run writers concurrently. Replacement is recoverable on caught exceptions. It cannot enforce atomic visibility or survive every power interruption.
- Legacy numeric calls are unverified. The guarded edit interface supports changes to existing objects. It declines structural rewrites, implicit global updates and ambiguous targets. Verify native style inheritance and edit-sensitive endpoints visually.
- See LICENSE and REPRODUCTION_NOTICE.md for provenance. No public release URL is included.
