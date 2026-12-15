"""Render a documented dependency graph. Scientific interpretation belongs to the operator."""
from argparse import ArgumentParser
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import shutil
from collections import Counter
from matplotlib.path import Path as Line
from checks import conflicts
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
    rank_of = {n["id"]: k for k, col in buckets.items() for n in col}
    def pair(e):
        return (e["from"], e["to"])
    counts = Counter(map(pair,edges))
    def detour(e):
        u,v = pair(e)
        return rank_of[v]-rank_of[u] > 1
    lanes = sum(map(detour,edges))
    headroom = .48*lanes
    H += headroom
    fig, ax = plt.subplots(figsize=(W, H), dpi=180, facecolor="white")
    ax.set(xlim=(0, W), ylim=(0, H))
    ax.set_axis_off()
    positions, boxes, labels = {}, {}, {}
    for rank, bucket in buckets.items():
        for row, node in enumerate(bucket):
            x, y = .8+3.4*rank, H-headroom-1.85-1.55*row
            positions[node["id"]] = (x, y)
            group = str(node.get("group", ""))
            fill = PALETTE[sha256(group.encode()).digest()[0] % 5 if group else 0]
            style = "square,pad=0.04" if node.get("shape") == "square" else "round,pad=0.04,rounding_size=0.12"
            ax.add_patch(FancyBboxPatch((x,y), 2.35, .9, boxstyle=style,
                         facecolor=fill, edgecolor="#7d8b91", linewidth=1.2, zorder=3))
            label = str(node["label"])
            ax.text(x+1.175, y+.45, wrap(label,22), ha="center", va="center",
                    color=INK, fontsize=12 if len(label)<38 else 10, zorder=4)
            uid = f"unit-{len(positions)}"
            boxes[node["id"]] = ax.patches[-1]
            labels[node["id"]] = ax.texts[-1]
            ax.patches[-1].set_gid(uid)
            ax.texts[-1].set_gid(uid+"-text")
            if group:
                ax.text(x+1.175, y-.12, group, ha="center", va="top", fontsize=8, color="#57636a")
    key, links, issues = [], [], conflicts(edges)
    lane = 0
    sides = Counter()
    vertical = Counter()
    by_id = {n["id"]:n for n in nodes}
    def close(u,v):
        return (rank_of[u]==rank_of[v] and 1 < abs(positions[u][1]-positions[v][1]) < 2
                and not (by_id[u].get("group") or by_id[v].get("group")))
    for e in edges:
        u,v = pair(e)
        if close(u,v):
            vertical[frozenset((u,v))] += 1
        elif rank_of[u]==rank_of[v] and positions[u][1]<positions[v][1]:
            sides[u,"l"] += 1
            sides[v,"l"] += 1
        elif detour(e) or rank_of[u]==rank_of[v] or counts[u,v]>1:
            sides[u,"r"] += 1
            sides[v,"l" if rank_of[u]!=rank_of[v] else "r"] += 1
    used = Counter()
    def anchor(u,side):
        x,y = positions[u]
        used[u,side] += 1
        f = used[u,side]/(sides[u,side]+1)
        return x+(2.39 if side=="r" else -.04), y+.08+.74*f
    turns = Counter()
    for i, edge in enumerate(edges,1):
        kind = edge["kind"]
        color = COLORS.get(kind, "#555f6a")
        u,v = pair(edge)
        a,b,r = geometry(positions[u], positions[v], i)
        tx,ty = (a[0]+b[0])/2, (a[1]+b[1])/2+.13
        route = "direct"
        if detour(edge):
            lane += 1
            a,b = anchor(u,"r"),anchor(v,"l")
            top = H-headroom-.95+.48*lane
            x,X = a[0]+.36,b[0]-.36
            left,right = [a,(x,a[1]),(x,top)],[(X,top),(X,b[1]),b]
            if positions[u][1]==H-headroom-1.85:
                x = positions[u][0]+1.175 + (a[1]-positions[u][1]-.45)*2
                a = (x,positions[u][1]+.94)
                left = [a,(x,top)]
            if positions[v][1]==H-headroom-1.85:
                X = positions[v][0]+1.175 + (b[1]-positions[v][1]-.45)*2
                b = (X,positions[v][1]+.94)
                right = [(X,top),b]
            points = left+right
            tx,ty = (x+X)/2,top+.045
            route = "upper"
        elif close(u,v):
            keypair = frozenset((u,v))
            turns[keypair] += 1
            x = positions[u][0]+.25+1.85*turns[keypair]/(vertical[keypair]+1)
            shift = .04 if b[1]>a[1] else -.04
            a,b = (x,a[1]+shift),(x,b[1]-shift)
            points = [a,b]
            tx,ty = x+.13,(a[1]+b[1])/2-.065
            route = "vertical"
        elif rank_of[u]!=rank_of[v] and counts[u,v]>1:
            a,b = anchor(u,"r"),anchor(v,"l")
            points = [a,b]
            tx,ty = (a[0]+b[0])/2,(a[1]+b[1])/2+.012
            route = "parallel"
        elif rank_of[u]==rank_of[v]:
            side = "l" if positions[u][1]<positions[v][1] else "r"
            a,b = anchor(u,side),anchor(v,side)
            k = rank_of[u],side
            sign = -1 if side=="l" else 1
            x = a[0]+sign*(.35+.14*(turns[k]%3))
            turns[k] += 1
            points = [a,(x,a[1]),(x,b[1]),b]
            tx,ty = x+sign*.12,(a[1]+b[1])/2-.06
            route = "return"
            if turns[k]>3:
                issues.append(dict(edge=i,reason="shared return lane: inspect direction"))
        if route=="direct":
            spec = dict(posA=a,posB=b,connectionstyle=f"arc3,rad={r}")
        else:
            spec = dict(path=Line(points),joinstyle="round")
        ax.add_patch(FancyArrowPatch(**spec,
                     arrowstyle=ENDS.get(kind,"-|>"), mutation_scale=15,
                     linestyle="--" if kind in ("association","hypothesis") else "-",
                     color=color, linewidth=1.6, zorder=2))
        arrow = ax.patches[-1]
        arrow.set_gid(f"link-{i}")
        links.append(dict(edge=i,svg_id=arrow.get_gid(),route=route,source=edge["source"],
                          start=a,end=b,kind=kind,**{"from":u,"to":v}))
        ax.text(tx,ty, str(i), ha="center", va="bottom",
                color=color, fontsize=8, bbox=dict(facecolor="white", edgecolor="none", pad=.3), zorder=5)
        key.append(f"{i}. {kind}" + (f" ({edge['label']})" if edge.get("label") else ""))
    legend = "; ".join(key)
    ax.text(.70,H-.45,data.get("title","Scientific figure"),ha="left",va="top",
            fontsize=17,weight="bold",color=INK)
    if legend:
        ax.text(.70,.35,wrap(legend,max(72,int(W*11))),ha="left",va="bottom",
                fontsize=8.5,color="#525c61")
    # Inspect the transformed artists at working DPI, before writing other formats.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    bounds = {u:box.get_window_extent(renderer) for u,box in boxes.items()}
    for u,box in bounds.items():
        if not all(box.contains(*pt) for pt in labels[u].get_window_extent(renderer).get_points()):
            issues.append(dict(node=u,reason="label outside box"))
    for link,arrow in zip(links,ax.patches[len(nodes):]):
        path = arrow.get_transform().transform_path(arrow.get_path())
        segments = []
        for pt,code in path.iter_segments(curves=False,simplify=False):
            if code==Line.LINETO:
                segments.append(Line([last,pt]))
            last = pt
        for u,box in bounds.items():
            if u not in (link["from"],link["to"]) and any(
                    seg.intersects_bbox(box,filled=False) for seg in segments):
                issues.append(dict(edge=link["edge"],node=u,reason="line through unrelated node"))
    audit = dict(links=links,review=issues,svg_nodes=[
        dict(id=u,box=box.get_gid(),text=labels[u].get_gid()) for u,box in boxes.items()])
    return fig, positions, legend, audit


def render(model, out):
    raw = model.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    nodes, edges = data.get("nodes",[]), data.get("edges",[])
    validate(nodes, edges)
    configure()
    fig, pos, legend, details = draw(data,nodes,edges)
    out.mkdir(parents=True,exist_ok=True)
    for ext in ("svg","pdf","png"):
        fig.savefig(out/f"figure.{ext}",bbox_inches="tight",pad_inches=.12,
                    **({"dpi":240} if ext=="png" else {}))
    plt.close(fig)
    target = out/"figure-model.json"
    if model.resolve() != target.resolve():
        shutil.copy2(model,target)
    audit = dict(**details,nodes=len(nodes), edges=len(edges), positions=pos, legend=legend,
                 model_sha256=sha256(raw).hexdigest(),
                 source_locators={n["id"]:n["source"] for n in nodes})
    (out/"figure-audit.json").write_bytes(json.dumps(audit,ensure_ascii=False,indent=2).encode())
    print(json.dumps(dict(status="rendered",review=details["review"],output=str(out),nodes=len(nodes),edges=len(edges))))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    render(args.model,args.output)
