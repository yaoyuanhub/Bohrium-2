# Synthetic grouped chart

The three static JSON inputs illustrate the smallest complete frozen ledger. They use two invented measurement stages, one series, reported SEM and a 640 by 420 SVG canvas.

~~~sh
python scripts/validate_mapping.py examples/synthetic_minimal.json --strict
python scripts/chart_tool.py build --data examples/synthetic_chart_data.json \
  --mapping examples/synthetic_minimal.json --style examples/synthetic_style.json \
  --out-dir demo-minimal --strict
python scripts/validate_artifacts.py demo-minimal/figure.svg \
  --mapping examples/synthetic_minimal.json --plot-script demo-minimal/plot_chart.py
~~~

Use the CSV example below to exercise physical file hashing and raw-cell reread.

conditions.csv is invented for local inspection. It contains three stages and two series, with reported-for-the-example SEM widths. The script freezes all 24 cells, then builds six editable bar groups, their error stems and caps, two legends, the source map and a plot script.

Run from the Skill folder. With no renderer flag the example builds and audits SVG. Add --renderer auto to export real PNG/PDF with the installed renderer.

~~~sh
python examples/build_example.py demo
python examples/build_example.py demo-rendered --renderer auto
python scripts/validate_artifacts.py demo-rendered/figure.svg \
  --mapping demo-rendered/mapping.json --plot-script demo-rendered/plot_chart.py \
  --png demo-rendered/figure.png --pdf demo-rendered/figure.pdf \
  --export-checks demo-rendered/export_checks.json --expect-width 760 --expect-height 445
python -m unittest discover -s tests -v
~~~

A plain Python plot_chart.py in each output rerenders from the three frozen JSON inputs without copying the Skill installation or loading the original CSV. Source audit still needs the actual CSV bytes. The example's result says partial until a reviewer inspects the exported pages. The data, evidence and previews demonstrate behavior on an invented input.
