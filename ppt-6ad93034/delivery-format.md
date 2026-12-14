# Checking and releasing a case result

Start with the actual case and write an early result before source processing.

```sh
python /skills/weekly-skill/delivery.py init /input/case.json /app/output
```

The command reads the case identifier and `output_contract`. It accepts JSON Schema object properties, a field-name list, direct field maps including nested objects, and `fields` or `required_fields` lists of descriptors keyed by `name`, `field`, `key` or `id`. Each field retains its case spelling and nesting. Descriptive prose supplies the field's meaning. Unobserved values start as null. Fill them from the actual work. For example, a typed integer calls for an observed count. Use the case's units and give the real file paths under the output directory. Existing results resume only for the same case. `init --refresh` preserves filled content, marks the run pending again and records the recheck in `delivery-audit.json`.

Write `/app/work/draft.json` with the case fields and values. JSON Schema uses its declared required properties, types and constraints, including optional properties and explicitly permitted empty values. Free-form field lists or maps require each named item. Explicit artifact fields such as `editable_pptx`, `preview_pdf` and `preview_pngs` refer to verified output paths, with every PNG listed once in page order. Consult the case for any further domain-specific constraint on language, timing, order, edit scope or file names. Retain paper and slide locators, notes, change reasons, versions and unresolved scientific uncertainty when called for. Save the actual per-page observations after opening the exported PNGs. The review has one ordered item per page. Use the final deck and PNG SHA-256 values.

```json
{
  "deck_sha256": "<actual PPTX SHA-256>",
  "pages": [
    {"page": 1, "checked": true, "png_sha256": "<actual first PNG SHA-256>", "issues": [], "observation": "<what you saw>"}
  ]
}
```

Keep observed layout or evidence defects in `issues` until corrected. A scientific limitation that the slide accurately discloses belongs in the result and source mapping. Render again after modifying the deck and review the new files.

```sh
python /skills/weekly-skill/delivery.py audit /input/case.json /app/output \
  --deck /app/output/refitted.pptx --render-report /app/output/previews/render-report.json \
  --audit-report /app/output/deck-audit.json --evidence-report /app/output/evidence-report.json \
  --draft /app/work/draft.json --review /app/work/page-review.json --plan /app/work/plan.json
```

The audit reopens the final PPTX, reads slide order and actual speaker notes, checks numeric slide bounds declared directly in the case, reads each upstream report and checks its deck hash, counts actual PDF pages and decodes every PNG. It compares file digests, ordinal file names and each review entry. Use the case's requested editable filename and the reports from that exact deck. Standalone page evidence reports must cover every page; use the supplied evidence checker to create them. A stale report, incomplete review, broken preview, unfilled contract field or wrong output path remains a named blocker.

Supply the actual plan to match the evidence report's plan hash. An explicit numeric speaking-time limit requires positive `seconds` on every page. The audit sums them, checks declared limits/exact durations and records the planned duration. Actual delivery speed still depends on the speaker.

Read both `result.json` and `delivery-audit.json`. The audit includes the result digest, independently observed deck/preview hashes and all blockers. Code 0 from `audit` means these checks passed. Code 1 indicates incomplete work or a failed artifact. Code 2 identifies a setup or contract problem. An incomplete run keeps usable artifacts and uses an allowed incomplete status where the contract provides one. Closed schemas retain their declared keys. If the schema cannot express the actual status, the audit records the conflict. Complete acceptance needs the Agent's scientific and visual review in addition to the file checks.

Bootstrap uses the Python standard library. The checker uses python-pptx, Pillow, and an available PDF reader (PyMuPDF, pypdf or PyPDF2). Installed jsonschema supports local JSON Schema constraints. A small built-in checker covers base types, arrays, objects, required keys, enum, const and additional properties. More advanced contracts require the full validator. A nonlocal schema reference is reported for manual validation. The tools make zero model requests.
