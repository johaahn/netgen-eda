"""Géométrie du contour de carte (Edge.Cuts), découpes internes et trous NPTH.

Conventions (comme KiCad / Altium / EAGLE) :
- le contour `board.outline` est une liste fermée d'éléments, en mm, origine en
  haut à gauche : des points `[x, y]` (ligne depuis le point précédent) ou des
  arcs `{"arc": {"to": [x, y], "center": [cx, cy], "clockwise": true}}` (arc
  depuis le point précédent jusqu'à `to`, autour de `center`) ; sans `outline`,
  la carte est le rectangle width_mm x height_mm ;
- `board.cutouts` : découpes internes (polygones [x, y] absolus, ex. encoche de
  connecteur) — contourées sur Edge.Cuts comme le bord, mais non perçées ;
- un trou NPTH est décrit par une `shape` :
  - `{"type": "circle", "diameter_mm": d}` : trou rond ;
  - `{"type": "slot", "width_mm": w, "length_mm": l, "angle": a}` : trou
    oblong (capsule), `length_mm` = longueur totale, `angle` en degrés ;
  - `{"type": "polygon", "points": [[x, y], ...]}` : forme quelconque,
    points relatifs à (x, y) du trou.
"""

import math

_EPS = 1e-9


def _norm_point(p):
    return (float(p[0]), float(p[1]))


def outline_elements(board):
    """Contour sous forme d'éléments ordonnés :
    ("line", (x0, y0), (x1, y1)) ou ("arc", (x0, y0), (x1, y1), (cx, cy), cw)."""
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
                raise ValueError("outline: un arc doit suivre un point de départ")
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
    """Échantillonne un arc (sans p0, avec p1) en points intermédiaires."""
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


def outline_polygon(board, step_deg=5.0):
    """Contour aplati en polygone de points (arcs échantillonnés) — DRC/rendu."""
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
    return poly


def polygon_bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def polygon_centroid(poly):
    """Centroïde surfacique d'un polygone (formule du shoelace) ; repli sur la
    moyenne des sommets si l'aire est nulle. Utilisé comme barycentre de départ
    du placement automatique quand la carte a un contour complexe."""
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
    """Aire signée (shoelace) : > 0 si le polygone est orienté anti-horaire."""
    n = len(poly)
    a = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def nearest_outline_point(board, x, y, cutout=None):
    """Effet magnétique générique : point du contour le plus proche de (x, y)
    (position approximative) + normale sortante en degrés en ce point.
    Marche sur TOUTE forme de contour (rectangle, polygone, anneau...).
    `cutout=None` -> contour principal ; `cutout=i` -> découpe interne n°i
    (la normale pointe alors vers l'intérieur de la découpe)."""
    if cutout is None:
        poly = outline_polygon(board)
        flip = False
    else:
        poly = cutout_polygons(board)[cutout]
        flip = True
    n = len(poly)
    if n < 2:
        raise ValueError("nearest_outline_point: contour vide")
    # orientation du polygone par aire signée : pour un contour CCW (aire > 0),
    # la normale sortante de l'arête (dx, dy) est (dy, -dx)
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
                nx, ny = -nx, -ny                # découpe : normale vers l'intérieur du trou
            best = (d, px, py, f, math.degrees(math.atan2(ny, nx)) % 360.0)
    _d, px, py, _f, normal = best
    return (px, py), normal


def outline_point_at(board, t=0.0, cutout=None):
    """Point du contour à la fraction `t` (0..1) de son périmètre, avec la normale
    sortante en degrés. `cutout=None` -> contour principal ; `cutout=i` -> découpe
    interne n°i (la normale pointe alors vers l'intérieur de la découpe, là où
    se pose un connecteur d'encoche)."""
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
        raise ValueError("outline_point_at: périmètre nul")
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
            nx, ny = dy / ln, -dx / ln  # à droite du sens de parcours
            if polygon_signed_area(poly) < 0:
                nx, ny = -nx, -ny
            if flip:
                nx, ny = -nx, -ny
            return (px, py), math.degrees(math.atan2(ny, nx))
        d -= seg
    raise ValueError("outline_point_at: point non trouvé")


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
    n = len(poly)
    d = min(
        dist_point_segment(px, py, poly[i][0], poly[i][1], poly[(i + 1) % n][0], poly[(i + 1) % n][1])
        for i in range(n)
    )
    return d if point_in_polygon(px, py, poly) else -d


def dist_point_box(px, py, box):
    """Distance d'un point à une boîte (x0, y0, x1, y1) ; 0 si dedans."""
    x0, y0, x1, y1 = box
    dx = max(x0 - px, 0.0, px - x1)
    dy = max(y0 - py, 0.0, py - y1)
    return math.hypot(dx, dy)


def cutout_polygons(board):
    """Polygones des découpes internes (coordonnées absolues)."""
    return [[_norm_point(p) for p in cut] for cut in (board.get("cutouts") or [])]


def inside_board(state, x, y, margin=0.0):
    """Vrai si (x, y) est dans le contour de carte, hors des découpes internes,
    avec une marge `margin` par rapport aux bords."""
    board = state.data["board"]
    d = signed_dist_point_polygon(float(x), float(y), outline_polygon(board))
    for cut in cutout_polygons(board):
        d = min(d, -signed_dist_point_polygon(float(x), float(y), cut))
    return d >= margin - _EPS


def polygon_circle_obstacles(poly, step_mm=0.2):
    """Cercles (x, y, r) le long du bord d'un polygone (obstacle routeur)."""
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
    """Contour polygonal d'un trou oblong (capsule) en coordonnées absolues."""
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


def board_grid_mm(board):
    """Grille unique et fixe de la carte. Par défaut 0,05 mm (placeholder) ;
    l'opérateur pose la grille fixe visée, typiquement 0,025 mm (25 um), via
    board.grid_mm."""
    return float(board.get("grid_mm") or 0.05)


def snap_width_2n1(width_mm, grid_mm, min_mm=0.0):
    """Snappe une largeur de piste au multiple IMPAIR 2N+1 de la grille, au CEIL
    (jamais sous max(min_mm, width_mm demandé)) : ceil(w/g), +1 si pair.
    Retourne la largeur snappée."""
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
    """Snappe un offset de pad (relatif à la référence composant, elle-même sur un
    point de grille) au CEIL : ceil(off/g)*g. Le pad colle ainsi à la grille même
    si l'empreinte amont n'est pas un multiple de la grille. Le pad est ensuite
    peint de floor à ceil de ses bords : toujours 2N+1 cellules (impair)."""
    import math
    g = float(grid_mm)
    if g <= 0:
        return float(off_mm)
    return math.ceil(off_mm / g - 1e-9) * g
