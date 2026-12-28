"""Geometry of outline of board (Edge.Cuts), Cutouts internes and holes NPTH.

Conventions (like KiCad / Altium / EAGLE) :
- the outline `board.outline` is a list closed of elements, in mm, origin in
  haut to gauche : of points `[x, y]` (row from the point previous) or of
  arcs `{"arc": {"to": [x, y], "center": [cx, cy], "clockwise": true}}` (arc
  from the point previous until `to`, around `center`) ; without `outline`,
  the board is the rectangle width_mm x height_mm ;
- `board.cutouts` : Cutouts internes (polygons [x, y] absolus, ex. encoche of
  connector) — outlined on Edge.Cuts like the edge, goal no pierced ;
- a hole NPTH is described by a `shape` :
  - `{"type": "circle", "diameter_mm": d}` : hole rond ;
  - `{"type": "slot", "width_mm": w, "length_mm": l, "angle": a}` : hole
    oblong (capsule), `length_mm` = length totale, `angle` in degrees ;
  - `{"type": "polygon", "points": [[x, y], ...]}` : shape quelconque,
    points relatifs to (x, y) of hole.
"""

import math

_EPS = 1e-9


def _norm_point(p):
    return (float(p[0]), float(p[1]))


def outline_elements(board):
    """Outline under shape of elements ordered :
    ("line", (x0, y0), (x1, y1)) or ("arc", (x0, y0), (x1, y1), (cx, cy), cw)."""
    items = board.get("outline")
    if not items:
        w, h = float(board["width_mm"]), float(board["height_mm"])
        rect = [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]
        return [("line", rect[i], rect[(i + 1) % 4]) for i in range(4)]
    elements = []
    prev = None
    for item in items:
        if isinstance(item, dict) and "arc" in item:
            arc = item["arc"]
            if prev is None:
                raise ValueError("outline: a arc doit suivre a point of start")
            to = _norm_point(arc["to"])
            center = _norm_point(arc["center"])
            elements.append(("arc", prev, to, center, bool(arc.get("clockwise", False))))
            prev = to
        else:
            pt = _norm_point(item)
            if prev is not None:
                elements.append(("line", prev, pt))
            prev = pt
    if prev is not None and elements and prev != elements[0][1]:
        elements.append(("line", prev, elements[0][1]))
    return elements


def arc_points(p0, p1, center, cw, step_deg=5.0):
    """Samples a arc (without p0, with p1) in points intermediate."""
    r = math.hypot(p0[0] - center[0], p0[1] - center[1])
    a0 = math.atan2(p0[1] - center[1], p0[0] - center[0])
    a1 = math.atan2(p1[1] - center[1], p1[0] - center[0])
    if cw:
        sweep = a0 - a1
        while sweep <= 0:
            sweep += 2 * math.pi
    else:
        sweep = a1 - a0
        while sweep <= 0:
            sweep += 2 * math.pi
    n = max(2, int(math.ceil(math.degrees(sweep) / step_deg)))
    pts = []
    for i in range(1, n + 1):
        a = a0 + (-sweep if cw else sweep) * i / n
        pts.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a)))
    return pts


_OUTLINE_POLY_CACHE = {}


def _outline_sig(board):
    items = board.get("outline")
    if not items:
        return ("rect", round(float(board["width_mm"]), 9), round(float(board["height_mm"]), 9))
    sig = []
    for it in items:
        if isinstance(it, dict) and "arc" in it:
            a = it["arc"]
            sig.append(("a", round(float(a["to"][0]), 9), round(float(a["to"][1]), 9),
                        round(float(a["center"][0]), 9), round(float(a["center"][1]), 9),
                        bool(a.get("clockwise", False))))
        else:
            sig.append(("p", round(float(it[0]), 9), round(float(it[1]), 9)))
    return tuple(sig)


def outline_polygon(board, step_deg=5.0):
    """Outline aplati in polygon of points (arcs sampled) — DRC/rendu.
    Mis en cache (signature de l'outline) : appelé à chaque point pendant le routage."""
    key = id(board)
    sig = _outline_sig(board)
    hit = _OUTLINE_POLY_CACHE.get(key)
    if hit is not None and hit[0] == sig:
        return hit[1]
    elements = outline_elements(board)
    poly = []
    for el in elements:
        if el[0] == "line":
            if not poly:
                poly.append(el[1])
            poly.append(el[2])
        else:
            _, p0, p1, center, cw = el
            if not poly:
                poly.append(p0)
            poly.extend(arc_points(p0, p1, center, cw, step_deg))
    if len(poly) > 1 and poly[0] == poly[-1]:
        poly.pop()
    if len(_OUTLINE_POLY_CACHE) > 128:
        _OUTLINE_POLY_CACHE.clear()
    _OUTLINE_POLY_CACHE[key] = (sig, poly)
    return poly


