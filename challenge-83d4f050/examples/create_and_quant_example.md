# Quantitative example

Synthetic input /input/quant.csv. The work order specifies a contrast T, effect metric log2FC, an NA token, SEM in the same units and a symmetric range. Each row corresponds to one protein.

```csv
id,contrast,log2FC,padj,SEM
X,T,-1.25,0.02,0.10
Y,T,0,0.04,0.09
Z,T,NA,NA,NA
W,T,1.53,0.13,0.21
X,C,2.5,0.50,0.12
```

Use work as the current directory or run the exporter from its parent. First run intake. Save this as work/build_figure.py.

```python
from pathlib import Path
import sys,json
sys.path.insert(0,"/skills/weekly-skill/scripts")
from bio_canvas import Canvas
from figure_inputs import bind_table,Scale,add_bound_node
w=Path(__file__).resolve().parent
info=json.loads((w/'intake_summary.json').read_bytes())
def column(name):
    return bind_table(info,file="quant.csv",keys=["id"],metric=name,
                      where={"contrast":"T"},na_tokens=["NA"])
t=column("log2FC")
err=column("SEM")
rows=[t.lookup(k) for k in "XYZW"]
s=Scale(rows,domain=(-2,2))
c=Canvas(width=880,height=520,title="Protein response",subtitle="Contrast T",case_id=info["contract"]["case_id"])
c.require("T","Protein measurements in contrast T")
bars=[]
for i,d in enumerate(rows):
    k=d["row_key"][0]
    add_bound_node(c,dict(nid=k,label=k,cx=131+i*206,cy=123,req_id="T"),d,s)
    bars.append(dict(id=k,label=k,datum=d,scale=s,sem_datum=err.lookup(k) if d["state"]=="number" else None))
c.add_diverging_bar_panel(40,190,800,270,bars,title="Effects and uncertainty",pid="effects")
c.add_auto_legend()
c.save(w/"fig.svg",w/"manifest.json")
```

The zero estimate has zero length. Its SEM is still drawn. NA is hatched. A p-value never substitutes for an effect. Only add a significance mark for an explicit threshold and the correct metric. For a nonnegative measurement pass signed=False and use nodes or a chart appropriate to the raw data. In the absence of a continuous domain use labeled nodes. Bind by exact column name or one-based position and inspect the original headers. For XLSX, supply sheet and header_rows for merged headers. The workbook is reopened to distinguish uncached formulas. Do not map missing keys, invalid values or duplicates to NA.