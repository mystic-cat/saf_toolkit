"""Where an interaction's boxes stand in its graph, and the way each arrow takes (2.5.123). Pure: no Blender.

Boxes are named by key: a piece's index, BEGIN or END. y goes up, as in Blender; a box is (left, top, right, bottom)."""
try:
    from . import interact
except ImportError:
    import interact

BEGIN, END = "begin", "end"
GAP_X = 84         # between two columns: room for the arrows
GAP_Y = 64         # between two boxes in a column: room for the ways back
LANE = 18          # between two ways back, and from a box to the line under it
SIDE = 12          # between two ways back that go down beside each other
STUB = 26          # how far a way back leaves a box sideways before it turns


def targets(pieces, key, entry):
    """The keys a box's arrows lead to, in order; None for an arrow that leads nowhere."""
    def where(to):
        return END if to == interact.END else interact.index_of(pieces, to)
    if key == BEGIN:
        return [where(entry)]
    if key == END:
        return []
    return [where(e["to"]) for e in pieces[key]["edges"]]


def place(pieces, entry, sizes):
    """{key: (x, y)} of every box, sizes {key: (width, height)}: columns left to right by how many steps from the beginning, each branch
    under the one before it, pieces nothing leads to at the bottom."""
    kids, seen, todo = {}, {BEGIN}, [BEGIN]
    while todo:
        k = todo.pop(0)
        kids[k] = []
        for t in targets(pieces, k, entry):
            if t is not None and t not in seen:
                seen.add(t)
                kids[k].append(t)
                todo.append(t)
    pos = {}

    def put(k, col, y):
        pos[k] = (col, y)
        below = y
        for kid in kids.get(k, ()):
            below = put(kid, col + 1, below)
        return min(below, y - sizes[k][1] - GAP_Y)

    y = put(BEGIN, 0, 0)
    for k in list(range(len(pieces))) + [END]:
        if k not in pos:
            y = put(k, 1, y)
    wide = {}
    for k, (col, _y) in pos.items():
        wide[col] = max(wide.get(col, 0), sizes[k][0])
    left = {col: sum(w + GAP_X for c, w in wide.items() if c < col) for col in wide}
    return {k: (left[col], y) for k, (col, y) in pos.items()}


def _bezier(a, b, steps=24):
    bend = max(40.0, (b[0] - a[0]) * 0.5)
    p, q = (a[0] + bend, a[1]), (b[0] - bend, b[1])
    out = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        out.append(tuple(u**3 * a[n] + 3 * u * u * t * p[n] + 3 * u * t * t * q[n] + t**3 * b[n] for n in (0, 1)))
    return out


def _rounded(points, radius=10.0):
    """A line through the points with its corners rounded."""
    out = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        la, lc = abs(a[0] - b[0]) + abs(a[1] - b[1]), abs(c[0] - b[0]) + abs(c[1] - b[1])
        r = min(radius, la / 2, lc / 2)
        if r < 0.5:
            out.append(b)
            continue
        p = tuple(b[n] + (a[n] - b[n]) * r / la for n in (0, 1))
        q = tuple(b[n] + (c[n] - b[n]) * r / lc for n in (0, 1))
        for i in range(7):
            t = i / 6
            out.append(tuple((1 - t)**2 * p[n] + 2 * t * (1 - t) * b[n] + t * t * q[n] for n in (0, 1)))
    return out + [points[-1]]


def ways(arrows, boxes):
    """[(points, back)] for arrows [(from key, from point, to key, to point)].

    An arrow to a box further right is one curve. Any other goes back: down past its own box, along a free
    line under every box in between, and up into the box it reaches. Ways back to the same box share its last part."""
    going = [(a, dst) for _src, a, dst, b in arrows if b[0] < a[0] + STUB]

    def outer(a, dst):
        """How many ways back to other boxes leave below this one in its column: it goes down outside them."""
        return len({(p[1], d) for p, d in going if abs(p[0] - a[0]) < STUB and p[1] < a[1] and d != dst})

    out, lanes = [], []
    for src, a, dst, b in arrows:
        if b[0] >= a[0] + STUB:
            out.append((_bezier(a, b), False))
            continue
        x0, x1 = b[0] - STUB, a[0] + STUB + SIDE * outer(a, dst)
        y = min(boxes[src][3], a[1]) - LANE
        moved = True
        while moved:
            moved = False
            for left, top, right, bottom in boxes.values():
                if left < x1 and right > x0 and bottom - LANE * 0.9 < y < top + LANE * 0.9:
                    y, moved = bottom - LANE, True
            for l0, l1, ly in lanes:
                if l0 < x1 and l1 > x0 and abs(ly - y) < LANE * 0.7:
                    y, moved = ly - LANE, True
        lanes.append((x0, x1, y))
        out.append((_rounded([a, (x1, a[1]), (x1, y), (x0, y), (x0, b[1]), b]), True))
    return out