def polygon_bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def clip_polygon_halfplane(poly, px, py, nx, ny):
    """Keeps the part of the polygon on the side of the line through (px, py) with
    normal (nx, ny) : (p - (px, py)) . (nx, ny) >= 0 (Sutherland-Hodgman)."""
    def inside(p):
        return (p[0] - px) * nx + (p[1] - py) * ny >= -1e-9

    def inter(a, b):
        da = (a[0] - px) * nx + (a[1] - py) * ny
        db = (b[0] - px) * nx + (b[1] - py) * ny
        t = da / (da - db) if abs(da - db) > 1e-12 else 0.0
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))

    out = []
    n = len(poly)
    for i in range(n):
        cur, prev = poly[i], poly[i - 1]
        if inside(cur):
            if not inside(prev):
                out.append(inter(prev, cur))
            out.append(cur)
        elif inside(prev):
            out.append(inter(prev, cur))
    return out


def polygon_centroid(poly):
    """Centroid surfacique of a polygon (formule of shoelace) ; repli on the
    moyenne of vertices if the area is nulle. Used like barycentre of start
    placement automatique when the board a a outline complexe."""
    n = len(poly)
    if n == 0:
        return 0.0, 0.0
    a = cx = cy = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a *= 0.5
    if abs(a) < _EPS:
        return sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n
    return cx / (6.0 * a), cy / (6.0 * a)


def polygon_signed_area(poly):
    """Area signed (shoelace) : > 0 if the polygon is oriented anti-horaire."""
    n = len(poly)
    a = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def nearest_outline_point(board, x, y, cutout=None):
    """Effet magnetic generic : point of outline the more close of (x, y)
    (position approximative) + normale sortante in degrees in this point.
    Marche on ALL shape of outline (rectangle, polygon, anneau...).
    `cutout=None` -> outline principal ; `cutout=i` -> internal cutout n°i
    (the normale pointe then towards the internal of the Cutout)."""
    if cutout is None:
        poly = outline_polygon(board)
        flip = False
    else:
        poly = cutout_polygons(board)[cutout]
        flip = True
    n = len(poly)
    if n < 2:
        raise ValueError("nearest_outline_point: outline vide")
    # orientation of polygon by area signed : for a outline CCW (area > 0),
    # the normale sortante of the edge (dx, dy) is (dy, -dx)
    area2 = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1]
                for i in range(n))
    sign = 1.0 if area2 > 0 else -1.0
    best = None
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        f = 0.0 if l2 < _EPS else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
        px, py = ax + f * dx, ay + f * dy
        d = math.hypot(x - px, y - py)
        if best is None or d < best[0] - _EPS or (abs(d - best[0]) <= _EPS and f < best[3]):
            ln = math.sqrt(l2) or 1.0
            nx, ny = sign * dy / ln, -sign * dx / ln   # normale sortante
            if flip:
                nx, ny = -nx, -ny                # Cutout : normale towards the internal of hole
            best = (d, px, py, f, math.degrees(math.atan2(ny, nx)) % 360.0)
    _d, px, py, _f, normal = best
    return (px, py), normal


def outline_point_at(board, t=0.0, cutout=None):
    """Point of outline to the fraction `t` (0..1) of its perimeter, with the normale
    sortante in degrees. `cutout=None` -> outline principal ; `cutout=i` -> Cutout
    interne n°i (the normale pointe then towards the internal of the Cutout, there where
    itself pose a connector of encoche)."""
    if cutout is None:
        poly = outline_polygon(board)
        flip = False
    else:
        poly = cutout_polygons(board)[cutout]
        flip = True
    n = len(poly)
    per = sum(math.hypot(poly[(i + 1) % n][0] - poly[i][0], poly[(i + 1) % n][1] - poly[i][1])
              for i in range(n))
    if per < _EPS:
        raise ValueError("outline_point_at: perimeter nul")
    d = (t % 1.0) * per
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        seg = math.hypot(bx - ax, by - ay)
        if d <= seg or i == n - 1:
            f = d / seg if seg > _EPS else 0.0
            px, py = ax + (bx - ax) * f, ay + (by - ay) * f
            dx, dy = bx - ax, by - ay
            ln = math.hypot(dx, dy) or 1.0
            nx, ny = dy / ln, -dx / ln  # to droite of sens of parcours
            if polygon_signed_area(poly) < 0:
                nx, ny = -nx, -ny
            if flip:
                nx, ny = -nx, -ny
            return (px, py), math.degrees(math.atan2(ny, nx))
        d -= seg
    raise ValueError("outline_point_at: point no found")


