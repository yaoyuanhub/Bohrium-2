---
name: whole-deck-template-refit
description: Build or revise an editable academic PowerPoint from the supplied paper, data, template and starting deck, with source-bound figures, speaker notes and checked Office renders.
---

Read the actual task, `/input/case.json`, `environment/resources.yaml`, paper, template and starting deck. Write down the exact language, audience, duration, slide count, editing scope and output contract. Keep intermediates in `/app/work` and the current usable deliverables in `/app/output`. The shell examples below use the installed Skill directory as the working directory.

```sh
cd /skills/weekly-skill
python workflow.py begin /input/case.json /app/output --work /app/work
python evidence.py index /app/work/index.json /input/PAPER.pdf
python slides.py inspect /input/TEMPLATE.pptx /app/work/template.json
```

Substitute the actual paths. Pass any supplied text or CSV/TSV alongside the paper to the index command. Use a keyword search to locate candidates, then read the original physical page, figure, section or row. Scan-only figures can be placed from a recorded crop of the original PDF. Retain panels, scale bars, legend, uncertainty, units and attribution. Use the original image if only the picture is available. Review a rendered sample template page as well as the master inventory; sample-slide decorations can exist outside its layout.

**Choose from the actual editing request.**

- Create or change to a different target master. Use `slides.py extract START.pptx /app/work/plan.json` when a starting file exists. Inspect the source pages and extracted warnings. Account for every original page, notes and complex object. Map to the target layouts, keep required sample-page artwork with a native editor if necessary, then run `python slides.py build /app/work/plan.json /app/output/talk.pptx --template TEMPLATE.pptx`. Read the build report. Where a template slot has no resolvable rectangle, use another valid slot and inspect the result.
- Edit a few objects or change the order while retaining the original design. Run `native_edit.py inventory`, record exact original text/shape IDs and the input digest, then apply the reviewed edits to a new PPTX version with `native_edit.py apply`. This preserves untargeted native components. Recheck notes, numbers, references, animations, diagram connections and the page order in the resulting file. For another round use the saved candidate as the next parent and retain the diff. For evidence checking prepare a plan in **final presentation order**, including untouched pages. [Native edit format](native-edit.md)

**Plan what the audience should learn.** Fit the talk to the specified number of pages and time. For a new talk, introduce the question, explain the comparison/method, show the evidence, and close with limits and the takeaway. Preserve the original narrative in an adaptation unless the user requests a change. Give each page a purpose, a title supported by the paper, a small number of legible elements, a concise source locator and speaking notes explaining the finding, its boundaries and the next page. Allocate seconds across the whole deck. Keep control groups, signs, significant figures, symbols and uncertainty faithful to the scientific material.

**Bind each page to its sources.** Put readable locators in `evidence` for notes, precise short quotations and physical page/line/row locators in `citations`, and a `bindings` entry per native chart point or numeric table cell. Multiple source passages can support one page. If evidence is ambiguous, retain the original figure or qualify the claim. A returned quote match verifies the source location. Read the actual source to judge interpretation and causal language. [Plan and dependencies](README.md) · [Evidence format with examples](evidence-format.md)

**Deliver early and check the actual file.** Fill a draft of the original case's result JSON, including the input's exact `case_id` and required nested fields. Use real paths, page/source/style mapping, changes and outstanding uncertainties; keep statements about completion consistent with the audit. Run the batch command below. It writes the evidence report and structural audit, exports real Office PDF/PNG previews, and returns a partial status pending page review. Open the PDF and **every PNG**. Compare slide content, units and native objects to the sources; examine reading order, font legibility, crowded text, cropped images, missing glyphs, footer, page numbers and speaker notes. Inspect warnings and ensure the usable PPTX remains in output on failure.

```sh
python workflow.py check /input/case.json /app/output --work /app/work --index /app/work/index.json --plan /app/work/plan.json --deck /app/output/talk.pptx --draft /app/work/result-draft.json
python workflow.py check /input/case.json /app/output --work /app/work --index /app/work/index.json --plan /app/work/plan.json --deck /app/output/talk.pptx --draft /app/work/result-draft.json --review /app/work/review.json --reuse-render
```

Create `review.json` after inspecting every page, using the current deck and individual PNG digests. Correct a demonstrated defect, rebuild **and export anew** after changing the deck, and review the new evidence. Read `delivery-audit.json` and the actual `result.json` before finishing. Record the precise missing resource or unresolved scientific judgment for any partial delivery. [Delivery contract and review format](delivery-format.md)

The case limit is 64 model requests, 900 seconds, and 16,384 tokens per response including reasoning. The scripts use zero model requests. Batch evidence retrieval and page checks. Start the clock at case entry, save an editable draft before polishing, and reserve time for one render, inspection and the final audit. If the harness has less time left than the recorded clock, pass `--seconds-left N` with its smaller remaining allowance. Use installed dependencies.
