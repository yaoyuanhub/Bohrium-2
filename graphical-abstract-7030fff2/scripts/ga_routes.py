"""Geometry for editable connectors. All distances are in SVG viewBox units."""
from dataclasses import dataclass
import heapq
import math
from ga_layout import Box, route, text_width, wrap


def between(a, b):
    return b[0]-a[0], b[1]-a[1]


def step(p, d, amount):
    return tuple(round(v+amount*w, 1) for v, w in zip(p, d))


def segments(pts):
    return zip(pts, pts[1:])


def hits(a, b, box, pad=0):
    """Clip a segment against the two coordinate intervals of a rectangle."""
    lo, hi = 0., 1.
    for u, v, start, end in ((a[0], b[0], box.x, box.x+box.w),
                             (a[1], b[1], box.y, box.y+box.h)):
        if u == v:
            if not start-pad < u < end+pad:
                return False
        else:
            left, right = sorted(((start-pad-u)/(v-u), (end+pad-u)/(v-u)))
            lo, hi = max(lo, left), min(hi, right)
            if hi <= lo:
                return False
    return True


def conflict(a, b, c, d):
    """Penalise running on top of another wire more than a clean crossing."""
    x, y = between(a, b)
    u, v = between(c, d)
    px, py = between(a, c)
    det = x*v-y*u
    length = math.hypot(x, y)
    if length < .01:
        return 0
    if abs(det) < .0001:
        if abs(x*py-y*px) > 3*length:
            return 0
        first = (px*x+py*y)/length
        last = first+(u*x+v*y)/length
        shared = min(length, max(first, last))-max(0., min(first, last))
        return 200+shared if shared > .5 else 0
    t, s = (px*v-py*u)/det, (px*y-py*x)/det
    return 32 if 0 <= t <= 1 and 0 <= s <= 1 else 0


def clear_tbar(wire, target):
    """Back up along the incoming tangent until both tips clear the target."""
    x,y = wire.tangent
    length = math.hypot(x,y)
    if length < 10:
        return
    forward = (x/length,y/length)
    normal = (-forward[1],forward[0])
    for half in range(25):
        if length-half*.5 < 10:
            break
        tip = step(wire.pts[-1],forward,-half*.5)
        if hits(step(tip,normal,7.2),step(tip,normal,-7.2),target,2.3):
            continue
        if half:
            if wire.control:
                a,c = wire.pts[0],wire.control
                for j in range(1,48):
                    t = j/48
                    wire.pts[j] = tuple((1-t)**2*u+2*(1-t)*t*v+t*t*z for u,v,z in zip(a,c,tip))
            wire.pts[-1] = tip
        return


def simplify(pts):
    out = []
    for p in pts:
        if out and p == out[-1]:
            continue
        if len(out) >= 2:
            a, b = between(out[-2], out[-1]), between(out[-1], p)
            if a[0]*b[1] == a[1]*b[0] and a[0]*b[0]+a[1]*b[1] > 0:
                out.pop()
        out.append(p)
    return out


@dataclass
class Wire:
    key: str
    pts: list
    control: tuple = None
    mode: str = "direct"

    @property
    def tangent(self):
        return between(self.control or self.pts[-2], self.pts[-1])

    def stroke(self, shorten):
        length = math.hypot(*self.tangent) or 1
        end = step(self.pts[-1], self.tangent, -shorten/length)
        if self.control:
            return [("M", *self.pts[0]), ("Q", *self.control, *end)]
        return [("M", *self.pts[0]), *(("L", *p) for p in self.pts[1:-1]), ("L", *end)]


DIRS = {"left":(-1,0), "right":(1,0), "top":(0,-1), "bottom":(0,1)}


def terminals(box, requested, gap):
    for port, direction in DIRS.items():
        if requested in DIRS and requested != port:
            continue
        tip = box.anchor(box.center, port, gap)
        yield tip, step(tip, direction, 14), direction


