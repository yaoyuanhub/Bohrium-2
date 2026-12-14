---
name: source-grounded-apparatus-route
description: Create and revise editable scientific apparatus schematics and technical routes from documented components, flows, steps and dependencies. Use the included renderer for topology diagrams.
---

Read the actual case, task and materials. Check the required artifacts, filenames and original output contract first. Develop under /app/work and deliver under /app/output. Save confirmed evidence and a truthful partial result early if the contract allows it. The per-run limits are 900 seconds, 64 model requests and 16,384 tokens per response including reasoning. Reserve time to inspect exports and finish result.json.

For a new topology diagram, record each supported entity and relationship in the small JSON format in [README.md](README.md). Read primary sources and captions for scientific figures. For every arrow identify its upstream and downstream objects and a source locator. Use physical for a documented connection and association for a documented undirected association. Record unsupported wiring or causality as uncertainty. Preserve source step numbers in the labels and branch conditions in the relationship labels.

Run `python /skills/weekly-skill/figure.py /app/work/model.json /app/work/drawing`. It automatically positions nodes, routes connectors around boxes, renders previews and checks the exported SVG against the model. Give an attachment side only if the source or work order warrants it. Trace each edge on the actual previews and check the per-edge provenance and geometry in figure-audit.json. If the user requests a revision, keep both versions, change the supported node or edge and rerun. Record what changed and why.

For an apparatus whose physical arrangement matters, preserve that arrangement and actual component shapes in an editable native drawing. For edits to a supplied source, copy the original; change the specified objects in that copy. Inspect its IDs, transforms, styles, arrow markers and any protected objects. Compare actual endpoints and untouched objects before and after, and render the edited copy. For charts, use the supplied data, original units, missing values and reported uncertainty. Keep row or cell locators for the plotted values.

Deliver the editable source, requested real previews, provenance and changes under the work order's names. Open the PDF and PNG at the requested size. Inspect direction, branches, legends, numbering, glyphs and clipping. If a backend failed, keep usable source and record which export is missing. Write result.json with the exact case_id, original contract fields and verified artifact paths.