def point_in_polygon(x, y, poly):
    """Ray casting ; a point on the edge is considered dedans.
    Le test d'arête (coûteux) n'est fait que si le ray casting dit dehors."""
    n = len(poly)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            xint = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < xint:
                inside = not inside
        j = i
    if inside:
        return True
    eps2 = _EPS * _EPS
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        if l2 < eps2:
            if (x - ax) * (x - ax) + (y - ay) * (y - ay) < eps2:
                return True
        else:
            t = ((x - ax) * dx + (y - ay) * dy) / l2
            if t < 0.0:
                t = 0.0
            elif t > 1.0:
                t = 1.0
            ex = x - (ax + t * dx)
            ey = y - (ay + t * dy)
            if ex * ex + ey * ey < eps2:
                return True
    return False


def dist_point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < _EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dist_point_poly_edges(px, py, poly):
    """Distance min aux arêtes du polygone (boucle inline, sans appel de fonction)."""
    n = len(poly)
    best = math.inf
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        if l2 < _EPS:
            d = math.hypot(px - ax, py - ay)
        else:
            t = ((px - ax) * dx + (py - ay) * dy) / l2
            if t < 0.0:
                t = 0.0
            elif t > 1.0:
                t = 1.0
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        if d < best:
            best = d
    return best


def dist_point_polygon(px, py, poly):
    """Distance at edge of polygon (0 if the point is dedans or dessus)."""
    if point_in_polygon(px, py, poly):
        return 0.0
    return _dist_point_poly_edges(px, py, poly)


def signed_dist_point_polygon(px, py, poly):
    """Distance signed at outline : > 0 dedans, < 0 dehors, 0 on the edge."""
    d = _dist_point_poly_edges(px, py, poly)
    return d if point_in_polygon(px, py, poly) else -d


def dist_point_box(px, py, box):
    """Distance of a point to a box (x0, y0, x1, y1) ; 0 if dedans."""
    x0, y0, x1, y1 = box
    dx = max(x0 - px, 0.0, px - x1)
    dy = max(y0 - py, 0.0, py - y1)
    return math.hypot(dx, dy)


def cutout_polygons(board):
    """Polygons of Cutouts internes (coordinates absolues)."""
    return [[_norm_point(p) for p in cut] for cut in (board.get("cutouts") or [])]


def inside_board(state, x, y, margin=0.0):
    """True if (x, y) is in the outline of board, out of Cutouts internes,
    with a marge `margin` by report at the edges."""
    board = state.data["board"]
    d = signed_dist_point_polygon(float(x), float(y), outline_polygon(board))
    for cut in cutout_polygons(board):
        d = min(d, -signed_dist_point_polygon(float(x), float(y), cut))
    return d >= margin - _EPS


def polygon_circle_obstacles(poly, step_mm=0.2):
    """Circles (x, y, r) the long of edge of a polygon (obstacle router)."""
    out = []
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        length = math.hypot(bx - ax, by - ay)
        nseg = max(1, int(math.ceil(length / max(step_mm, 0.05))))
        for k in range(nseg + 1):
            t = k / nseg
            out.append((ax + (bx - ax) * t, ay + (by - ay) * t, 0.05))
    return out


def slot_outline_points(hole, step_deg=10.0):
    """Outline polygonal of a hole oblong (capsule) in coordinates absolues."""
    ax, ay, bx, by = _slot_core(hole)
    r = float(hole["shape"]["width_mm"]) / 2.0
    ang = math.atan2(by - ay, bx - ax)
    perp = ang + math.pi / 2.0
    ux, uy = math.cos(ang), math.sin(ang)
    px, py = math.cos(perp), math.sin(perp)
    if math.hypot(bx - ax, by - ay) < _EPS:
        return arc_points((ax + r, ay), (ax - r, ay), (ax, ay), False, step_deg) + \
               arc_points((ax - r, ay), (ax + r, ay), (ax, ay), False, step_deg)
    start = (ax + r * px, ay + r * py)
    mid = (bx + r * px, by + r * py)
    end_mid = (bx - r * px, by - r * py)
    back = (ax - r * px, ay - r * py)
    pts = [start, mid]
    pts += arc_points(mid, end_mid, (bx, by), False, step_deg)
    pts.append(back)
    pts += arc_points(back, start, (ax, ay), False, step_deg)
    return pts


def npth_shapes(board):
    return board.get("npth") or []


def npth_absolute_points(hole):
    """Points absolus of polygon of a hole polygon, otherwise None."""
    shape = hole.get("shape", {})
    if shape.get("type") == "polygon":
        return [(hole["x"] + float(px), hole["y"] + float(py)) for px, py in shape["points"]]
    return None


