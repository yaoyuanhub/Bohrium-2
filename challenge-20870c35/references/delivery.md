# Reusable talk interface

Run with Python 3.10 or later. Build needs python-pptx and Pillow. PDF export accepts LibreOffice headless, Windows PowerPoint through pywin32, or a limited PyMuPDF and python-pptx exporter. Auto chooses LibreOffice if discovered, otherwise the limited Python path. PNG export uses Poppler when available, otherwise PyMuPDF. The limited renderer projects editable text, pictures and tables and records omissions or overflow. It cannot verify actual Office theme fidelity. The Skill installs no dependencies at runtime.

The exporter stages in the system temporary directory and publishes by atomic rename. On systems where the temporary directory and outputs use separate volumes, configure the process's temporary directory on the output volume before rendering.

## Files supplied by the case

`case.json` supplies `case_id`, `output_contract` and case-specific resources. Interpret the named `task.md`, research materials, starting deck when applicable and actual target template. Audit uses the original contract and fixed case count/time. The builder uses the supplied template package and its masters/layouts, replacing the slide list from the talk plan. When a case calls for an existing deck edit, inspect that deck and carry its required content and the explicit edit decisions into the plan. Keep the editable template and starting-deck provenance in the result.

## JSON inputs and working documents

- `source_inventory.json` has a `sources` list. An entry uses `source_id`, `path`, lowercase SHA-256, `role`, and any read limits.
- `evidence_ledger.json` has an `evidence` list. An entry uses `evidence_id`, `source_id`, `locator`, `excerpt`, `proposition`, `kind`, and `uncertainty`. Optional `key_numbers` entries use `number_id`, exact `display`, finite `value`, `unit`, `conditions`, and optional locator.
- `talk_plan.json` uses `case_id`, `constraints` with `audience`, `goal`, `slide_count` and `total_seconds`, and ordered `slides`. A slide uses `slide`, `kind`, `claim`, `story_role`, `evidence_ids`, `evidence_strength`, `planned_seconds`, `audience_reason`, `transition`, and optional `action_title`, `layout`, `bullets`, `speaker_notes`, `uncertainty`, `number_ids`, and `visual`. A visual can include `path`, `source_id`, `locator`, `evidence_id`, `pointer`, and `use`. The layout is a supplied template name or the precise `ppt/slideLayouts/slideLayoutN.xml` part. If no bullets are supplied, the builder uses source propositions. For an administrative page use a `title`, `claim: null`, `evidence_ids: []`, and `evidence_strength: not_applicable`.
- Plan `story_gaps` entries carry `role` and `reason`. Core roles are problem, gap, method, result, limitation, and conclusion. Additional supported roles are context, interpretation and other.
- Plan `decisions` entries use `candidate`, `decision` (included or excluded), `rationale`, `disposition`, and a list of `evidence_ids`. Every reused item has an inclusion; every unused item has an exclusion.
- `qa.json` has `questions` and `backup_slides`. Questions use `id`, `question`, `challenge_type`, `answer_points`, `sources`, `uncertainty`, `answerability` and `backup_slide`. Backups use `id`, `claim`, `sources`, `speaker_notes` and `uncertainty`. Each source contains `source_id` and `locator`, with optional exact `evidence_id`.

## Final files and review

Keep `presentation.pptx`, `presentation.pdf`, `previews/slide-NNN.png`, `result.json`, and the four canonical inputs listed above. The build adds `evidence_map.json`, `evidence_matrix.json`, `speaker_notes.md`, `editorial_decisions.md`, `qa.md`, `backup_slides.md`, `build_report.json` and `versions/change_log.jsonl`. Preserve `editorial_report.json`, `render_report.json`, and `audit_report.json`. On successive versions record `version`, `change`, `reason`, `files`, and `status` as an appended JSON object per line.

Page review is a JSON object with `slides`, an ordered array. Each record has `slide`, `status`, actual `observations`, and a `checks` object holding `claims_sources`, `notes`, `layout_text`, `images_fonts`, and `export_consistency`. Use pass, fail, unknown or not_applicable for checks. A status of pass requires all checks to pass or be inapplicable. The no-review path records unknown for uninspected checks. The audit verifies current final PPTX/PDF digests and does not accept an older review silently.

CLI exits are 0 for completion of the command, 1 for validation failure or a required review that is incomplete, and 2 for an invalid invocation or execution error. Render can produce valid files while review is pending. Inspect the receipts and report missing inputs or export tools without substituting blank deliverables.
