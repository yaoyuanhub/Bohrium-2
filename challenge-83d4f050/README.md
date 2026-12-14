# Bio-Pathway Figure Skill (v5.4.1, local revision R3-A)

A reusable agent skill for constructing and surgically editing publication-grade biological pathway diagrams, quantitative composites, and editable vector outputs from papers, tables, third-party SVGs, and `.drawio` XML files.

## What's New in `v5.4`

- **Geometric compartment auto-inference & provenance verification:** Omitting `compartment=` automatically infers the enclosing organelle, cell, compartment, or membrane; entity and edge `source_ref` provenance (or `Canvas(..., default_source_ref=...)`) is tracked and verified against CSV/PDF inputs.
- **4-channel quantitative encoding:** Orthogonal data mapping across zero-centered `RdBu_r` color (`log2fc`), node size / edge stroke width (`weight`), statistical significance badges (`significance`), and explicit `NA` diagonal hatch (`is_na=True`).
- **Standalone `.drawio` vector preview & true `.drawio` diff:** Standalone `.drawio` diagrams auto-render vector SVG->PNG/PDF previews via `audit_export.py`, while `--edited-drawio` (or auto-detected edited `.drawio` in `/app/output/`) emits exact cell-level `diff_source_proof`.
- **`resources.yaml` awareness:** Multi-format `intake.py` incorporates `resources.yaml` metadata alongside `case.json`, `task.md`, `figure-workorder.json`, 15-30p PDFs, and multi-tab merged-header `.xlsx` workbooks.
- **Non-blocking `--mode final` & persisted `--status partial`:** `<1s` fast-seal (`SEAL_CMD`) locks outputs cleanly without stalling on advisory warnings, preserves `--status partial` across checkpoint/polish/final runs, and emits explicit `[FINAL_LOCKED_STOP_NOW]` stop signals.

## Purpose

- **Source-grounded honesty:** Every entity, PTM, compartment, polarity, and value comes from `/input/`. Contradictions and missing auxiliary tables are disclosed on canvas and in `exceptions`; corrupt or absent primary inputs exit cleanly as `blocked`.
- **Compact Python layouts:** Short builder scripts (~80-160 lines) compose compartments, bilayers, cells, organelles, metabolic rings (`add_cycle_nodes` + `place_ring_enzymes`), domain bars, evenly spaced rows/columns (`distribute_row`/`distribute_col`), and embedded `matplotlib` plots without fragile raw SVG XML strings.
- **Orthogonal visual grammar:** Polarity, directness, and PTM/LOF overlays occupy separate channels; enzymes catalyze substrate-to-product conversion midpoints, and cofactors couple via tangent arcs (including 1-sided half-arcs).
- **Source-preserving edits:** Existing `.svg` and `.drawio` diagrams are patched in place, keeping untouched IDs, coordinates, XML comments, namespaces, CDATA/Illustrator CSS, affine transforms, and styles intact.

## Architecture

```text
bio-pathway-figure/
├── SKILL.md                           # Agent workflow & inline v5.4 API quick-card
├── README.md                          # Overview, setup, CLI reference & self-check
├── GITHUB_URL.txt                     # Canonical repository URL
├── scripts/
│   ├── intake.py                      # PDF (text/pages/OCR), CSV/XLSX, DOCX/PPTX, resources.yaml, SVG, draw.io
│   ├── bio_canvas.py                  # Explicit 2D biological SVG canvas, auto-compartments & 4-channel encoding
│   ├── _svg_edit.py                   # Surgical SVG & draw.io XML editor + diff log
│   ├── _render_backends.py            # 5-tier SVG->PNG/PDF renderer cascade + Tier-6 partial
│   └── audit_export.py                # Build, audit, .drawio vector preview, render cascade & atomic seal
├── references/
│   ├── palettes_and_motifs.json       # Okabe-Ito tokens, 9-stop RdBu_r, font stacks
│   ├── bio_visual_grammar.md          # Visual grammar & species nomenclature
│   └── layout_recipes.md              # 6 runnable Python recipes across topologies
└── examples/
    ├── create_and_quant_example.md    # Synthetic create + quantitative walkthrough
    └── edit_and_partial_example.md    # Synthetic edit, partial & blocked walkthrough
```

Walkthroughs: see [examples/create_and_quant_example.md](examples/create_and_quant_example.md) (create + `log2FC`/`NA` mapping + `source_ref` provenance) and [examples/edit_and_partial_example.md](examples/edit_and_partial_example.md) (surgical `.svg`/`.drawio` edit, honest `partial`, and `blocked`).

## Installation & Dependencies

