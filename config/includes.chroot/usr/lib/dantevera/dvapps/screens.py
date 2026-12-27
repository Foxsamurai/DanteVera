"""How several screens fit together: plain arithmetic, no Hyprland here (tests/test_screens.py).

Sizes and positions are in layout units: what's left of the resolution after turning and scaling.
desk.py writes the result into display.conf; Settings → Display shows it while you drag."""

SHARE = 100     # neighbours touch along at least this much, so the pointer can cross
MAX_SLOTS = 8   # the taskbar has labels for this many screens' workspaces


def logical(w, h, scale=1, transform=0):
    """The room a screen takes in the layout (Hyprland rounds the same way)."""
    if transform % 2:
        w, h = h, w
    return round(w / scale), round(h / scale)


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _touch(a, b):
    """Do two boxes share enough of an edge to move the pointer across?"""
    across = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    along = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    if a[0] + a[2] == b[0] or b[0] + b[2] == a[0]:
        return across >= min(SHARE, a[3], b[3])
    if a[1] + a[3] == b[1] or b[1] + b[3] == a[1]:
        return along >= min(SHARE, a[2], b[2])
    return False


def fits(boxes):
    """No screen on top of another, and the pointer can reach every one."""
    names = list(boxes)
    if any(overlap(boxes[a], boxes[b]) for i, a in enumerate(names) for b in names[i + 1:]):
        return False
    seen, todo = set(names[:1]), names[:1]
    while todo:
        a = todo.pop()
        for b in names:
            if b not in seen and _touch(boxes[a], boxes[b]):
                seen.add(b)
                todo.append(b)
    return len(seen) == len(names)


def _gap(a, b):
    dx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0)
    dy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0)
    return dx * dx + dy * dy


def _side(u, ref):
    """Which side of ref the screen u is on (where it sticks out the most, if they overlap)."""
    into = {"right": ref[0] + ref[2] - u[0], "left": u[0] + u[2] - ref[0],
            "below": ref[1] + ref[3] - u[1], "above": u[1] + u[3] - ref[1]}
    return min(into, key=into.get)


def _slide(at, size, ref_at, ref_size):
    share = min(SHARE, size, ref_size)
    return max(ref_at - size + share, min(at, ref_at + ref_size - share))


def _beside(side, ref, w, h, x, y):
    """A w × h screen against one side of ref, as near x, y as that allows."""
    if side in ("left", "right"):
        return (ref[0] + ref[2] if side == "right" else ref[0] - w), _slide(y, h, ref[1], ref[3])
    return _slide(x, w, ref[0], ref[2]), (ref[1] + ref[3] if side == "below" else ref[1] - h)


def _keep_line(at, size, ref_at, ref_size, new, ref_new_at, ref_new):
    """Along the shared edge: stay level at the start, at the end, or keep the middles as far apart."""
    if at == ref_at:
        return ref_new_at
    if at + size == ref_at + ref_size:
        return ref_new_at + ref_new - new
    if size == new and ref_size == ref_new:
        return ref_new_at + at - ref_at
    return round(ref_new_at + ref_new / 2 + (at + size / 2) - (ref_at + ref_size / 2) - new / 2)


def tidy(sizes, old):
    """Positions for screens of these sizes that keep the arrangement in old, without overlaps, holes or
    a corner nobody uses: the top left is always 0,0.
    sizes: {name: (w, h)}; old: {name: (x, y, w, h)}, how they stood (sizes may have changed since).
    Returns {name: (x, y)}."""
    names = sorted(sizes, key=lambda n: (old[n][0] + old[n][1], old[n][0], n))
    boxes = {n: (old[n][0], old[n][1], *sizes[n]) for n in names}
    if any(sizes[n] != tuple(old[n][2:]) for n in names) or not fits(boxes):
        boxes = {names[0]: (0, 0, *sizes[names[0]])}
        while len(boxes) < len(names):
            u, ref = min(((u, r) for u in names if u not in boxes for r in boxes),
                         key=lambda p: (_gap(old[p[0]], old[p[1]]), names.index(p[0]), names.index(p[1])))
            (w, h), o, ro, rn = sizes[u], old[u], old[ref], boxes[ref]
            side = _side(o, ro)
            x = _keep_line(o[0], o[2], ro[0], ro[2], w, rn[0], rn[2])
            y = _keep_line(o[1], o[3], ro[1], ro[3], h, rn[1], rn[3])
            x, y = _beside(side, rn, w, h, x, y)
            spots = [(x, y)]
            for b in boxes.values():
                for s in ("right", "left", "below", "above"):
                    spots += [_beside(s, b, w, h, px, py) for px, py in
                              ((x, y), (b[0], b[1]), (b[0] + b[2] - w, b[1] + b[3] - h))]
            # Two screens side by side can block a spot between them: at the far right there's always room.
            far = max(boxes.values(), key=lambda b: b[0] + b[2])
            spots.append((far[0] + far[2], far[1]))
            free = [p for p in spots if not any(overlap((*p, w, h), b) for b in boxes.values())]
            boxes[u] = (*min(free, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2), w, h)
    left, top = min(b[0] for b in boxes.values()), min(b[1] for b in boxes.values())
    return {n: (b[0] - left, b[1] - top) for n, b in boxes.items()}


def slots(saved, names):
    """Which block of workspaces (1–5, 6–10, …) each screen has. A screen keeps its block when you move
    it or unplug it, so the windows on it stay with it. saved: {name: {"slot": n}}; names: the screens
    connected now, left to right. Returns {name: slot}."""
    def number(o):
        n = o.get("slot") if isinstance(o, dict) else None
        return n if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < MAX_SLOTS else None
    out = {}
    for n in names:
        k = number(saved.get(n))
        if k is not None and k not in out.values():
            out[n] = k
    held = {number(o) for o in saved.values()}
    for n in names:
        if n not in out:
            free = [k for k in range(MAX_SLOTS) if k not in out.values()]
            out[n] = next((k for k in free if k not in held), free[0] if free else len(out))
    return out
