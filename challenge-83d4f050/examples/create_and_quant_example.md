# Synthetic Example: Create & Quantitative Mapping

> **Synthetic minimal walkthrough** (`Ligand-A`, `Receptor-R`, `Kinase-K`, `Substrate-S`, `Product-P`, `Gene-G`). Paths use `/skills/weekly-skill/scripts` (replace with local `<SKILL_DIR>/scripts` when running outside `/skills/weekly-skill`).

## 1. Mock Input (`/input/quant.csv`)

```csv
entity,log2FC,compartment
Receptor-R,1.35,Plasma Membrane
Kinase-K,2.40,Cytosol
Enzyme-E,-1.65,Cytosol
Gene-G,2.80,Nucleus
Regulator-N,NA,Cytosol
```

## 2. Intake (Parallel with Reading Metadata)

```bash
python -B /skills/weekly-skill/scripts/intake.py --input-dir /input --out work/intake_summary.json --render-pages-dir work/pdf_pages
```

In the same parallel turn, read `/input/case.json`, `/input/task.md`, `/input/artifacts/figure-workorder.json`, and `/input/quant.csv` (read `work/intake_summary.json` only if `intake.py` stdout shows `[TRUNC`; otherwise stdout already lists `MODE` and `TABLES`).

## 3. Compact Builder (`work/build_figure.py`)

```python
# Zones:
# - Top (y 80-168): Extracellular ligand
# - Membrane (y 180): Dimer receptor spanning plasma bilayer
# - Middle (y 198-496): Cytosolic kinase cascade + enzymatic conversion & cofactor arc
# - Bottom (y 510-638): Nuclear DNA TSS target; auto-legend placed below content
import csv, sys
sys.path.insert(0, "/skills/weekly-skill/scripts")  # or local <SKILL_DIR>/scripts
import bio_canvas as bc

q = {}
with open("/input/quant.csv", encoding="utf-8") as fh:
    for r in csv.DictReader(fh):
        v = r["log2FC"].strip()
        q[r["entity"]] = None if v.upper() == "NA" else float(v)

c = bc.Canvas(
    width=1200,
    height=740,
    title="Synthetic Receptor-Kinase Pathway",
    quant_vlim=3.0,
    default_source_ref="p2 Fig1",
)
c.add_compartment("ex", "Extracellular", 40, 80, 1120, 88, kind="extracellular")
c.add_membrane("pm", 40, 180, 1160, 180, label="Plasma Membrane")
c.add_compartment("cy", "Cytosol", 40, 198, 1120, 298, kind="cytosol")
c.add_compartment("nu", "Nucleus", 40, 510, 1120, 128, kind="nucleus", dashed=True)

# Compartments auto-inferred from enclosing container/membrane when omitted; pass terse source_ref=
c.add_node("la", "Ligand-A", 260, 124, kind="cytokine", source_ref="p2 Fig1")
c.add_receptor("rr", "Receptor-R", 260, 180, archetype="dimer", log2fc=q["Receptor-R"], source_ref="quant.csv")
c.add_node("kk", "Kinase-K", 260, 315, kind="kinase", log2fc=q["Kinase-K"], ptm="P", sublabel="Ser110-P", significance="**", source_ref="quant.csv")
c.add_node("rn", "Regulator-N", 495, 315, kind="protein", is_na=True, source_ref="quant.csv")
c.add_node("ss", "Substrate-S", 820, 280, kind="metabolite", source_ref="p2 Fig1")
c.add_node("pp", "Product-P", 820, 435, kind="metabolite", source_ref="p2 Fig1")
c.add_node("ee", "Enzyme-E", 660, 358, kind="enzyme", log2fc=q["Enzyme-E"], source_ref="quant.csv")
c.add_dna_tss("gg", "GENE-G", 260, 574, motif="Box-1", log2fc=q["Gene-G"], species="human", source_ref="quant.csv")

c.add_edge("la", "rr", polarity="binding", source_ref="p2 Fig1")
c.add_edge("rr", "kk", polarity="activation", ptm="P", weight=1.3, source_ref="p2 Fig1")
c.add_edge("rn", "kk", polarity="unspecified", directness="hypothetical", source_ref="p2 Fig1")
c.add_edge("kk", "gg", polarity="activation", directness="indirect", source_ref="p2 Fig1")
eid, _ = c.add_edge("ss", "pp", polarity="conversion", source_ref="p2 Fig1")
c.add_catalysis_to_edge("ee", eid, source_ref="p2 Fig1")
c.add_cofactor_arc(eid, "Cofactor-Red", "Cofactor-Ox", side="right")
c.add_edge("kk", "ee", polarity="inhibition", ptm="P", source_ref="p2 Fig1")
c.add_auto_legend(x=40, y=None, w=1120)
c.save("work/fig.svg", manifest_path="work/manifest.json")
```

## 4. Checkpoint, Visual Inspect & Seal

```bash
python -B /skills/weekly-skill/scripts/audit_export.py --mode checkpoint --run-script work/build_figure.py \
  --svg work/fig.svg --manifest work/manifest.json --intake work/intake_summary.json --out-dir /app/output
# Inspect work/preview_inspect.png ONCE (confirm zero overlaps & auto NA hatch on Regulator-N).
# If a visual tweak is needed, run POLISH_CMD once; otherwise copy-paste SEAL_CMD (<1s) and stop on [FINAL_LOCKED_STOP_NOW]:
python -B /skills/weekly-skill/scripts/audit_export.py --mode final --svg /app/output/fig.svg \
  --manifest work/manifest.json --intake work/intake_summary.json --out-dir /app/output --preview-checked
```

`/app/output/result.json` reports `"status": "complete"` and `"exceptions": []`.
