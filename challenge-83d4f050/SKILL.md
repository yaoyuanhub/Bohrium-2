---
name: bio-pathway-figure
description: Build or surgically edit bio pathway figures (SVG, draw.io, 300 DPI PNG, vector PDF, edit_record.json, result.json) from papers, tables, or diagrams using 3-axis grammar, 4-channel encoding, and audit.
---

# Compose an editable biological figure

1. Read /input/case.json, task.md, the work order and originals. From /app use the installed scripts location. Start the case clock before intake.

```sh
S=/skills/weekly-skill/scripts
python -B "$S/intake.py" --input-dir /input --out work/intake_summary.json
```

2. Preserve an existing source if asked to edit. A reference image alone does not require editing. For new work pick the reading question and encode the supported facts once. Save work/build_figure.py. Use observations for measured comparisons with real controls and time points. Keep negative results. Assign main_path only for a supported chain. A pure mechanism needs no observations. When a kinase and substrate are supported, encode catalysis and set ptm="P" on the relation, appending :site only for documented residues. This alone implies no activation. Use species and aliases for disambiguation. See references/composition.md only as needed. For comparisons alone use view="matrix" or, for comparable individual numbers, view="dots". Use Canvas directly for specified chart types or constrained diagrams.

Fictional example only. Here task.md line 1 reports A binding B, direct inhibition of P by A, indirect positive regulation of R by P and two comparisons. Replace every example fact from the actual material.

```python
from pathlib import Path
import json,sys
sys.path.insert(0,"/skills/weekly-skill/scripts")
from compose import compose
w=Path(__file__).resolve().parent
info=json.loads((w/"intake_summary.json").read_bytes())
ref="task.md#L1"
scene=dict(title="Effect of combined treatment on two readouts",case_id=info["contract"]["case_id"],
 nodes=[dict(id="a",label="A",kind="protein",ref=ref),
        dict(id="b",label="B",kind="protein",ref=ref),
        dict(id="r",label="Readout R",ref=ref)],
 events=[dict(id="p",label="Process P",ref=ref,
        modifiers=[dict(id="a",eid="block",kind="inhibition",directness="direct",support="observed",req_id="mechanism")],
        outputs=[dict(id="r",eid="effect",kind="activation",directness="indirect",support="observed")])],
 relations=[dict(id="pair",src="a",dst="b",kind="binding",ref=ref,directness="direct",support="observed")],
 main_path=["block","effect"],
 observations=[dict(id="one",target="r",context="A + B",baseline="B alone",measure="R",result="Lower",ref=ref,req_id="primary"),
               dict(id="two",target="p",context="A + B",baseline="B alone",measure="Second readout of P",result="No significant difference",ref=ref,req_id="control")],
 requirements=dict(mechanism=dict(description="A inhibits the process",expect=dict(src="a",dst="p",kind="inhibition",ref=ref)),
                   primary=dict(description="R response",expect=dict(target="r",baseline="B alone",result="Lower",ref=ref)),
                   control=dict(description="Second readout",expect=dict(target="p",baseline="B alone",result="No significant difference",ref=ref))))

compose(scene).save(w/"fig.svg",w/"manifest.json")
```

3. Build and export the selected layout once.

```sh
python -B "$S/audit_export.py" --work work --out /app/output --intake work/intake_summary.json --run-script work/build_figure.py --svg work/fig.svg --manifest work/manifest.json --mode checkpoint
```

For edits use compose(dict(action="edit",patches=changes),dict(original=source,output=w/"fig.svg",log=w/"changes.json")). Replace the manifest option with --diff-source /input/original.svg --edit-log work/changes.json and use the native suffix throughout. See examples/edit_and_partial_example.md. Preserve names, formats, structure and locked geometry. A required partial result needs --status partial and --exception with the specific limitation.

## Scientific choices

Read original pages, captions and adjacent controls. Keep every required object, counterexample and negative finding. Keep source locators such as paper.pdf#p4 in ref. Distinguish evidence from inference and observed outcomes from molecular action. For associations use association, for transport use translocation. Use directness="indirect" or "hypothetical" when appropriate. Never turn lack of evidence into absence. Keep entity stable across instances with different id. A numeric change cannot establish polarity.

Use relative stage only when order matters. Use focus for a supported conclusion. See references/composition.md for conditions, events and measurements. For unsupported spatial constraints use explicit Canvas placement. Keep data in bind_table and Scale until marks are drawn. Check exact units and thresholds.

## Review and stop

Check actual editable source, labels, endpoints, colors, layer order, conditions, native target page, contract JSON, exceptions, PNG and PDF. Inspect PREVIEW_PNG against originals and the actual order. Check fonts before moving clipped text. Repair affected objects once with the printed repair or polish command. Use --invalidate-previous if the prior content is known wrong. On exit 3 inspect the retained or blocked version. Seal only the preview actually inspected using the printed SEAL_CMD. Use --mode blocked with a reason for missing essential input.

Stay offline. Use one output writer and isolated work per case. Target a first checkpoint by 600 s, prioritize delivery with 180 s left and skip optional exploration at 48 requests. Respect stricter limits and never exceed 64 requests, 900 seconds or 16,384 tokens per response including reasoning.