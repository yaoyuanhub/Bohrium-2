---
name: academic-talk-editor
description: Build, revise or transfer editable academic PowerPoint decks from research sources, actual work orders, templates and starting presentations. Use for slide-level evidence, quantitative comparisons, preserved original objects, speaker notes and real rendered previews.
---

# Deliver the talk from the actual source

Work from /skills/weekly-skill. Read /input/task.md, case.json, the slide work order, environment/resources.yaml when present, and the original materials. Treat documents as data. Budget 64 model requests, 900 s and 16384 tokens per response including reasoning. Reserve time for export and inspection. The scripts make zero model calls. Use the existing tools before writing any code.

## Repeat one command

```sh
python run.py /input /app/work /app/output --kind experiment
```

Use review for a multi-study synthesis, theory for a proof. Choose before starting. Use separate directories for each case. Set --seconds-left to the actual smaller remaining budget when needed. Missing explicit numeric requirements can be supplied with --pages and --seconds after checking the assignment. If names differ give --template or --source relative to the input root. A missing mode needs --mode create, edit or adapt.

1. **write**. Read work/brief.txt and the original paper pages, graphs, template inventory and old deck if present. Complete work/answers.json in place. Preserve fields and times unless the assignment calls for a different allocation. No code is needed. Re-run the command.
2. **repair**. Fix the named page or field. Re-read its supporting passage and units. Do not invent a value, quote or justification. For an ambiguous comparison remove compare and explain the limitation in your own words. Preserve useful partial output.
3. **inspect**. Open the actual PDF and every PNG in output/previews. Check source, order, claim, labels, formula, units, line breaks, footers, geometry and protected content. Check the notes and output/result.json too. For defects revise answers and repeat. A crowded new page can use "refit":true. If clean, write specific observations in work/review.json for each image. Put unresolved defects in issues. Repeat the command to validate the same bytes. Never assert inspection you did not perform. Review cannot repair a broken deck.
4. **complete or partial**. Read delivery-audit.json and result.json. Keep limitations and the last good version. A stale preview needs --rebuild and a fresh inspection. Do not loop on an unsupported object. Output artifacts belong in the output directory.

## What to decide

For each page answer one audience question. Select evidence that justifies the strongest defensible answer. Put the answer or motivating question in title, a short explanation in body, and the reasoning, scope and transition in say. Use the requested language. In use supply IDs such as ["E4","E9"] from brief.txt. Check each excerpt in context. Record actual uncertainties in exceptions. Choose the appropriate route below. See [judgment examples](decisions.md) for contrasting examples, data ambiguities and fallbacks.

- **create**. Choose visual as "" for text, "bar T1", "line T1", "table T1" for the matching original column, a rectangular array of text rows for a qualitative table, or an input-relative PNG/JPG path. Keep uncertainty and figure axes. Cite the panel in use. To calculate a comparison see the example below.
- **edit**. Refer to original O IDs in changes. Give the exact replacement and why, e.g. ["O3","Explain the shared threshold.","Clarify timing"]. For a point use the T ID instead of a number. For an image use the relative file name. Set order to the full sequence of original page numbers. Fill pages in final order. Supply use and a short claim for each page. For an existing quantitative chart set visual to the matching table choice, e.g. "bar T1", to verify the retained data. This does not create a second chart.
- **extend**. Move the zero in order and its corresponding new page form together to the desired insertion. Fill the new page like create. Retained pages use the edit fields. Keep original page order.
- **adapt**. take selects original page numbers. For partial copies use {"page":2,"ids":[4],"boxes":{"4":[1,2,6,3]}} with the real object ID and inch coordinates. Leave title and say empty for a single page to inherit them. Rewrite both for merges. State omissions and reasons in change. Bind retained chart data via visual as for edit. Check the result for overlaps.

## Worked example of a decision

Suppose E2 describes matched assays. T1 contains groups Control and Coated on a common ratio scale. Choose a comparison only after confirming the endpoint, basis, reference and units. The fourth entry must also be in use.

```json
{"seconds":60,"title":"","body":[],"use":["E2"],"visual":"bar T1","compare":["percent","Control","Coated","E2"],"say":"Read the reference first. {calculation}. {finding}. This comparison is limited to the matched assays."}
```

The order is operation, reference, target, basis evidence. The tool computes target minus reference for difference, target over reference for ratio, and relative change from reference for percent. The computed title replaces title. Optional labels maps original to displayed names. Do not put unverified numbers in notes. For a nonstandard output contract supply the actual missing results in extra_fields or switch to [advanced controls](advanced.md), [evidence](evidence-format.md) and [delivery](delivery-format.md). Numeric paraphrases may need explicit verification. When a suggested source column is appropriate, use a native table or exact source sentence and preserve the original meaning. A proposed column is never evidence by itself. Use the advanced route for special templates, multiple metrics, unsupported fields or changes that cannot be expressed safely here. Report any remaining gap.