- **Default skill path:** `/skills/weekly-skill` inside standard containers (or your local skill root / `Base dir` from `<skill_resources>` when running locally).
- **Python:** 3.10+
- **Recommended packages:** `lxml`, `Pillow`, `matplotlib`, `numpy`, `openpyxl`, `PyMuPDF` (`fitz`).
- **Stdlib / lightweight fallbacks:** Core ingestion and editing degrade gracefully when optional packages are absent:
  - `lxml` -> Python stdlib `xml.etree.ElementTree` (with SVG namespace preservation in `_svg_edit.py` and `intake.py`).
  - `openpyxl` -> `pandas` -> built-in stdlib `zipfile` + XML `.xlsx` reader (`stdlib_zip_xml`) in `intake.py`.
  - `fitz` (`PyMuPDF`) -> `pdfplumber` -> `pypdf`/`PyPDF2` -> Poppler CLI (`pdftotext`, `pdftoppm`, `pdfinfo`).
- **Optional OCR:** `pytesseract` + system `tesseract` (for scanned PDF pages).
- **Render cascade:** Playwright Chromium (preferred for SVG/CSS/CJK parity), falling back automatically to headless browser CLI, Inkscape, `rsvg-convert`, or CairoSVG (or clean `partial` status if no rasterizer is installed).
- **Fonts:** Standard sans-serif (`Liberation Sans`, `Arial`, `DejaVu Sans`) plus a CJK font (`Noto Sans CJK SC`, `WenQuanYi Zen Hei`, `Microsoft YaHei`, or `SimHei`) for bilingual exports.

```bash
pip install lxml pillow matplotlib numpy openpyxl pymupdf pytesseract playwright
python -m playwright install chromium
```

## Self-Check / Verification

Run this 3-line check from the skill root (e.g., `/skills/weekly-skill` or local checkout) to verify intake, provenance-tagged vector synthesis, audit, and export end-to-end:

```bash
mkdir -p /tmp/bio_check/in /tmp/bio_check/out && printf "entity,log2FC\nKinase-K,2.1\nRegulator-N,NA\n" > /tmp/bio_check/in/quant.csv
python -B scripts/intake.py --input-dir /tmp/bio_check/in --out /tmp/bio_check/work/intake_summary.json
python -B -c "import sys; sys.path.insert(0,'scripts'); import bio_canvas as bc; c=bc.Canvas(title='Self-Check',default_source_ref='quant.csv'); c.add_node('a','Kinase-K',300,260,kind='kinase',log2fc=2.1,source_ref='quant.csv'); c.add_node('b','Regulator-N',580,260,is_na=True,source_ref='quant.csv'); c.add_edge('a','b',source_ref='quant.csv'); c.add_auto_legend(); c.save('/tmp/bio_check/work/fig.svg','/tmp/bio_check/work/manifest.json')" && python -B scripts/audit_export.py --mode final --svg /tmp/bio_check/work/fig.svg --manifest /tmp/bio_check/work/manifest.json --intake /tmp/bio_check/work/intake_summary.json --work /tmp/bio_check/work --out-dir /tmp/bio_check/out --preview-checked
```

Expected outputs: exit code `0`, stdout ending in `[VERIFIED_OUTPUTS]` + `[FINAL_LOCKED_STOP_NOW]`, and `/tmp/bio_check/out/` containing `fig.svg`, `fig.png`, `fig.pdf` (when a Tier 1-5 renderer is available; otherwise honest `status: "partial"`), `edit_record.json`, and `result.json` with `defect_score: 0`.

## Quickstart

Commands below use the standard container path `/skills/weekly-skill/scripts` (substitute `<SKILL_DIR>/scripts` locally):

```bash
# 1. Scan source inputs & render key PDF pages
python -B /skills/weekly-skill/scripts/intake.py --input-dir /input --out work/intake_summary.json --render-pages-dir work/pdf_pages

# 2. Build, audit & export checkpoint (+ work/preview_inspect.png)
python -B /skills/weekly-skill/scripts/audit_export.py --mode checkpoint --run-script work/build_figure.py \
  --svg work/fig.svg --manifest work/manifest.json --intake work/intake_summary.json --out-dir /app/output

# 3. Inspect work/preview_inspect.png once; optionally run POLISH_CMD/REPAIR_CMD (--mode fast), then copy-paste SEAL_CMD (<1s)
python -B /skills/weekly-skill/scripts/audit_export.py --mode final --svg /app/output/fig.svg \
  --manifest work/manifest.json --intake work/intake_summary.json --out-dir /app/output --preview-checked

# 4. Stop cleanly on corrupt/missing primary inputs
python -B /skills/weekly-skill/scripts/audit_export.py --mode blocked --intake work/intake_summary.json --out-dir /app/output
```

