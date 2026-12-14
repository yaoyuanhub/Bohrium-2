# Editable graphical abstracts

Create, edit, and audit single-page scientific graphical abstracts and companion charts. Read the primary materials and attribute the claims and measurements before drawing. The tools handle layered SVG rendering, data mapping, vector editing, publication exports and structured artifact records.

See [SKILL.md](SKILL.md) for workflow selection and the [example](examples/minimal_ga_example/README.md) for complete commands.

## Runtime

Python 3.9 or later. Install the needed Python packages from `requirements.txt`. Tesseract provides optional image OCR. Poppler supplies PDF tools. Inkscape, librsvg, CairoSVG, Chromium, PyMuPDF and LibreOffice provide renderer paths. Ghostscript or Inkscape can create EPS. The exporter records which backend produced each artifact. CJK scientific figures require suitable installed fonts.

Run `python -X utf8 tests/run_self_test.py` for a standalone synthetic smoke test. The CLI scripts also accept `--help` individually. The file limits follow the challenge's UTF-8 resource contract. Example results generated during tests are disposable and kept outside this Skill.

For a local run, install the Python packages with `python -m pip install -r requirements.txt` in a virtual environment. The spreadsheet and plotting checks were run with Python 3.11, NumPy 1.26.4, pandas 2.1.4, openpyxl 3.0.10, xlrd 2.0.2 and Matplotlib 3.10.6. Pair pandas with a compatible NumPy wheel. For each exporter and font, the probe reports what the current host can actually use.

See the [development notes](references/implementation-notes.md) for the project background and validation.