def orthogonal(a, b, e, bounds, obstacles, penalty):
    """Search rectilinear clearances. State includes heading so turns have a cost."""
    left, top, right, bottom = bounds

    def inside(p):
        return left <= p[0] <= right and top <= p[1] <= bottom

    def clear(p, q):
        return not any(hits(p, q, r, 1.6) for r in obstacles)

    def ports(box, port, gap):
        return [(p,q,d) for p,q,d in terminals(box,port,gap)
                if inside(q) and inside(p) and clear(p,q)]

    starts = ports(a, e.get("source_port"), 2)
    ends = ports(b, e.get("target_port"), 3)
    if not starts or not ends:
        return
    xs, ys = {left, right}, {top, bottom}
    for box in obstacles:
        xs.update((round(box.x-12,1), round(box.x+box.w+12,1)))
        ys.update((round(box.y-12,1), round(box.y+box.h+12,1)))
        xs.update((round(box.x-6,1),round(box.x+box.w+6,1)))
        ys.update((round(box.y-6,1),round(box.y+box.h+6,1)))
    for _, (x,y), _ in starts+ends:
        xs.add(x)
        ys.add(y)
    xs = sorted(x for x in xs if left <= x <= right)
    ys = sorted(y for y in ys if top <= y <= bottom)
    xi, yi = {x:i for i,x in enumerate(xs)}, {y:i for i,y in enumerate(ys)}
    costs, prev, queue = {}, {}, []
    winner, total = None, math.inf

    def push(q, d, cost, parent):
        state = q,d
        if cost < costs.get(state, math.inf):
            costs[state] = cost
            prev[state] = parent
            h = min(abs(q[0]-p[0])+abs(q[1]-p[1]) for _,p,_ in ends)
            heapq.heappush(queue, (cost+h, cost, q, d))

    for p,q,d in starts:
        push(q,d,penalty(p,q),None)
    cache = {}
    while queue and len(costs) < 30000:
        estimate, cost, q, d = heapq.heappop(queue)
        if estimate >= total:
            break
        if cost != costs[q,d]:
            continue
        for tip, end, facing in ends:
            if q != end or facing == d:
                continue
            value = cost + (22 if d != (-facing[0],-facing[1]) else 0) + penalty(end,tip)
            if value < total:
                path, state = [tip], (q,d)
                while state is not None:
                    path.append(state[0])
                    origin = state
                    state = prev[state]
                start = step(origin[0],origin[1],-14)
                if a is b and math.dist(start,tip)<6:
                    continue
                winner, total = simplify([start,*reversed(path)]), value
        for direction in DIRS.values():
            dx, dy = direction
            if (dx,dy) == (-d[0],-d[1]):
                continue
            i,j = xi[q[0]]+dx,yi[q[1]]+dy
            if not (0 <= i < len(xs) and 0 <= j < len(ys)):
                continue
            r = xs[i],ys[j]
            key = (min(q,r),max(q,r))
            if key not in cache:
                # Prefer the centre of a passage over skimming a node outline.
                if clear(q,r):
                    skim = any(hits(q,r,box,5) for box in obstacles)
                    cache[key] = math.dist(q,r)*(1.4 if skim else 1)+penalty(q,r)
                else:
                    cache[key] = math.inf
            if math.isfinite(cache[key]):
                push(r,direction,cost+cache[key]+(22 if d != direction else 0),(q,d))
    return winner