## CLI Flags & Exit Codes

- **`intake.py`:** `--input-dir PATH` (required), `--out PATH` (required), optional `--render-pages-dir PATH`, `--max-pages N` (default `8`), `--ocr PAGES` (comma-separated 1-based page list), `--time-budget SEC` (default `28`). Exit code `0` on completion (corrupt/missing inputs and `resources.yaml` hints are reported in `intake_summary.json` and stdout).
- **`audit_export.py`:**
  - Core: `--mode {checkpoint,fast,final,blocked}` (required), `--svg PATH`, `--work PATH` (default `work`), `--out-dir PATH` (default `/app/output`), `--run-script PATH`, `--stem NAME`, `--manifest PATH`, `--intake PATH`, `--diff-source PATH`, `--edited-drawio PATH`, `--edit-log PATH`.
  - Contract & provenance: `--case-json PATH`, `--case-id ID`, `--status {complete,partial,blocked}`, `--extra-json PATH_OR_JSON`, repeatable `--exception TEXT`, `--uncertainty TEXT`, `--confirm-item TEXT`, `--decision TEXT`.
  - Iteration & preview: `--max-attempts N` (default `2`), `--preview`, `--preview-checked`.
  - Exit codes: `0` = completed/sealed (including clean `--mode blocked` emission); `2` = missing `--svg` or `--run-script` file; non-zero = propagated exit code when `--run-script` fails.

## Output Contract

- **Editable source:** Primary `.svg` (and `.drawio` for draw.io edits) with named `<g>` layers and real selectable `<text>`.
- **Exports:** 300 DPI `.png`, 1-page vector `.pdf` (selectable text; also auto-rendered for standalone `.drawio`), and `work/preview_inspect.png`.
- **`edit_record.json`:** Design decisions, XML/cell-level diffs (`diff_source_proof`), conserved vs. modified IDs.
- **`result.json`:** Root keys strictly matching `case.json` `output_contract` (`case_id`, `status`, `editable_source`, `export_artifact`, `content_map`, `compliance_checks`, `exceptions`). Status is `complete`, `partial` (missing auxiliary source, unresolved conflict, or fallback renderer — persisted across fast-seal), or `blocked` (primary sources missing/corrupt; zero fabricated figures).

## 6-Topology Real-Paper Recipe Matrix

See [references/layout_recipes.md](references/layout_recipes.md) for runnable Python templates across common biological figure topologies:

