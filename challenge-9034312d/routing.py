"""Deterministic left-to-right placement and obstacle-aware orthogonal connectors."""

from collections import defaultdict
from heapq import heappop, heappush
from math import ceil, sqrt
from statistics import median


def _order_key(node):
    value = node.get("order")
    if value is None:
        return (1, 0, "")
    try:
        return (0, 0, float(value))
    except (ValueError, TypeError):
        return (0, 1, str(value))


def layout(nodes, edges, ranks, sizes):
    """Return (left, top, width, height) in SVG units for each node."""
    if not nodes:
        return {}
    groups = defaultdict(list)
    for key in nodes:
        groups[ranks[key]].append(key)
    columns = [sorted(keys, key=lambda k: (_order_key(nodes[k]), str(nodes[k].get("group", "")), str(k)))
               for _, keys in sorted(groups.items())]
    if not edges and len(columns) == 1:
        rows = ceil(sqrt(len(nodes)))
        flat = columns[0]
        columns = [flat[start:start+rows] for start in range(0, len(flat), rows)]

    column_for = {key: i for i, col in enumerate(columns) for key in col}
    links = [[] for _ in columns]
    neighbours = defaultdict(list)
    for edge in edges:
        a, b = edge["from"], edge["to"]
        i, j = column_for[a], column_for[b]
        if abs(i-j) == 1:
            left, right = (a, b) if i < j else (b, a)
            links[min(i, j)].append((left, right))
            neighbours[left, column_for[right]].append(right)
            neighbours[right, column_for[left]].append(left)

    def crossings():
        pos = {key: j for col in columns for j, key in enumerate(col)}
        total = 0
        for pairs in links:
            ordered = sorted((pos[a], pos[b]) for a, b in pairs)
            # Second-coordinate inversions count crossings. The sorted tie order
            # excludes edges sharing their origin; equal targets never cross.
            seen = [0] * (max((end for _, end in ordered), default=-1) + 1)
            for _, end in ordered:
                total += sum(seen[end+1:])
                seen[end] += 1
        return total

    cost = crossings()
    for forward in (True, False, True, False):
        indices = range(1, len(columns)) if forward else range(len(columns)-2, -1, -1)
        for i in indices:
            prev = i-1 if forward else i+1
            near = {key: n for n, key in enumerate(columns[prev])}
            current = columns[i]
            eligible = [(n, key) for n, key in enumerate(current) if nodes[key].get("order") is None]
            scored = []
            for n, key in eligible:
                values = [near[other] for other in neighbours[key, prev]]
                scored.append((median(values) if values else n, n, key))
            proposal = current.copy()
            for (slot, _), (_, _, key) in zip(eligible, sorted(scored)):
                proposal[slot] = key
            if proposal != current:
                columns[i] = proposal
                new_cost = crossings()
                if new_cost < cost:
                    cost = new_cost
                else:
                    columns[i] = current

    boxes = {}
    heights = [sum(sizes[k][1] for k in col) + 56*(len(col)-1) for col in columns]
    x = 88.0
    for col, height in zip(columns, heights):
        widest = max(sizes[key][0] for key in col)
        y = 116.0 + (max(heights)-height)/2
        for key in col:
            w, h = sizes[key]
            boxes[key] = (x + (widest-w)/2, y, w, h)
            y += h + 56
        x += widest + 92
    return boxes


_NORMAL = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}


def _ends(boxes, edges, clearance):
    # Spread attachments across a side in neighbour-coordinate order to reduce
    # fan crossings. The edge ordinal breaks ties for parallel links.
    uses = defaultdict(list)
    ends = {}
    centers = {k: (x+w/2, y+h/2) for k, (x, y, w, h) in boxes.items()}
    for i, edge in enumerate(edges):
        a, b = edge["from"], edge["to"]
        ax, ay = centers[a]
        bx, by = centers[b]
        if a == b:
            defaults = ("right", "top")
        elif boxes[a][0]+boxes[a][2] <= boxes[b][0]:
            defaults = ("right", "left")
        elif boxes[b][0]+boxes[b][2] <= boxes[a][0]:
            defaults = ("left", "right")
        else:
            defaults = ("bottom", "top") if by > ay else ("top", "bottom")
        for terminal, key, other, name in ((0, a, (bx, by), "from_side"), (1, b, (ax, ay), "to_side")):
            side = edge.get(name, defaults[terminal])
            if side not in _NORMAL:
                raise ValueError(f"Unsupported {name} {side!r} on edge {i+1}")
            dx, dy = _NORMAL[side]
            uses[key, side].append((other[1] if dx else other[0], i, terminal))
    for (key, side), group in uses.items():
        x, y, w, h = boxes[key]
        dx, dy = _NORMAL[side]
        for slot, (_, i, terminal) in enumerate(sorted(group), 1):
            fraction = slot/(len(group)+1)
            px = x + (w if dx > 0 else 0) if dx else x + fraction*w
            py = y + (h if dy > 0 else 0) if dy else y + fraction*h
            anchor = (px, py)
            tip = (px + clearance*dx, py + clearance*dy)
            ends[i, terminal] = (anchor, tip, 0 if dx else 1)
    return ends


