---
name: bio-pathway-figure
description: Build or surgically edit bio pathway figures (SVG, draw.io, 300 DPI PNG, vector PDF, edit_record.json, result.json) from papers, tables, or diagrams using 3-axis grammar, 4-channel encoding, and audit.
---

# Bio-Pathway Figure

## Contract & Honesty
- **Sources & Path:** `SKILL_DIR=/skills/weekly-skill` (or `Base dir` in `<skill_resources>` locally). Ground entities/PTMs/compartments/edges/values in `/input/` & `figure-workorder.json`; ignore wrong `domain`. Pass precise `source_ref=` (e.g. `"p3 Fig2"`, `"quant.csv"`) on every entity/edge (or `Canvas(...,default_source_ref=...)`).
- **Status & Outputs (`/app/output/`):** `complete` | `partial` (missing aux/fallback/conflict -- disclose via `add_conflict_callout` + `--status partial`/`exceptions`) | `blocked` (corrupt/missing primary, no fake fig). Emit `.svg` (+`.drawio`), 300 DPI `.png`, 1p `.pdf`, `edit_record.json`, `result.json` (`output_contract` keys).
- **Text & CJK:** 1-3w labels (`sublabel` for sites/aliases); keep `case_id`, filenames, page refs, palettes, wrong domains, OCR/pipeline notes, `snake_case` off SVG/callouts (put in `exceptions`/`--decision`). Plots/CJK: `Agg`, `unicode_minus=False`, `figsize=(ew/96,eh/96)`, `Noto Sans CJK SC`/`WenQuanYi Zen Hei`/`Microsoft YaHei`/`SimHei`.

## Workflow (7-12 Requests)
1. **Intake (parallel):** Run `intake.py` + read `case.json`, `task.md`, `figure-workorder.json`, small `.md`/`.csv`. `MODE=BLOCKED_MISSING_INPUT` -> run `BLOCKED_CMD` and stop.
2. **Inspect:** Read `FULL_TEXT`/`KEY_SECTIONS`/`TABLES`/`PDF_PAGES` from stdout (read `work/intake_summary.json` if `[TRUNC`); `read_image` key `work/pdf_pages/*.png`.
3. **Build:** Write `work/build_figure.py` (~80-150 LOC, zone header) in 1 write via Quick-Card (no raw XML/`plan.txt`). **NEVER** `ls`/`glob` `SKILL_DIR` or read/grep `scripts/*.py`, `palettes_and_motifs.json`, `--help` via `read`/`grep`/`pwsh`/`bash` unless a call errors (`add_*` ignore `**_extra`).
4. **Checkpoint:** ALWAYS `python -B` (never bare `python`). Run `audit_export.py --mode checkpoint --run-script work/build_figure.py ...` (**NEVER** standalone `build_figure.py`, `probe*.py`, `crop_*.png`, `verify_*.py` -- it audits DOM/defs/fonts/`edit_probe`/PDF/diff/badges; standalone `.drawio` renders PNG/PDF).
5. **Verify & Seal:** View `PREVIEW_PNG` once. Clean -> `SEAL_CMD` (`<1s`); else 1 batched fix + `POLISH_CMD`/`REPAIR_CMD`, then seal. **STOP** on `[FINAL_LOCKED_STOP_NOW]` (**NEVER** read/edit `output/result.json` or re-run `audit_export`).

For an existing SVG, match a unique original label, then call se.set_text on the full text element for a single-line correction. It keeps mixed inline styles. If a boundary is ambiguous, inspect and edit the specific spans. Save to a separate path and pass --edit-log with --diff-source. Check unaffected labels and styles in the preview.

Read case.json first. Always pass --case-json and --intake on export. Provide custom scientific fields from actual evidence via --extra-json before checkpoint. A [CONTRACT] warning names unresolved fields. Fix once where evidence permits, otherwise describe the limit. Keep real status and case_id. Respect 64 requests, 900 seconds and 16384 tokens per response including reasoning.

