"""Write an offline synthetic paper with a distractor panel and an actual template."""
import json
import sys
from pathlib import Path
import fitz
from pptx import Presentation
from pptx.util import Inches

dest = Path(sys.argv[1])
dest.mkdir(parents=True, exist_ok=False)
case = {
    "case_id": "demo-loop",
    "paper_path": "report.pdf",
    "template_path": "template.pptx",
    "audience": "lab engineers",
    "duration_minutes": 3,
    "exact_slides": 4,
    "language": "en",
    "output_contract": {
        "slides": "array",
        "narrative_outline": "object",
        "deck_file": "string",
        "render_file": "string",
        "content_map": "array",
    },
}
(dest / "case.json").write_text(json.dumps(case, indent=2), encoding="utf8")
(dest / "task.md").write_text(
    "Discuss pressure ripple. Use the supplied master, include the measurement figure and an editable data table. Keep uncertainty explicit. Four slides including title.",
    encoding="utf8",
)
deck = Presentation()
before = deck.slide_width
deck.slide_width = Inches(13 + 1 / 3)
for master in deck.slide_masters:
    for container in [master, *master.slide_layouts]:
        for ph in container.placeholders:
            if ph._element.spPr.xfrm is not None and ph.left is not None and ph.width:
                ph.left = int(ph.left * deck.slide_width / before)
                ph.width = int(ph.width * deck.slide_width / before)
deck.save(dest / "template.pptx")
doc = fitz.open()
p = doc.new_page(width=600, height=750)


def line(y, t, size=12):
    p.insert_text((48, y), t, fontsize=size, fontname="helv", color=(0.09, 0.18, 0.25))


line(50, "Outlet pressure in a closed loop", 22)
line(80, "Synthetic methods note for software testing")
line(120, "We tested whether a damper reduced outlet pressure ripple.")
line(144, "The same pump speed was used for all 18 runs.")
line(168, "The bypass and damper shared the same sensor.")
p.draw_rect((50, 210, 260, 258), color=(0.1, 0.3, 0.5))
p.draw_circle((144, 234), 15, color=(0.1, 0.3, 0.5))
line(284, "Figure 1. Apparatus schematic only.")
line(320, "Pressure ripple (kPa)", 15)
for i, (name, val) in enumerate([("Bypass", 8.2), ("Damper", 5.6)]):
    y = 358 + 62 * i
    line(y + 6, name, 16)
    p.draw_rect(
        (130, y - 15, 130 + val * 38, y + 15),
        color=None,
        fill=(0.02, 0.42, 0.42) if i else (0.27, 0.36, 0.48),
    )
    p.insert_text((143 + val * 38, y + 6), str(val), fontsize=17)
p.draw_line((130, 334), (130, 447), color=(0.12, 0.20, 0.29))
line(475, "Figure 2. Median ripple at the outlet.")
line(535, "The apparatus drawing contains no measured values.")
p = doc.new_page(width=600, height=750)
line(52, "Measurements and limits", 22)
line(110, "Table 1. Median outlet pressure ripple for the two configurations.")
line(150, "Bypass: 8.2 kPa.")
line(182, "Damper: 5.6 kPa.")
line(240, "One speed was tested. No confidence intervals were reported.")
line(270, "Field performance remains unknown.")
doc.save(dest / "report.pdf")