def npth_bbox(hole):
    """Box englobante of a hole NPTH."""
    x, y = float(hole["x"]), float(hole["y"])
    shape = hole.get("shape", {})
    t = shape.get("type", "circle")
    if t == "circle":
        r = float(shape["diameter_mm"]) / 2.0
        return (x - r, y - r, x + r, y + r)
    if t == "slot":
        w = float(shape["width_mm"])
        l = float(shape["length_mm"])
        a = math.radians(float(shape.get("angle", 0.0)))
        dx, dy = math.cos(a), math.sin(a)
        ex = abs(dx) * max(0.0, (l - w) / 2.0) + w / 2.0
        ey = abs(dy) * max(0.0, (l - w) / 2.0) + w / 2.0
        return (x - ex, y - ey, x + ex, y + ey)
    pts = npth_absolute_points(hole) or []
    if pts:
        return polygon_bbox(pts)
    return (x, y, x, y)


def _slot_core(hole):
    """Segment central (center to center) of a slot : (ax, ay, bx, by)."""
    x, y = float(hole["x"]), float(hole["y"])
    shape = hole["shape"]
    w = float(shape["width_mm"])
    l = float(shape["length_mm"])
    a = math.radians(float(shape.get("angle", 0.0)))
    d = max(0.0, (l - w) / 2.0)
    dx, dy = math.cos(a) * d, math.sin(a) * d
    return (x - dx, y - dy, x + dx, y + dy)


def signed_dist_to_npth(hole, px, py):
    """Distance signed at hole NPTH : > 0 dehors of hole, < 0 dedans."""
    x, y = float(hole["x"]), float(hole["y"])
    shape = hole.get("shape", {})
    t = shape.get("type", "circle")
    if t == "circle":
        return math.hypot(px - x, py - y) - float(shape["diameter_mm"]) / 2.0
    if t == "slot":
        ax, ay, bx, by = _slot_core(hole)
        return dist_point_segment(px, py, ax, ay, bx, by) - float(shape["width_mm"]) / 2.0
    pts = npth_absolute_points(hole)
    if pts:
        if point_in_polygon(px, py, pts):
            return -dist_point_polygon(px, py, pts)
        return dist_point_polygon(px, py, pts)
    return math.hypot(px - x, py - y)


def npth_circle_obstacles(hole, step_mm=None):
    """List of circles (x, y, r) approximant the hole for the router.

    Circle -> a seul circle ; slot -> circles the long of the axe ; polygon ->
    circles the long of each edge.
    """
    shape = hole.get("shape", {})
    t = shape.get("type", "circle")
    if t == "circle":
        return [(float(hole["x"]), float(hole["y"]), float(shape["diameter_mm"]) / 2.0)]
    out = []
    if t == "slot":
        ax, ay, bx, by = _slot_core(hole)
        r = float(shape["width_mm"]) / 2.0
        length = math.hypot(bx - ax, by - ay)
        step = step_mm or max(r / 2.0, 0.05)
        n = max(1, int(math.ceil(length / step)))
        for i in range(n + 1):
            tt = i / n
            out.append((ax + (bx - ax) * tt, ay + (by - ay) * tt, r))
        return out
    pts = npth_absolute_points(hole)
    if pts:
        n = len(pts)
        r = 0.05
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            length = math.hypot(bx - ax, by - ay)
            nseg = max(1, int(math.ceil(length / max(step_mm or 0.2, 0.05))))
            for k in range(nseg + 1):
                tt = k / nseg
                out.append((ax + (bx - ax) * tt, ay + (by - ay) * tt, r))
    return out


def board_grid_mm(board):
    """Grille unique and fixe of the board. By default 0,05 mm (placeholder) ;
    the operator pose the grid fixe targeted, typiquement 0,025 mm (25 um), via
    board.grid_mm."""
    return float(board.get("grid_mm") or 0.05)


def snap_width_2n1(width_mm, grid_mm, min_mm=0.0):
    """Snappe a width of trace at multiple IMPAIR 2N+1 of the grid, at CEIL
    (never under max(min_mm, width_mm requested)) : ceil(w/g), +1 if pair.
    Returns the width snapped."""
    import math
    g = float(grid_mm)
    if g <= 0:
        return float(width_mm)
    wc = max(1, int(math.ceil(width_mm / g - 1e-9)))
    if wc % 2 == 0:
        wc += 1
    if wc * g < min_mm - 1e-9:
        wc = int(math.ceil(min_mm / g - 1e-9))
        if wc % 2 == 0:
            wc += 1
    return wc * g


def snap_pad_offset_ceil(off_mm, grid_mm):
    """Snappe a offset of pad (relatif to the reference component, she-same on a
    point of grille) at CEIL : ceil(off/g)*g. The pad colle thus to the grid same
    if the footprint amont not is not a multiple of the grid. The pad is then
    peint of floor to ceil of its edges : always 2N+1 cellules (impair)."""
    import math
    g = float(grid_mm)
    if g <= 0:
        return float(off_mm)
    return math.ceil(off_mm / g - 1e-9) * g
