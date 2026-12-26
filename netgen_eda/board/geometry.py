"""Géométrie du contour de carte (Edge.Cuts) et des trous non métallisés (NPTH).

Conventions (comme KiCad / Altium / EAGLE) :
- le contour est un polygone fermé de points [x, y] en mm, origine en haut à
  gauche ; sans `outline` explicite, la carte est le rectangle
  width_mm x height_mm ;
- un trou NPTH est décrit par une `shape` :
  - `{"type": "circle", "diameter_mm": d}` : trou rond ;
  - `{"type": "slot", "width_mm": w, "length_mm": l, "angle": a}` : trou
    oblong (capsule), `length_mm` = longueur totale, `angle` en degrés ;
  - `{"type": "polygon", "points": [[x, y], ...]}` : forme quelconque,
    points relatifs à (x, y) du trou.
"""

import math

_EPS = 1e-9


def outline_polygon(board):
    """Polygone fermé du contour de carte (liste de (x, y))."""
    pts = board.get("outline")
    if pts:
        poly = [(float(x), float(y)) for x, y in pts]
        if len(poly) >= 3:
            return poly
    w, h = float(board["width_mm"]), float(board["height_mm"])
    return [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]


def polygon_bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def point_in_polygon(x, y, poly):
    """Ray casting ; un point sur le bord est considéré dedans."""
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        if dist_point_segment(x, y, ax, ay, bx, by) < _EPS:
            return True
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
    return inside


def dist_point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < _EPS:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def dist_point_polygon(px, py, poly):
    """Distance au bord du polygone (0 si le point est dedans ou dessus)."""
    if point_in_polygon(px, py, poly):
        return 0.0
    n = len(poly)
    return min(
        dist_point_segment(px, py, poly[i][0], poly[i][1], poly[(i + 1) % n][0], poly[(i + 1) % n][1])
        for i in range(n)
    )


def signed_dist_point_polygon(px, py, poly):
    """Distance signée au contour : > 0 dedans, < 0 dehors, 0 sur le bord."""
    d = dist_point_polygon(px, py, poly)
    return d if point_in_polygon(px, py, poly) else -d


def dist_point_box(px, py, box):
    """Distance d'un point à une boîte (x0, y0, x1, y1) ; 0 si dedans."""
    x0, y0, x1, y1 = box
    dx = max(x0 - px, 0.0, px - x1)
    dy = max(y0 - py, 0.0, py - y1)
    return math.hypot(dx, dy)


def inside_board(state, x, y, margin=0.0):
    """Vrai si (x, y) est dans le contour de carte avec une marge `margin`."""
    poly = outline_polygon(state.data["board"])
    return signed_dist_point_polygon(float(x), float(y), poly) >= margin - _EPS


def npth_shapes(board):
    return board.get("npth") or []


def npth_absolute_points(hole):
    """Points absolus du polygone d'un trou polygon, sinon None."""
    shape = hole.get("shape", {})
    if shape.get("type") == "polygon":
        return [(hole["x"] + float(px), hole["y"] + float(py)) for px, py in shape["points"]]
    return None


def npth_bbox(hole):
    """Boîte englobante d'un trou NPTH."""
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
    """Segment central (centre à centre) d'un slot : (ax, ay, bx, by)."""
    x, y = float(hole["x"]), float(hole["y"])
    shape = hole["shape"]
    w = float(shape["width_mm"])
    l = float(shape["length_mm"])
    a = math.radians(float(shape.get("angle", 0.0)))
    d = max(0.0, (l - w) / 2.0)
    dx, dy = math.cos(a) * d, math.sin(a) * d
    return (x - dx, y - dy, x + dx, y + dy)


def signed_dist_to_npth(hole, px, py):
    """Distance signée au trou NPTH : > 0 dehors du trou, < 0 dedans."""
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
    """Liste de cercles (x, y, r) approximant le trou pour le routeur.

    Cercle -> un seul cercle ; slot -> cercles le long de l'axe ; polygone ->
    cercles le long de chaque arête.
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
