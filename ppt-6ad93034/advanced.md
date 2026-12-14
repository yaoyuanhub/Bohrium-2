# Advanced mode for custom contracts and unsupported page structures

Use this route only when the guided form cannot represent the assignment. Keep work in a distinct directory if switching modes. Retain the original case clock and set --seconds-left to actual remaining time.

Read task.md, case.json, material.json, artifacts/slide-workorder.json and environment/resources.yaml. Inspect the real template, starting deck, original paper pages and figures. Work in /app/work and deliver /app/output/presentation.pptx, a true rendered PDF, per-slide PNGs and the exact result.json contract. Retain useful partial files early. Budget 64 model requests, 900 seconds, 16384 tokens per response including reasoning. Scripts use zero model calls. Reserve time for export and page inspection. Run from /skills/weekly-skill.

```sh
python start.py /input /app/work /app/output --kind experiment
```

Choose review, theory or experiment. Read the index and template inventory. Check exact mode, total page count, language, audience, time, original preservation, master, sample decoration and footer requirements against the real inputs. Split the speaking time across all pages. Choose ONE route below.


## Retain or adapt the supplied deck

- For precise local edits preserve the original package. See [patch format](native-edit.md). Use `python native_edit.py inventory START.pptx work/inventory.json` then `python native_edit.py apply START.pptx work/patch.json out/presentation.pptx`. Operations can also be `{"op":"point","page":2,"shape_id":4,"series":"Mass (mg)","category":"Test","expect":2.5,"value":2.1,"reason":"corrected assay"}` or `{"op":"image","page":2,"shape_id":6,"file":"panel.png","expect_sha256":"ORIGINAL_IMAGE_BYTES_SHA256","reason":"updated panel"}`. Read series, categories and image bytes using python-pptx. Match image aspect. Stage each revision separately. A chart with shared storage, formulas, trend lines or error bars requires explicit native review.
- To change masters, compress, merge, split or duplicate pages use `python transfer.py START.pptx recipe.json TEMPLATE.pptx out/presentation.pptx`. Recipe has source_sha256 and slides in final order. Use `{"source_page":2,"layout_index":5}` to carry all non-title content, title and notes. Or compose a page with `{"title":"...","take":[{"page":2,"ids":[4],"boxes":{"4":[1,2,7,4]}},{"page":3,"ids":[6]}],"add":[{"text":"...","box":[8.5,2,3,2],"pt":20}],"notes":"...","change":"..."}`. Use actual top-level non-title IDs. Omit ids to take all, omit boxes to scale positions. Repeat a source entry on separate pages for splits. Empty take plus add makes a new page. Use rows instead of text inside an add block for a rectangular editable table. Check target layout and resize/rewrite each page for audience, preserve original meaning. Retain original and recipe, account for each dropped object and inspect grouped graphics, links, notes, styles and crops. Animated or unsupported objects require a native editor. Full rebuild via extract is lossy for complex charts and groups.

## New presentation or simple revision

Write a plan using [example.json](example.json) and [evidence-format.md](evidence-format.md). Give every page title, role, seconds, speaker notes, evidence, citations, a change reason and uncertainty when needed. Use a claim that survives reading the actual source. Identify the key comparison and teach the chart, then say what it cannot show. Keep detailed derivations in notes unless requested. A review should compare studies and differences in design. A proof should state assumptions, justify its step and exhibit the boundary. Keep original figure panels, legends, scales and uncertainty when redrawing would lose evidence. Avoid unexplained acronyms, crowded text, unsupported causal language or retyping chart values.

For JSON use a citation such as `{"id":"m","source":"S1","pointer":"/method"}`. Select a short exact quote for long passages. Use ~1 for / and ~0 for ~, zero-based arrays. For columns/rows or an array of objects choose a visual like `{"type":"bar","data":{"source":"S1","pointer":"/results","category":"Group","column":"Delay (s)","unit":"s"}}`. Also supports line and table. Select real labels and exact unqualified numbers. Include the metric and source in the caption or footer. Use title and body text in the requested language. Keep each formula on one line, with the sign attached to its number. Do not copy point values into the spec. For PDF, TXT and CSV use the page, line and row formats in the evidence guide.


Read work/outline.json if supplied. Its source candidates are suggestions. Decide which quotations actually support the claim, read original figures, edit order and timing, replace every blank and remove unused candidates. When comparing two directly comparable groups, add this page key next to the native chart. It replaces the title and creates an editable derivation from verified points. Use a single unit and an explicit basis.

```json
"compare":{"reference":"Control","target":"Test","operation":"difference","lang":"zh","labels":{"Control":"对照组","Test":"实验组"},"comparable":true,"basis":"Matched measurement settings","show_math":true}
```

Use difference, percent or ratio. Ratio and percent require a positive reference and ratio scale. Use lang en for English. Use kind table to compare table rows. Use show_math false to keep your own short qualitative body. Include {finding} or {calculation} in notes for automatic expansion. Inspect direction, alias translation and inference. No automated statistical significance claims.

```sh
python slides.py build /app/work/plan.json /app/output/presentation.pptx --template /input/artifacts/target-template.pptx --index /app/work/index.json
```

## Finish the current file

Use plan.resolved.json from build with --index. When checking edits, do not supply compare unless the existing slide already displays the exact computed claim. For native modifications use python prepare.py PLAN INDEX EXPANDED_PLAN to expand actual JSON selections without rebuilding native objects. Give the same visual.data declaration in original chart order as shown above. Make a final-order evidence plan with the actual titles, changes, notes, timing and citations, including unchanged pages. Keep chart bindings in that plan. For the public seven-field list, paths and page mapping derive from actual outputs. Supply real exceptions and extra fields in draft.json. For other contracts fill the exact original fields yourself. Verify every result path and edit history.
```sh
python workflow.py check /input/case.json /app/output --work /app/work --plan /app/work/plan.resolved.json --index /app/work/index.json --deck /app/output/presentation.pptx --draft /app/work/draft.json
```

This exports Office PDF and PNGs, and checks evidence, the workbook and the actual presentation. The first run awaits review. Read delivery-audit.json. Open every PNG and the PDF, verify fonts, text wrapping, title, order, page numbers, source interpretation, units, images and native objects against originals. Use [review format](delivery-format.md) and repeat check with --review /app/work/review.json --reuse-render. Re-render and inspect again after changes. Use --seconds-left N if the harness has less time. Record partial results honestly if material, interpretation, rendering or verification remains unresolved. Keep a reliable draft even if a checker cannot express a valid result.

Keep default template spacing on text-only pages. Native quantitative figures receive labels and axis checks. For crowded pages run `python composition.py PDF ORIGINAL_PLAN refit.json` to locate overlap, missing text and small type. Check the recommendations against the render. Shorten or rearrange the offending content and build the corrected plan to a new version. Refit adjusts only flagged pages. Preserve explicit layout_index when required. Use visual focus for one important category. Use value_labels false for dense charts.
