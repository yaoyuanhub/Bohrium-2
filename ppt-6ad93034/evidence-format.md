# From the actual paper to an editable object

Index the originals once under the work directory. The scripts use local files and make zero model or network requests. For PDFs the tool reads the text layer using PyMuPDF, for UTF-8 text or Markdown it reads lines, and for CSV/TSV it reads records with their original cells. Keep the index in work; it contains source text. Standard numeric category charts are checked using python-pptx and the embedded workbook.

```sh
python evidence.py index /app/work/index.json /input/paper.pdf /input/data.csv
python evidence.py search /app/work/index.json "measurement uncertainty" --limit 4
python evidence.py crop /app/work/index.json S1 3 45 75 340 260 /app/work/panel.png
python evidence.py check /app/work/index.json /app/work/plan.json /app/output/talk.pptx /app/output/evidence-report.json
```

Index keys follow input order (S1, S2, …). Use the exact short source passage on the physical PDF page, the exact text line, or the CSV row joined with ` | `. All locations start at 1, including header row 1 and native object ordinals. A citation ID is local to one slide. Give the title and closing pages evidence as well. Read the source and decide which claim, conditions and limits it actually supports. The same page may have several citations. Keep ordinary human-readable `evidence` strings for speaker notes. Use these extra fields inside `plan.slides`.

For example, a synthetic result page has one native chart with series `Signal (mg)`, category `Control` and value 12. The paper uses the same label and value:

```json
{
  "title": "Control signal was 12 mg",
  "evidence": ["Synthetic paper, PDF p. 2, Results"],
  "citations": [{"id":"control","source":"S1","page":2,"quote":"Control signal was 12 mg.","literals":["12","mg"]}],
  "bindings": [{"kind":"chart","object":1,"series":"Signal (mg)","metric":"Signal","category":"Control","value":"12","unit":"mg","citation":"control"}]
}
```

For text/Markdown, replace `page` with `line`. For a native table with headings `Group` and `Signal (mg)`, an equivalent citation to a synthetic CSV looks like this:

```json
{
  "evidence": ["Synthetic measurements, data.csv, row 2"],
  "citations": [{"id":"c1","source":"S2","row":2,"quote":"Control | 12.0"}],
  "bindings": [{"kind":"table","object":1,"row":2,"col":2,"metric":"Signal","category":"Control","value":"12.0","unit":"mg","citation":"c1","column":"Signal (mg)"}]
}
```

`value` is a string to preserve source precision and signs. Use one binding per series/category pair or numeric table cell. `unit` must be present in the actual chart series label or value axis, or in the table column/cell. `metric` is matched against the actual series/table header and source. When omitted it is derived from the output header with the unit removed. For CSV the original, unique `column` heading binds the metric/units to the value and the row binds the category. Use a short unambiguous clause for a text/PDF datum. If the citation includes several quantities, `datum` may select a smaller verbatim span that still carries the metric, category, unit and exact value. Values that need information from separated PDF table headers, translations, intervals or a raster are available for explicit human review. Represent these uncertainties without guessing values.

The checker rereads the actual original file, physical page/line/row, native objects and embedded worksheet. It reads numeric statements from actual titles, body paragraphs and free text boxes and separates common figure/table/page references. A narrative reading must match a complete cited source statement or a neutral numeric label in group–metric–value–unit order. Other wording remains partial. Verify any translated label and the direction, qualifiers and scientific meaning of paraphrases. Sources reporting bounds, negations or estimates need scientific review before plotting an exact point. The complete unit expression matters: mg and mg/dL have different meanings. Native table text must preserve the source value, including trailing zeros. An unbound chart point or numeric table cell also appears in `issues`.

Literal and file checks do not prove scientific entailment. Table numbers used as identifiers and unsupported charts can require human classification. Source text on an image-only or encrypted page cannot be machine-verified. For such a figure, crop the original page in PDF points (top-left origin, unrotated physical page), use the PNG with its output/source hashes and box stored in `.source.json`, and visually check boundaries, labels, legend, caption and error bars. Never reconstruct quantitative data by estimating pixels.

The check returns 0 for verified machine checks, 1 for partial coverage, and 2 for a contradiction or invalid input. The JSON records pages, exact cited locations and quotations, checked numeric targets, original/deck/plan hashes and outstanding issues. Distinguish these results from the scientific and visual review of each actual slide.