## Before drawing and during the single repair

Use only reported species and locations. Give each entity/edge a source_ref="file.txt#L3" (1-based physical lines, ranges #L3-L5) or "paper.pdf#p2" (file page). Keep a figure/table/row key in evidence= and context in condition=. File-only refs and free text need manual checking. Separate conditions visibly. A locator cannot validate interpretation.
- State polarity explicitly. Use "association" for nondirectional evidence. For a proposed inhibitory link use polarity="inhibition", support="hypothesis". Keep directness="indirect" if the route is indirect, with ? for tentative evidence. Never promote correlation, transport, conflicting signs or loss-of-function to activation. Show conflicts in a callout, support="conflict", and report partial. For measured associations leave support unset or use "observed". Use support="unknown" for unresolved direction.
- Define the membrane first, then add_receptor(...,membrane_id="pm") only for a matching transmembrane receptor. Horizontal/vertical membranes align its center and orientation within their span. Place peripheral and antibody glyphs manually. Check neighbors after alignment. Resolve SOURCE_LOCATOR, GLYPH_MISMATCH or REVIEW_EVIDENCE against the primary evidence in the same repair pass.

## Grammar
- **3-Axis & Reactions:** *polarity* (marker+color) x *directness* (solid/dashed/dotted) x *PTM/LOF* (`ptm`,`lof`); unresolved=`unspecified`. `conversion`=substrate->product only; enzymes via `add_catalysis_to_edge`; cofactors via `add_cofactor_arc(eid,sub,prod)` (`""` for 1-sided).
- **Membranes & Layout:** Transporters/ectoenzymes ON membrane (`add_receptor`); solutes *through* transporters; `antibody_y` -> cognate antigen only. Align dual-state rows; merge synonyms; italicize genes (`kind="gene"`); WT polarity on `lof=True`. Use `layout_grid`, `distribute_row`/`col`, `place_ring_enzymes`.
- **4-Channel & Auto:** `log2fc=` (zero-centered `RdBu_r`, `quant_vlim=`), `weight=` (node size/edge width), `significance=` (stars/badge), `is_na=True` (hatch, not `0`). `compartment=None` auto-infers from enclosing organelle/cell/compartment/membrane. `add_auto_legend(y=None)` grows height; `add_diverging_bar_panel` auto-nests; `add_conflict_callout` for real conflicts only.

## Inline API Quick-Card
```python
import sys;sys.path.insert(0,"/skills/weekly-skill/scripts");import bio_canvas as bc,_svg_edit as se
# intake: python -B /skills/weekly-skill/scripts/intake.py --input-dir /input --out work/intake_summary.json --render-pages-dir work/pdf_pages
g=bc.layout_grid(x,y,w,h,cols,rows,pad_x=16,pad_y=16);fl,tx=bc.map_rdbu_r(val,vlim=3.5)#[r][c]=(cx,cy,cw,ch)
xs=bc.distribute_row(ix,y,iw,n);ys=bc.distribute_col(x,iy,ih,n)
c=bc.Canvas(width=1320,height=840,title="",subtitle="",case_id="",quant_vlim=3.5,quant_label="log2FC",lang="en",default_source_ref=None)
r=c.add_panel(pid,title,x,y,w,h,letter=None)#->(ix,iy,iw,ih)
r=c.add_compartment(cid,label,x,y,w,h,kind="cytosol",dashed=False)#extracellular|cytosol|nucleus|er|golgi|vesicle|lysosome
c.add_membrane(mid,x1,y1,x2,y2,thickness=20,label=None,style="bilayer")
r=c.add_cell(cid,label,x,y,w,h,kind="t_cell",membrane_thickness=11,row_label=None)
r=c.add_organelle(oid,label,x,y,w,h,kind="mitochondrion")#nucleus|er|golgi|vesicle
c.add_receptor(rid,label,cx,cy,w=130,h=46,orientation="h",archetype="dimer",sublabel=None,log2fc=None,is_na=False,lof=False,ptm=None,compartment=None,source_ref=None)
#h|v; single_pass|dimer|channel|gpcr|peripheral|antibody_y
c.add_node(nid,label,cx,cy,w=136,h=48,kind="protein",shape=None,sublabel=None,log2fc=None,is_na=False,lof=False,ptm=None,ptm_pos="ne",conflict=False,italic=None,auto_size=True,compartment=None,species="unknown",weight=None,significance=None,source_ref=None)
#protein|receptor|kinase|enzyme|phosphatase|tf|gene|complex|metabolite|drug|cytokine|process|cell
c.add_dna_tss(did,gene_label,cx,cy,w=170,motif=None,log2fc=None,is_na=False,compartment=None,species="unknown",source_ref=None)
c.add_domain_bar(bid,protein_label,x,y,w,length_aa,domains,sites=None,h=30,source_ref=None)#(s,e,lbl,col);(pos,lbl,col)
nids,eids=c.add_cycle_nodes(prefix,items,cx,cy,rx,ry,start_deg=-90,clockwise=1,auto_edges=1,edge_polarity="conversion",compartment=None)
c.place_ring_enzymes(eids,specs,offset=76,compartment=None)# [{id,label,log2fc?,source_ref?}]|(i,dict)
eid,mid=c.add_edge(src,dst,polarity="unspecified",directness="direct",label=None,ptm=None,style="auto",port_src="auto",port_dst="auto",via=None,curve=0,weight=None,source_ref=None,eid=None)
#activation|inhibition|catalysis|conversion|reversible|binding|recruitment|translocation|cleavage|unspecified
#direct|indirect|hypothetical; auto|straight|ortho|curve; auto|n|s|e|w
c.add_catalysis_to_edge(enz_id,edge_id,label=None,polarity="catalysis",style="curve",curve=0,source_ref=None)#pointer only; place enz at real cx,cy
c.add_cofactor_arc(edge_id,sub_lbl,prod_lbl,side="auto",radius=26)# "" for 1-sided
c.add_text_note(text,x,y,w=None,fs=11,color="#334155",bold=0,italic=0,align="start",bg=None,border=None)
c.add_conflict_callout(x,y,w,items,title="Notes & Data Conflicts")
c.add_diverging_bar_panel(x,y,w,h,items,title,metric_label="NES",vlim=None,letter=None,show_balance=1,summary_bullets=None)
c.add_matplotlib_panel(fig,x,y,w,h,panel_id="mpl",letter=None,title=None)
c.add_auto_legend(x=24,y=None,w=None,lang=None,extra_items=None,show_italic_rule=1)
c.add_decision("...");c.save("work/fig.svg","work/manifest.json")
t,r=se.load_svg(p);el=se.find_by_id(r,"id");els=se.find_text(r,"q")
se.set_text(el,"t");se.set_attr(el,stroke="#B91C1C");se.set_style_prop(el,"fill","#FFF")
se.ensure_marker(r,mid,kind);se.set_edge_marker(r,el,marker_end=mid,stroke="#B91C1C")
se.add_ptm_badge(r,par,bid,"P",x,y,avoid_borders=[y1,y2]);se.save_svg_and_diff(t,orig,out,rec,notes)
se.edit_drawio(src,out,edits,rec)#set_label(id,label)|set_style(id,props|style)|set_geometry(id,x,y,width,height)|add_cell(id,label,x,y,w,h)|add_edge(id,source,target)|remove_cell(id)
# export: python -B /skills/weekly-skill/scripts/audit_export.py --mode checkpoint|fast|final|blocked --svg work/fig.svg --out-dir /app/output [--run-script f --manifest m --intake i --diff-source s --edited-drawio d --status partial --preview-checked --decision d --uncertainty u --confirm-item c --extra-json x]
```
Refs: `references/{layout_recipes,bio_visual_grammar}.md`, `examples/*.md`.