| # | Topology | Primary Primitives | Typical Use Case |
| --- | --- | --- | --- |
| 1 | [Multi-Compartment Cascade](references/layout_recipes.md#1-multi-compartment-cascade) | `add_compartment`, `add_membrane`, `add_organelle`, `add_receptor`, `add_catalysis_to_edge`, `add_cofactor_arc` | Transmembrane signaling coupled to cytosolic/organelle enzymatic steps and nuclear transcription |
| 2 | [Cyclic Metabolic Ring](references/layout_recipes.md#2-cyclic-metabolic-ring-add_cycle_nodes--place_ring_enzymes) | `add_cycle_nodes`, `place_ring_enzymes`, `add_cofactor_arc` | Closed biochemical cycles with radially placed enzymes, cofactors, and allosteric inputs |
| 3 | [Dual-State Aligned Multi-Cell Comparison](references/layout_recipes.md#3-dual-state-aligned-multi-cell-comparison) | `layout_grid`, `add_panel`, `add_cell`, `add_receptor(orientation="v")` | Baseline vs. perturbation/blockade across interacting sender and effector cells |
| 4 | [Multi-Panel Quantitative Composite (`A/B/C/D`)](references/layout_recipes.md#4-4-panel-abcd-composite-domain-bar--matplotlib--callout) | `add_domain_bar`, `add_diverging_bar_panel`, `add_matplotlib_panel`, `add_conflict_callout` | Domain architecture bars, regulatory motifs, enrichment bars, dose-response plots, and conflict notes |
| 5 | [Surgical `.svg` & `.drawio` Edit](references/layout_recipes.md#5-surgical-svg--drawio-edit) | `_svg_edit.load_svg`, `set_text`, `set_edge_marker`, `add_ptm_badge`, `edit_drawio` | Source-preserving text, edge polarity, CSS/matrix style, and PTM badge patches with XML/cell diffs |
| 6 | [Source-Data Grouped Assay Chart](references/layout_recipes.md#6-real-source-data-csv--xlsx-grouped-bar-chart) | `work/intake/tables/*.json` / `csv.DictReader`, `matplotlib` (`figsize=(ew/96, eh/96)`), `add_matplotlib_panel` | English or bilingual grouped mean ± SEM bar charts with significance brackets from tabular source data |

## Supported Formats

| Role | Formats | Notes |
| --- | --- | --- |
| Input | `.pdf` | 15-30p text/section triage, page PNG rendering, optional Tesseract OCR |
| Input | `.md`, `.txt`, `.json`, `.yaml` | Narratives, contracts, `figure-workorder.json`, `resources.yaml` |
| Input | `.docx`, `.pptx` | Word paragraphs/tables/headers/footnotes & slide text/notes (+ optional LibreOffice slide PNGs) |
| Input | `.csv`, `.tsv`, `.xlsx` | Multi-tab/merged-header quantitative overlays, error bars, explicit `NA` |
| Input | `.svg`, `.drawio` | Plain/Illustrator CSS+matrix SVG & plain/compressed `mxfile` XML, in-place DOM patching & cell-level diff |
| Output | `.svg`, `.drawio`, `.png`, `.pdf` | Editable source + 300 DPI PNG + 1-page vector PDF (including standalone `.drawio` vector preview) |
| Output | `edit_record.json`, `result.json` | Provenance (`source_ref`), compliance checks, and structured exceptions |

## Limitations & Honest Failure Modes

- **2D schematic scope:** Built for mechanistic schematics, rings, domain bars, timelines, and chart insets—not atomic 3D molecular surfaces.
- **Degraded scans:** OCR quality depends on scan DPI and installed Tesseract language packs; illegible text is flagged rather than guessed.
- **Locked-down sandboxes:** If all vector renderers are missing, the pipeline refuses to fake PNG/PDF parity and reports `partial` with environment diagnostics.
- **CJK PDF fonts:** Selectable CJK glyphs require an installed CJK font on the host; missing glyphs are flagged during export audit.
- **Corrupt inputs:** Truncated PDFs or invalid XML fail closed as `blocked` with file-level diagnostics.

## License

MIT License — `https://github.com/yourhoneypomelo-cell/bio-pathway-figure-skill`.


## Source-preserving labels

A correction such as Plot *alba* (dry) to Plot *rubra* (dry) keeps surrounding text in its own style when the italic word is a tspan. Use the complete new visible string, without Markdown. The editor preserves nested spans, positions and tails for localized edits. Across ambiguous boundaries or beyond 2048 characters, edit specific spans. Explicit italic_tokens or newlines request reformatting. Avoid flattening positioned lines. The diff lists changed identified elements, including ancestors, capped at 50 per kind. Anonymous text may need visual review. Keep original and output separate. Uses Python difflib.


## Contract-aware delivery

The exporter projects actual files to path strings, object descriptors or artifacts arrays according to case.json. For example a string-valued export_artifact.png becomes the generated PNG path. An artifacts list without item descriptors defaults to figure paths. Schema support covers common property types, required keys and arrays, not full JSON Schema. Review complex formats yourself. Unknown required values stay unresolved, with a partial status. In a conflict with a closed schema, retain mandatory case_id and status and report it. Source, previews and edit log are hashed before fast sealing. The cache stays in work. Use the same input, manifest and contract for the seal. Python standard library only for this addition. Always check actual effective resolution against physical output size, independently of PNG tags.


## R3-A usage

Use only reported species and locations. Give each entity/edge a source_ref="file.txt#L3" (1-based physical lines, ranges #L3-L5) or "paper.pdf#p2" (file page). Keep a figure/table/row key in evidence= and context in condition=. File-only refs and free text need manual checking. Separate conditions visibly. A locator cannot validate interpretation.
- State polarity explicitly. Use "association" for nondirectional evidence. For a proposed inhibitory link use polarity="inhibition", support="hypothesis". Keep directness="indirect" if the route is indirect, with ? for tentative evidence. Never promote correlation, transport, conflicting signs or loss-of-function to activation. Show conflicts in a callout, support="conflict", and report partial. For measured associations leave support unset or use "observed". Use support="unknown" for unresolved direction.
- Define the membrane first, then add_receptor(...,membrane_id="pm") only for a matching transmembrane receptor. Horizontal/vertical membranes align its center and orientation within their span. Place peripheral and antibody glyphs manually. Check neighbors after alignment. Resolve SOURCE_LOCATOR, GLYPH_MISMATCH or REVIEW_EVIDENCE against the primary evidence in the same repair pass.

The export stores these reviews in edit_record.json. Blocking issues request repair and leave the checkpoint partial until addressed. Page locator verification uses PyMuPDF when available. A repair that changes the drawing does not inherit visual confirmation of an earlier preview.
