# Editable, source-linked diagrams

Use Python 3.10+ with Pillow and PyMuPDF. An available Inkscape or CairoSVG renderer may be used first; PDF inspection then uses PyMuPDF or pypdf. Layout and SVG creation run locally with the standard library. Run the fictional calibration example from this directory:

```sh
python figure.py example.json demo
python figure.py example.json review --audit-svg demo/figure.svg
```

A successful first command writes editable `figure.svg`, `figure-model.json` with the original input bytes, `figure.pdf`, `figure.png` and `figure-audit.json`. The second reads back the actual SVG and writes `review/readback.json`. It checks this renderer's SVG structure and uses regenerated model geometry as the expectation. A manually rearranged drawing needs visual review and an updated model or edit record.

## Input

| Field | Meaning |
|---|---|
| `title` | Visible title |
| `nodes` | One to 36 nodes per panel. Each needs a unique string `id`, a visible `label`, and a `source` locator such as a filename, PDF page and panel. Optional `group` selects a fill with a legend key; `shape: square` selects square corners; `order` sets within-layer priority. |
| `edges` | Each relationship needs `from`, `to`, `kind` and `source`. Optional `label` records medium, condition or other annotation in the numbered key. `from_side` and `to_side` accept left, right, top or bottom to constrain diagram geometry. |

Use `activation`, `transport`, `signal`, `dependency` or `sequence` for documented directional relationships; `inhibition` uses a terminal bar. `physical` denotes a physical connection. `association` denotes an established association. Other nonempty kinds retain their own text in the key and carry no directional symbol. If evidence does not establish any relationship, leave it out and report the uncertainty. A side specifies a drawing attachment, not a named scientific port. Labels and source locators come from the work order. The skill does not independently read the source behind a locator.

## Layout and audit

Directed cycles share a layer. The renderer orders nodes within layers using neighboring ranks, sizes the boxes from the labels, and searches an obstacle-expanded orthogonal visibility graph. Search costs incorporate length, bends and existing line usage. Loops, return legs and parallel relations get separate boundary attachments. These choices produce a schematic; dimensions and spatial positions of a physical device require source-specific geometry. Congested drawings may still have line crossings or overlapping runs. Inspect them at the delivery size and split panels where appropriate.

Editable node, edge and label groups have stable IDs for a fixed input order. SVG readback checks the actual box boundaries, polylines and terminal geometry; each relation is tied to its originating evidence. The machine-readable audit lists positions, paths, source locators, export status and file hashes. It covers generated geometry; scientific correctness, font substitution and visual readability need source and preview inspection. An invalid model fails with exit code 2. Partial render or failed geometric audit returns 1 and records the available evidence. Use a separate output directory per version.

The layer-ordering heuristic draws on [Gansner et al. (1993)](https://graphviz.org/documentation/TSE93.pdf). The rectangle-obstacle and bend-aware search draws on [Wybrow, Marriott and Stuckey](https://users.monash.edu/~mwybrow/papers/wybrow-gd-2009.pdf).
