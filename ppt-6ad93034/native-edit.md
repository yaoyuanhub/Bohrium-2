# Preserve objects when editing a starting presentation

Use this path for local revision or page reordering with the starting deck's design. Use `slides.py build` for a new deck or a different target master. Include the case's page map, paper evidence, previews, notes and final contract in either mode.

```sh
python /skills/weekly-skill/native_edit.py inventory /input/start.pptx /app/work/start.json
python /skills/weekly-skill/native_edit.py apply /input/start.pptx /app/work/edits.json /app/output/revision-1.pptx
```

Read the inventory before preparing edits. It follows the slide relationship sequence, even when slide filenames appear in a different order. The page number starts at 1. Shape IDs are native PowerPoint IDs, including shapes inside groups. Paragraph, table row and column indices start at 0. Existing notes with no text may appear as an array containing an empty string. For a deck with no notes the notes part is null.

Below is synthetic input. Substitute the actual SHA from the inventory, a target object's actual ID and the exact original paragraph. Resolve scientific values against the paper before applying edits.

```json
{
  "source_sha256": "<inventory source_sha256>",
  "ops": [
    {"op":"text","page":2,"shape_id":4,"paragraph":0,"expect":"Instrument readout","text":"Peak instrument readout","reason":"Name the reported quantity"},
    {"op":"cell","page":2,"shape_id":7,"row":1,"column":1,"paragraph":0,"expect":"18","text":"18 mV","reason":"Supply the unit from Table 1"},
    {"op":"notes","page":2,"paragraph":0,"expect":"","text":"Read the control first. Illustrative Table 1 supplies the units.","reason":"Add speaking cue and evidence"},
    {"op":"reorder","order":[1,3,2],"reason":"Introduce methods before the result"}
  ]
}
```

Each operation targets the original slide number, including operations following a reorder. Reorders must use all original pages exactly once. Repeated edits to the same paragraph use its current text as `expect`. Replace one paragraph at a time. To append a notes paragraph use its next index and an empty `expect`. If a page has no notes part, the editor creates it using python-pptx and the presentation's notes master. It creates a notes master when necessary.

Text edits preserve run formatting around the changed middle span and use the run at its insertion point for the new wording. Recheck mixed styles or hyperlinks within a replaced span. Fields, hard breaks and embedded objects within the selected paragraph require native editing. Use the origin for a merged table cell. Non-target shapes, charts, equations, media, slide animations, hidden slides, themes, slide relationships and non-target notes remain in their original package parts. After reordering, review visible page numbers, links, sections, custom shows and the speaking sequence against the requested story.

The source stays intact. Choose a fresh destination version. A stale hash, incorrect expected text, unusable notes master or unsupported operation causes a nonzero exit before publication. Inspect the error, the source and the requested edit, then revise the patch or record a partial outcome. After success, inspect `<target>.diff.json` for parent and child hashes, operation reasons and content, original-to-output page mapping and before/after hashes of every package member. To roll back, use the saved parent file bearing the recorded hash. Run the standard evidence, structural and rendered-page checks on the new PPTX.
