# Apparatus and workflow drawing 1.0

Install this directory at /skills/weekly-skill. Python 3.10+ and Matplotlib 3.8+ are required. In an environment allowing installation run `python -m pip install "matplotlib>=3.8"`. No network is needed at runtime. Use a separate writable work directory and an available native vector editor or local vector tools for spatial drawings and edits. Check that viewers and export fonts support your labels.

## Interface

Run `python figure.py MODEL DESTINATION` from this directory or use the absolute script path from your work directory. Both arguments are paths. DESTINATION is a directory. Use -h for help. No other settings are needed.

Read the brief and source files before preparing a UTF-8 JSON object. Include title (absent gives Scientific figure, empty stays empty), nodes (1–36), and edges (omission means [], null is invalid). Divide larger routes manually, recording inter-panel links.
* Each node needs a unique truthy id (prefer a stable nonempty string), visible label and source such as file, revision, page and panel. Optional group controls sorting, fill and caption. Only exact shape "square" makes square corners. Optional order sorts as text within a group, so 10 precedes 2. Missing group and order use empty strings, explicit null displays as None. Ties use original IDs.
* Each edge needs from and to matching IDs, a kind and its own source. Optional label goes in the key. Use direction supported by actual inputs and outputs. Line number n identifies edges[n-1]. A false label omits the parenthesis. Retain port evidence, roles, units, version, row and column references and open questions in extra fields or permitted records. Extra coordinates and port hints cannot position objects. A truthy locator alone proves nothing.
* All edges including undirected marks and repeats contribute from → to to layout. Strongly connected components occupy a common column. Longest prerequisite depth starts at zero. No obstacle avoidance. Reversing even a physical edge can swap columns. Input order controls numbering, same-column offset and bend parity. Loops, shortcuts and parallel edges may be hidden. Inspect the actual exports.

|kind (case sensitive)|color|mark|
|---|---|---|
|activation|#25745c|solid triangle arrow|
|inhibition|#ad454b|solid bracket|
|transport|#257ba3|solid triangle arrow|
|physical|#555f6a|solid undirected|
|signal|#8d5d23|solid triangle arrow|
|dependency or sequence|#586971|solid triangle arrow|
|association|#747b82|dashed undirected|
|hypothesis|#555f6a|dashed triangle arrow|
|other truthy name|#555f6a|solid triangle arrow with original name in key|

Only use sourced relations. A dashed association gives no causal direction. The fixed 2.35 × 0.90 boxes use a 22-character wrap and 12 pt labels (10 from 38 characters). Group color uses the first SHA-256 byte modulo five, with possible collisions. W=max(10,3.4 columns+1.6), H=max(4.2,1.55 largest column+2.3) inches at 180 dpi before tight cropping with 0.12 inch padding. PNG uses 240 dpi. Agg tries Noto Sans CJK SC, Source Han Sans SC, Microsoft YaHei, SimHei, then WenQuanYi Zen Hei, else current default. Watch for glyph warnings, math parsing, clipping and collisions. Check actual dimensions. Meet different contract specifications separately and record how.

## Synthetic installation example only

From this directory run `python figure.py example.json demo`. Illustrative stdout:
`{"status": "rendered", "output": "demo", "nodes": 3, "edges": 2}`

The fictional tile log is invented solely for this example. The command writes figure.svg (editable text and paths), figure.pdf and figure.png in order, then figure-model.json (input bytes and copyable metadata, skipped for same resolved path), then figure-audit.json (counts, nominal lower-left positions, unwrapped legend, original byte SHA-256 and node source_locators). Edge evidence stays in the model. Audit records calculations only. Check direction, symbols and joins against sources in all formats. Keep the initial model. Copy demo/figure-model.json to revision.json, update a supported dependency and locator, then run `python figure.py revision.json revised`. Compare both previews. In an SVG editor select text with the text tool or a path within a group using the node tool. Save a separate native revision and export again. Object IDs need not match model IDs. External edits do not update JSON, PDF or PNG.

Help exits 0, usage errors 2. Read, validation, type and export exceptions normally exit 1 with stderr. Node count, IDs, labels and sources precede per-edge endpoint and kind/source checks. Whitespace is not stripped. Mixed ID types may fail sorting. Use fresh folders. An error can leave partial files alongside stale ones. Compare hashes, timestamps and content before recovery. Fix the cause, regenerate affected exports, inspect again and report gaps. The operator writes the case-specific result and change record.

Original implementation of the supplied route specification using Tarjan SCC and Matplotlib primitives. Entry text supplied by the task author. No bundled fonts, libraries or external artwork. Python uses the PSF license and Matplotlib its own PSF-based license. Check local font embedding rights and rights to any source art before distribution.
