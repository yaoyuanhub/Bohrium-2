"""Render a documented dependency graph. Scientific interpretation belongs to the operator."""
from argparse import ArgumentParser
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import shutil
import textwrap

import matplotlib as mpl
mpl.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

FONTS = ("Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei",
         "SimHei", "WenQuanYi Zen Hei")
PALETTE = ("#e6f1ee", "#edf1f6", "#f7eee1", "#eee9f4", "#f1f1e8")
INK = "#263238"
COLORS = dict(activation="#25745c", inhibition="#ad454b", transport="#257ba3",
              signal="#8d5d23", dependency="#586971", sequence="#586971",
              association="#747b82")
ENDS = dict(inhibition="-[", physical="-", association="-")


def configure():
    families = {f.name for f in font_manager.fontManager.ttflist}
    for family in FONTS:
        if family in families:
            mpl.rcParams["font.family"] = family
            break
    mpl.rcParams.update({"axes.unicode_minus": False, "svg.fonttype": "none"})


def validate(nodes, edges):
    if not 1 <= len(nodes) <= 36:
        raise ValueError("Expected 1 to 36 nodes. Split larger routes into panels.")
    ids = [n.get("id") for n in nodes]
    known = set(ids)
    if not all(ids) or len(known) != len(ids):
        raise ValueError("Node IDs must be unique and nonempty")
    for node in nodes:
        if not node.get("label") or not node.get("source"):
            raise ValueError(f"Node {node['id']!r} needs label and source")
    for i, edge in enumerate(edges, 1):
        if edge.get("from") not in known or edge.get("to") not in known:
            raise ValueError(f"Edge {i} references unknown node")
        if not edge.get("kind") or not edge.get("source"):
            raise ValueError(f"Edge {i} needs kind and source")


def columns(nodes, edges):
    graph = {n["id"]: [] for n in nodes}
    for e in edges:
        graph[e["from"]].append(e["to"])
    # Tarjan: only unfinished vertices can lower a component root.
    index, low, component, stack = {}, {}, {}, []

    def visit(u):
        index[u] = low[u] = len(index)
        stack.append(u)
        for v in graph[u]:
            if v not in index:
                visit(v)
                low[u] = min(low[u], low[v])
            elif v not in component:
                low[u] = min(low[u], index[v])
        if low[u] == index[u]:
            while True:
                v = stack.pop()
                component[v] = u
                if v == u:
                    break

    for u in graph:
        if u not in index:
            visit(u)
    parents = {c: set() for c in component.values()}
    for u, targets in graph.items():
        for v in targets:
            if component[u] != component[v]:
                parents[component[v]].add(component[u])

    @cache
    def depth(c):
        return max((depth(p) + 1 for p in parents[c]), default=0)

    buckets = {}
    for node in nodes:
        buckets.setdefault(depth(component[node["id"]]), []).append(node)
    for bucket in buckets.values():
        bucket.sort(key=lambda n: (str(n.get("group", "")), str(n.get("order", "")), n["id"]))
    return buckets


def geometry(start, end, number):
    x, y = start
    X, Y = end
    if x == X:
        mid = x + 1.175 + .12 * (number % 4 - 1.5)
        a, b = ((mid, y+.9), (mid, Y)) if Y > y else ((mid, y), (mid, Y+.9))
    else:
        a = (x + (2.35 if X > x else 0), y+.45)
        b = (X + (2.35 if X < x else 0), Y+.45)
    radius = 0 if abs(Y-y) < .3 else (.13 if number % 2 else -.13)
    return a, b, radius


def wrap(text, width):
    return textwrap.fill(text, width=width, break_on_hyphens=False)


def draw(data, nodes, edges):
    buckets = columns(nodes, edges)
    W = max(10, 3.4*(max(buckets)+1)+1.6)
    H = max(4.2, 1.55*max(map(len, buckets.values()))+2.3)
    fig, ax = plt.subplots(figsize=(W, H), dpi=180, facecolor="white")
    ax.set(xlim=(0, W), ylim=(0, H))
    ax.set_axis_off()
    positions = {}
    for rank, bucket in buckets.items():
        for row, node in enumerate(bucket):
            x, y = .8+3.4*rank, H-1.85-1.55*row
            positions[node["id"]] = (x, y)
            group = str(node.get("group", ""))
            fill = PALETTE[sha256(group.encode()).digest()[0] % 5 if group else 0]
            style = "square,pad=0.04" if node.get("shape") == "square" else "round,pad=0.04,rounding_size=0.12"
            ax.add_patch(FancyBboxPatch((x,y), 2.35, .9, boxstyle=style,
                         facecolor=fill, edgecolor="#7d8b91", linewidth=1.2, zorder=3))
            label = str(node["label"])
            ax.text(x+1.175, y+.45, wrap(label,22), ha="center", va="center",
                    color=INK, fontsize=12 if len(label)<38 else 10, zorder=4)
            if group:
                ax.text(x+1.175, y-.12, group, ha="center", va="top", fontsize=8, color="#57636a")
    key = []
    for i, edge in enumerate(edges,1):
        kind = edge["kind"]
        color = COLORS.get(kind, "#555f6a")
        a,b,r = geometry(positions[edge["from"]], positions[edge["to"]], i)
        ax.add_patch(FancyArrowPatch(a,b,connectionstyle=f"arc3,rad={r}",
                     arrowstyle=ENDS.get(kind,"-|>"), mutation_scale=15,
                     linestyle="--" if kind in ("association","hypothesis") else "-",
                     color=color, linewidth=1.6, zorder=2))
        ax.text((a[0]+b[0])/2, (a[1]+b[1])/2+.13, str(i), ha="center", va="bottom",
                color=color, fontsize=8, bbox=dict(facecolor="white", edgecolor="none", pad=.3), zorder=5)
        key.append(f"{i}. {kind}" + (f" ({edge['label']})" if edge.get("label") else ""))
    legend = "; ".join(key)
    ax.text(.70,H-.45,data.get("title","Scientific figure"),ha="left",va="top",
            fontsize=17,weight="bold",color=INK)
    if legend:
        ax.text(.70,.35,wrap(legend,max(72,int(W*11))),ha="left",va="bottom",
                fontsize=8.5,color="#525c61")
    return fig, positions, legend


def render(model, out):
    raw = model.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    nodes, edges = data.get("nodes",[]), data.get("edges",[])
    validate(nodes, edges)
    configure()
    fig, pos, legend = draw(data,nodes,edges)
    out.mkdir(parents=True,exist_ok=True)
    for ext in ("svg","pdf","png"):
        fig.savefig(out/f"figure.{ext}",bbox_inches="tight",pad_inches=.12,
                    **({"dpi":240} if ext=="png" else {}))
    plt.close(fig)
    target = out/"figure-model.json"
    if model.resolve() != target.resolve():
        shutil.copy2(model,target)
    audit = dict(nodes=len(nodes), edges=len(edges), positions=pos, legend=legend,
                 model_sha256=sha256(raw).hexdigest(),
                 source_locators={n["id"]:n["source"] for n in nodes})
    (out/"figure-audit.json").write_bytes(json.dumps(audit,ensure_ascii=False,indent=2).encode())
    print(json.dumps(dict(status="rendered",output=str(out),nodes=len(nodes),edges=len(edges))))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    render(args.model,args.output)
