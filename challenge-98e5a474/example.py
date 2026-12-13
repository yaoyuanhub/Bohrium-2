"""Exercise the local skill on synthetic flow and transformed SVG fixtures."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from _common import read_json, run_script, write_json

HERE = Path(__file__).resolve().parent


def expect_rejection(script, *args):
    probe = subprocess.run(
        [sys.executable, "-B", str(HERE / script), *map(str, args)],
        capture_output=True, check=False,
    )
    if not probe.returncode:
        raise AssertionError(f"{script} accepted a deliberately invalid input")


def flow_example(work):
    nodes = [
        {"id": key, "label": title, "source": "Synthetic worksheet"}
        for key, title in (
            ("origin", "Collect"), ("review", "Inspect"), ("measure", "Measure"), ("join", "Record"),
        )
    ]
    edges = [
        {"id": f"link-{i}", "from": first, "to": second, "type": "flow", "source": "Synthetic order"}
        for i, (first, second) in enumerate(
            (("origin", "review"), ("origin", "measure"), ("review", "join"), ("measure", "join"))
        )
    ]
    edges.append({
        "id": "feedback", "from": "join", "to": "origin", "type": "flow",
        "label": "Repeat", "feedback": True, "source": "Synthetic retry condition",
    })
    graph = {"nodes": nodes, "edges": edges}
    source = work / "graph.json"
    output = work / "flow"
    write_json(source, graph)
    run_script("layers.py", source, output)
    placed = read_json(output / "placed.json")
    coords = {node["id"]: node["xy"] for node in placed["nodes"]}
    assert coords["review"][0] == coords["measure"][0]
    assert coords["review"][1] != coords["measure"][1]
    assert coords["origin"][0] < coords["join"][0]
    assert len(read_json(output / "evidence.json")) == 9
    roof = max(node["xy"][1] + node["wh"][1] / 2 for node in placed["nodes"])
    assert placed["edges"][-1]["return_y"] > roof

    topology = work / "topology.json"
    report = work / "relation-check.json"
    write_json(topology, {"objects": nodes, "edges": edges})
    run_script("relations.py", output / "figure.svg", topology, report)
    assert not read_json(report)["issues"]
    assert 'id="feedback-label"' in (output / "figure.svg").read_text(encoding="utf-8")

    del edges[-1]["feedback"]
    write_json(source, graph)
    expect_rejection("layers.py", source, work / "cycle")
    print("Flow and feedback rendered. Undeclared cycle rejected.")


def connector_example(work):
    source = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 210 100">'
        '<defs><marker id="arrow" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto">'
        '<path d="M0 0 L6 3 L0 6 Z"/></marker></defs>'
        '<g transform="translate(20 10) scale(2)">'
        '<rect id="left" x="0" y="5" width="10" height="10"/>'
        '<rect id="right" x="65" y="5" width="10" height="10"/>'
        '<path id="join" d="M10 10 Q35 -8 65 10" style="fill:none;stroke:black;marker-end:url(#arrow)"/>'
        '</g></svg>'
    )
    original, flipped = work / "curve.svg", work / "reverse.svg"
    original.write_text(source, encoding="utf-8")
    flipped.write_text(source.replace("marker-end", "marker-start"), encoding="utf-8")
    plan, report = work / "ports.json", work / "ports-check.json"
    write_json(plan, [{
        "id": "join", "from": {"id": "left", "anchor": [1, 0.5]},
        "to": {"id": "right", "anchor": [0, 0.5]}, "marker": "arrow",
        "tolerance": 0.1, "source": "Synthetic drawing order",
    }])
    run_script("ports_audit.py", original, plan, report)
    row = read_json(report)[0]
    expected = ((40, 30), (150, 30))
    assert all(abs(a - b) < 0.001 for point, target in zip(row["ends"], expected) for a, b in zip(point, target))
    assert not row["issues"]
    expect_rejection("ports_audit.py", flipped, plan, report)
    assert min(read_json(report)[0]["distances"]) > 100
    print("Transformed connector endpoints measured. Reversed CSS marker rejected.")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    with tempfile.TemporaryDirectory(prefix="schematic-example-") as temp:
        workspace = Path(temp)
        flow_example(workspace)
        connector_example(workspace)
