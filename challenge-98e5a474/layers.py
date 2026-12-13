"""Assign columns and feedback lanes before drawing a directed flow."""

import argparse
from graphlib import TopologicalSorter
from pathlib import Path
from textwrap import wrap

from _common import read_json, run_script, write_json


def place(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    if len(nodes) != len(graph["nodes"]) or not nodes:
        raise ValueError("The graph needs distinct node IDs")
    upstream = {identifier: set() for identifier in nodes}
    feedback = []
    for edge in graph["edges"]:
        origin, target = edge["from"], edge["to"]
        if origin not in nodes or target not in nodes:
            raise ValueError("Edge references a node outside the graph")
        if edge.get("feedback"):
            feedback.append(edge)
            edge.setdefault("bend", 0.38)
        else:
            upstream[target].add(origin)

    column_of = {}
    for identifier in TopologicalSorter(upstream).static_order():
        parent_columns = [column_of[parent] for parent in upstream[identifier]]
        column_of[identifier] = 1 + max(parent_columns, default=-1)
    columns = [[] for _ in range(max(column_of.values()) + 1)]
    for identifier in nodes:
        columns[column_of[identifier]].append(identifier)

    row_fraction = {}
    for column in columns:
        def neighbor_center(identifier):
            parents = upstream[identifier]
            return sum(row_fraction[p] for p in parents) / len(parents) if parents else 0.5

        column.sort(key=neighbor_center)
        for row, identifier in enumerate(column):
            row_fraction[identifier] = (row + 0.5) / len(column)

    header = min(0.28, 0.08 + 0.04 * len(feedback)) if feedback else 0
    for order, edge in enumerate(feedback):
        edge["return_y"] = 1 - (order + 0.5) * header / len(feedback)
    tallest_column = max(map(len, columns))
    column_count = len(columns)
    available_height = 1 - header
    for index, column in enumerate(columns):
        for identifier in column:
            node = nodes[identifier]
            node["xy"] = [(index + 0.5) / column_count, available_height * (1 - row_fraction[identifier])]
            node["wh"] = [0.72 / column_count, 0.49 * available_height / tallest_column]
            node["label"] = "\n".join(wrap(node["label"], width=21, break_on_hyphens=False))
    graph.setdefault("size", [max(6, 2.6 * column_count), max(4, 1.6 * tallest_column)])
    return graph


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("graph", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    spec = place(read_json(args.graph))
    args.out.mkdir(parents=True, exist_ok=True)
    placed = args.out / "placed.json"
    write_json(placed, spec)
    run_script("figure.py", placed, args.out)


if __name__ == "__main__":
    main()