def _visibility_grid(boxes, ends, clearance):
    # Adjacent visible intersections on obstacle-side and terminal coordinates
    # form a rectilinear visibility graph. Edges may follow the clearance
    # boundary but may not pass through its interior.
    rects = [(x-clearance, y-clearance, x+w+clearance, y+h+clearance)
             for x, y, w, h in boxes.values()]
    xs = {v for l, _, r, _ in rects for v in (l, r)}
    ys = {v for _, t, _, b in rects for v in (t, b)}
    xs.update(tip[0] for _, tip, _ in ends.values())
    ys.update(tip[1] for _, tip, _ in ends.values())
    for points in (xs, ys):
        points.update([min(points)-clearance, max(points)+clearance])
    xs, ys = sorted(xs), sorted(ys)
    xi, yi = ({v: i for i, v in enumerate(axis)} for axis in (xs, ys))
    nx = len(xs)
    size = nx*len(ys)
    # Right/down masks mark blocked unit intervals, including intervals with
    # no interior grid point (a narrow obstacle between adjacent grid lines).
    right, down = bytearray(size), bytearray(size)
    for l, t, r, b in rects:
        start, end, top, bottom = xi[l], xi[r], yi[t], yi[b]
        for row in range(top+1, bottom):
            base = row*nx
            right[base+start:base+end] = b"\x01" * (end-start)
        for row in range(top, bottom):
            base = row*nx
            down[base+start+1:base+end] = b"\x01" * max(0,end-start-1)
    return xs, ys, xi, yi, right, down


def _shortest(grid, start, goal, source_axis, target_axis, occupancy, straight):
    xs, ys, xi, yi, right, down = grid
    nx = len(xs)
    start_id = yi[start[1]]*nx + xi[start[0]]
    goal_id = yi[goal[1]]*nx + xi[goal[0]]
    source = (start_id, source_axis)
    dist = {source: 0.0}
    pred = {}
    queue = [(abs(start[0]-goal[0])+abs(start[1]-goal[1]), 0.0, start_id, source_axis)]
    while queue:
        _, cost, loc, axis = heappop(queue)
        state = (loc, axis)
        if dist[state] != cost:
            continue
        if loc == goal_id:
            path = [loc]
            while state != source:
                state = pred[state]
                path.append(state[0])
            return list(reversed(path))
        y, x = divmod(loc, nx)
        possible = []
        if x and not right[loc-1]:
            possible.append((loc-1, x-1, y, 0))
        if x+1 < nx and not right[loc]:
            possible.append((loc+1, x+1, y, 0))
        if y and not down[loc-nx]:
            possible.append((loc-nx, x, y-1, 1))
        if y+1 < len(ys) and not down[loc]:
            possible.append((loc+nx, x, y+1, 1))
        for adj, u, v, move in possible:
            length = abs(xs[x]-xs[u])+abs(ys[y]-ys[v])
            usage = occupancy.get((min(loc,adj),max(loc,adj)), 0)
            extra = 18*(axis != move) + 28*straight.get((loc,1-move),0)
            if adj == goal_id:
                extra += 18*(target_axis != move)
            tentative = cost + length*(1+2*usage) + extra
            next_state = (adj, move)
            if tentative < dist.get(next_state, float("inf")):
                dist[next_state] = tentative
                pred[next_state] = state
                remaining = abs(xs[u]-goal[0]) + abs(ys[v]-goal[1])
                heappush(queue, (tentative+remaining, tentative, adj, move))
    raise ValueError("No orthogonal route connects the declared endpoints outside node boxes.")


def route_edges(boxes, edges):
    """Return orthogonal polylines in original edge order for layout() boxes."""
    if not edges:
        return []
    clearance = 12.0
    ends = _ends(boxes, edges, clearance)
    grid = _visibility_grid(boxes, ends, clearance)
    xs, ys = grid[:2]
    nx = len(xs)
    occupancy, straight = defaultdict(int), defaultdict(int)
    routes = []
    for i in range(len(edges)):
        a, a_tip, a_axis = ends[i,0]
        b, b_tip, b_axis = ends[i,1]
        path = _shortest(grid, a_tip, b_tip, a_axis, b_axis, occupancy, straight)
        for first, second in zip(path, path[1:]):
            occupancy[min(first,second),max(first,second)] += 1
        for first, middle, last in zip(path,path[1:],path[2:]):
            if first//nx == middle//nx == last//nx:
                straight[middle,0] += 1
            elif first%nx == middle%nx == last%nx:
                straight[middle,1] += 1
        line = []
        for px, py in [a, *((xs[p%nx],ys[p//nx]) for p in path), b]:
            if line and line[-1] == (px,py):
                continue
            if len(line) > 1:
                x0,y0 = line[-2]
                x1,y1 = line[-1]
                if (x0 == x1 == px and (y1-y0)*(py-y1) >= 0 or
                    y0 == y1 == py and (x1-x0)*(px-x1) >= 0):
                    line.pop()
            line.append((px,py))
        routes.append(line)
    return routes