class Router:
    def __init__(self, page):
        self.page = page
        self.wires, self.labels, self.notes, self.tips = [], [], [], []
        # Separate the two arrows at a shared side when authors prescribe
        # both return arcs. Keep their ports and signed curvature intact.
        self.lanes = {}
        pairs = {}
        for edge in page.edges:
            if not edge.get("curve_offset"):
                continue
            s,t = edge.get("source_port"),edge.get("target_port")
            if (s,t) in (("left","right"),("right","left"),("top","bottom"),("bottom","top")):
                pair = frozenset(((edge.get("source"),s),(edge.get("target"),t)))
                pairs.setdefault(pair,[]).append(edge)
        for pair in pairs.values():
            if len(pair)==2 and pair[0].get("source")==pair[1].get("target"):
                for edge in pair:
                    self.lanes[id(edge)] = 1 if float(edge["curve_offset"])>0 else -1
        top = 55 if page.spec.get("subtitle") else 39 if page.spec.get("title") else 5
        self.bounds = (5, top, page.width-5, min(page.bottom+16, page.height-5))
        self.blocks = [(k,b) for k,b in (*page.entities.items(), *page.bars.items())]
        for k,b in page.panels.items():
            title = str(b.spec.get("title") or b.spec.get("label") or k)
            w = text_width(title,page.size+.2)+12
            x = b.x+8 if page.mode=="compartment" else b.center[0]-w/2
            self.blocks.append((str(k)+" title",Box(x,b.y+4,w,22,{})))
            if b.spec.get("takeaway"):
                n = len(wrap(b.spec["takeaway"],b.w-24,page.small-.3))
                h = 14+n*11.5
                self.blocks.append((str(k)+" takeaway",Box(b.x+8,b.y+b.h-h,b.w-16,h,{})))
        for k,b in page.entities.items():
            if b.spec.get("badge"):
                w = max(24,text_width(str(b.spec["badge"]),8.5)+10)
                self.blocks.append((str(k)+" badge",Box(b.x+b.w-w+4,b.y-8,w,15,{})))
            if b.spec.get("entity_type")=="gene" or b.spec.get("shape")=="gene":
                self.blocks.append((str(k)+" promoter",Box(b.x+9,b.y-11,24,12,{})))
        for item in page.annotations:
            if item.get("x") is not None and item.get("y") is not None:
                w = text_width(str(item.get("text","")), page.small)
                # Capitalised notes need more space than the mixed-case estimate.
                w = max(w, page.small*.64*len(str(item.get("text",""))))
                self.blocks.append(("annotation",Box(float(item["x"])-3,float(item["y"])-page.small,w+8,page.small+6,{})))

    def note(self, key, reason):
        self.notes.append({"edge":key,"reason":reason})

    def penalty(self, p, q):
        return (sum(conflict(p,q,c,d) for w in self.wires for c,d in segments(w.pts))
                + sum(250 for _,box in self.tips if hits(p,q,box,2)))

    def plan(self, requests):
        # Reserve prescribed arcs and short unobstructed connections first.
        # Long bypasses can then choose a side without overrunning local links.
        def priority(i):
            _, edge, a, b, _ = requests[i]
            blocked = any(hits(a.center,b.center,obj,1.6) for _,obj in self.blocks
                          if obj is not a and obj is not b)
            return not edge.get("curve_offset"), blocked, math.dist(a.center,b.center)
        return {i:self.connect(*requests[i]) for i in sorted(requests, key=priority)}

    def connect(self, key, e, a, b, tip_type):
        start = a.anchor(b.center, e.get("source_port"), 2)
        tip = b.anchor(a.center, e.get("target_port"), 3)
        bend = float(e.get("curve_offset") or 0)
        if id(e) in self.lanes:
            dx,dy = DIRS[e["source_port"]]
            span = min(a.h,b.h) if dx else min(a.w,b.w)
            offset = self.lanes[id(e)]*min(13,span*.19)
            start,tip = (step(p,(-dy,dx),offset) for p in (start,tip))
        if abs(bend)>.001:
            control, _, _, at = route(start,tip,bend)
            wire = Wire(key,[at(i/48) for i in range(49)],control,"specified curve")
        else:
            wire = Wire(key,[start,tip])
        blocks = self.blocks[:]
        for r in (a,b):
            if not any(obj is r for _,obj in blocks):
                blocks.append((r.spec["id"],r))
        def problems(w):
            issues = []
            if tip_type=="tbar":
                clear_tbar(w,b)
                tx,ty = w.tangent
                norm = math.hypot(tx,ty) or 1
                n = (-ty/norm,tx/norm)
                for name,box in blocks:
                    if hits(step(w.pts[-1],n,7.2),step(w.pts[-1],n,-7.2),box,2.3):
                        issues.append("inhibition cap touches "+str(name))
            if math.hypot(*w.tangent)<10:
                issues.append("not enough space for endpoint")
            for name,box in blocks:
                if any(hits(p,q,box,1.5) for p,q in segments(w.pts)):
                    issues.append("crosses "+str(name))
            if any(x<4 or x>self.page.width-4 or y<4 or y>self.page.height-4 for x,y in w.pts):
                issues.append("outside drawing area")
            if any(self.penalty(p,q)>=200 for p,q in segments(w.pts)):
                issues.append("shares a shaft or covers an endpoint")
            return issues
        issues = problems(wire)
        # A clear parallel run can pass a badge or note without adding turns.
        if issues and not bend and a is not b and (start[0]==tip[0] or start[1]==tip[1]):
            vertical = start[0]==tip[0]
            span = min(a.w,b.w) if vertical else min(a.h,b.h)
            for delta in (12,-12,24,-24,36,-36,48,-48):
                if abs(delta) > .32*span:
                    continue
                pts = [step(p,(1,0) if vertical else (0,1),delta) for p in (start,tip)]
                test = Wire(key,pts,mode="parallel")
                if not problems(test):
                    wire,issues = test,[]
                    break
        cross = not bend and any(self.penalty(p,q) for p,q in segments(wire.pts))
        if not bend and (issues or cross):
            def avoid(p,q):
                return 6*self.penalty(p,q)
            path = orthogonal(a,b,e,self.bounds,[box for _,box in blocks],avoid)
            if path:
                alternative = Wire(key,path,mode="detour")
                other = problems(alternative)
                short = sum(math.dist(p,q) for p,q in segments(path)) <= math.dist(start,tip)*1.65+45
                clear = short and not other and not any(self.penalty(p,q) for p,q in segments(path))
                if len(other)<len(issues) or a is b or (cross and clear):
                    wire,issues = alternative,other
        for issue in issues:
            self.note(key,issue)
        self.wires.append(wire)
        if tip_type != "none":
            tx,ty = wire.tangent
            norm = math.hypot(tx,ty) or 1.
            diagonal = tip_type=="tbar"
            span = 7.2 if diagonal else 4.5
            depth = 0 if diagonal else 10
            x,y = wire.pts[-1]
            cx,cy = x-tx/norm*depth/2,y-ty/norm*depth/2
            rx,ry = (abs(tx)*depth/2+abs(ty)*span)/norm+1,(abs(ty)*depth/2+abs(tx)*span)/norm+1
            self.tips.append((key,Box(cx-rx,cy-ry,rx*2,ry*2,{})))
        return wire

    def caption(self, wire, text, size):
        width = text_width(text,size)
        family = self.page.font.split(",")[0].strip(" '").lower()
        if text.isascii() and family in {"arial","helvetica","liberation sans"}:
            try:
                from fitz import get_text_length
                width = get_text_length(text,fontname="helv",fontsize=size)+2
            except (ImportError,RuntimeError):
                pass
        w,h = round(width+10,1),round(size+6,1)
        options = []
        def propose(p,q):
            dx,dy = between(p,q)
            length = math.hypot(dx,dy) or 1
            nx,ny = -dy/length, dx/length
            radius = abs(nx)*w/2+abs(ny)*h/2
            for t in (.5,.35,.65,.2,.8):
                for side in (-1,1):
                    for gap in (4,10,19,30,43):
                        x = round(p[0]+dx*t+nx*side*(radius+gap),1)
                        y = round(p[1]+dy*t+ny*side*(radius+gap),1)
                        r = Box(x-w/2,y-h/2,w,h,{})
                        cost = (gap+abs(t-.5)*14+max(0,40-length)*.5+.15*radius)
                        options.append((cost,r))
        if wire.control:
            for j in (24,16,32,8,40,20,28,12,36,6,42):
                propose(wire.pts[j-1],wire.pts[j+1])
        else:
            for p,q in segments(wire.pts):
                propose(p,q)
        left,top,right,bottom = self.bounds
        best, lowest = None, math.inf
        for cost,r in sorted(options,key=lambda t:t[0]):
            if cost >= lowest:
                break
            if not (left<=r.x and r.x+w<=right and top<=r.y and r.y+h<=bottom):
                cost += 10000
            cost += 1000*sum(r.overlaps(b,1.5) for _,b in self.blocks+self.tips)
            cost += 1000*sum(r.overlaps(b,2.5) for b in self.labels)
            for other in self.wires:
                if any(hits(p,q,r,2) for p,q in segments(other.pts)):
                    cost += 200
                elif other is not wire and any(hits(p,q,r,7) for p,q in segments(other.pts)):
                    cost += 10
            if cost < lowest:
                best,lowest = r,cost
        if lowest>=200:
            self.note(wire.key,"inspect label clearance")
        self.labels.append(best)
        return best

    def footer_start(self):
        """Borrow bottom white space when an arc or label extends below the nodes."""
        page = self.page
        normal = page.bottom+20
        count = sum(a.get("x") is None or a.get("y") is None for a in page.annotations)
        scale = isinstance(page.scale,dict) and page.scale.get("label")
        if not (count or page.insets or scale or page.legend):
            return normal
        marks = [(max(y for x,y in w.pts), w.key) for w in self.wires]
        marks += [(r.y+r.h, key) for key,r in self.tips]
        marks += [(r.y+r.h, "label") for r in self.labels]
        if not marks:
            return normal
        low, key = max(marks,key=lambda item:item[0])
        headroom = 7 if page.insets or scale else page.small*1.2+4 if count else 0
        needed = max(normal,low+headroom)
        reserve = (page.inset_height+16 if page.insets else 0)+(22 if scale else 0)
        reserve += 16.5*count + (8+page.legend_height if page.legend else 0)
        limit = max(normal,page.height-reserve-7)
        if needed > limit:
            self.note(key,"check clearance above annotation or legend")
        return round(min(limit,needed),1)

    def report(self):
        crossings = [[w.key,v.key] for i,w in enumerate(self.wires) for v in self.wires[:i]
                     if any(conflict(a,b,c,d)==32 for a,b in segments(w.pts) for c,d in segments(v.pts))]
        return dict(connections=[dict(edge=w.key,mode=w.mode) for w in self.wires],
                    crossings=crossings,issues=self.notes)
