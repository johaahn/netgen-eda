"""Logo SVG (sous-ensemble Inkscape) -> polygones en mm pour la sérigraphie.

Sous-ensemble supporté : path (M/L/H/V/C/S/Q/T/A/Z), rect, circle, ellipse,
line, polyline, polygon, groupes avec transform (translate/scale/rotate/
matrix). Dégradés, filtres, <text>, <image>, <use> : ignorés avec warning.
L'axe Y du SVG est inversé (SVG y-down -> board y-up).
"""

import math
import re
import xml.etree.ElementTree as ET

_TOL_PX = 0.2  # tolérance d'aplatissement des courbes, en unités SVG

_NUM = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"


def _nums(s):
    return [float(m) for m in re.findall(_NUM, s)]


def _mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2,
            a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def parse_transform(s):
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not s:
        return m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", s):
        v = _nums(args)
        if name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            a = math.radians(v[0])
            ca, sa = math.cos(a), math.sin(a)
            t = (ca, sa, -sa, ca, 0, 0)
            if len(v) >= 3:
                t = _mat_mul(_mat_mul((1, 0, 0, 1, v[1], v[2]), t),
                             (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "matrix" and len(v) >= 6:
            t = tuple(v[:6])
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = _mat_mul(m, t)
    return m


def _flat_enough(pts):
    (x0, y0) = pts[0]
    (xn, yn) = pts[-1]
    dx, dy = xn - x0, yn - y0
    denom = dx * dx + dy * dy + 1e-9
    for p in pts[1:-1]:
        d = abs((p[0] - xn) * dy - (p[1] - yn) * dx)
        if d * d > _TOL_PX * _TOL_PX * denom:
            return False
    return True


def _flatten_cubic(p0, p1, p2, p3, out):
    stack = [(p0, p1, p2, p3)]
    while stack:
        seg = stack.pop()
        if _flat_enough(seg):
            out.append(seg[-1])
            continue
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = seg
        l = ((x0 + x1) / 2, (y0 + y1) / 2)
        h = ((x1 + x2) / 2, (y1 + y2) / 2)
        r = ((x2 + x3) / 2, (y2 + y3) / 2)
        lh = ((l[0] + h[0]) / 2, (l[1] + h[1]) / 2)
        hr = ((h[0] + r[0]) / 2, (h[1] + r[1]) / 2)
        m = ((lh[0] + hr[0]) / 2, (lh[1] + hr[1]) / 2)
        stack.append((m, hr, r, (x3, y3)))
        stack.append(((x0, y0), l, lh, m))


def _flatten_quad(p0, p1, p2, out):
    stack = [(p0, p1, p2)]
    while stack:
        seg = stack.pop()
        if _flat_enough(seg):
            out.append(seg[-1])
            continue
        (x0, y0), (x1, y1), (x2, y2) = seg
        l = ((x0 + x1) / 2, (y0 + y1) / 2)
        r = ((x1 + x2) / 2, (y1 + y2) / 2)
        m = ((l[0] + r[0]) / 2, (l[1] + r[1]) / 2)
        stack.append((m, r, (x2, y2)))
        stack.append(((x0, y0), l, m))


def _arc_to_points(x0, y0, rx, ry, phi, large, sweep, x1, y1, out):
    if rx == 0 or ry == 0:
        out.append((x1, y1))
        return
    phi = math.radians(phi)
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    c, s = math.cos(phi), math.sin(phi)
    x1p = c * dx + s * dy
    y1p = -s * dx + c * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        rx *= math.sqrt(lam)
        ry *= math.sqrt(lam)
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cxp = co * rx * y1p / ry
    cyp = -co * ry * x1p / rx
    cx = c * cxp - s * cyp + (x0 + x1) / 2
    cy = s * cxp + c * cyp + (y0 + y1) / 2
    def angle(ux, uy, vx, vy):
        dot = ux * vx + uy * vy
        n = math.hypot(ux, uy) * math.hypot(vx, vy)
        a = math.acos(max(-1.0, min(1.0, dot / n))) if n else 0.0
        if ux * vy - uy * vx < 0:
            a = -a
        return a
    th1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dth = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dth > 0:
        dth -= 2 * math.pi
    elif sweep and dth < 0:
        dth += 2 * math.pi
    n = max(2, int(abs(dth) / (2 * math.pi) * 72) + 1)
    for i in range(1, n + 1):
        t = th1 + dth * i / n
        px = c * rx * math.cos(t) - s * ry * math.sin(t) + cx
        py = s * rx * math.cos(t) + c * ry * math.sin(t) + cy
        out.append((px, py))


def _path_polygons(d, warnings):
    """Parse un attribut d de path -> liste de polygones (listes de points)."""
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|" + _NUM, d)
    polys = []
    cur = []
    x = y = 0.0
    sx = sy = 0.0
    i = 0
    cmd = None
    while i < len(tokens):
        t = tokens[i]
        if re.match(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                if len(cur) >= 3:
                    polys.append(cur)
                cur = []
                x, y = sx, sy
            continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            nx, ny = _nums(" ".join(tokens[i:i + 2]))
            i += 2
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            sx, sy = x, y
            if len(cur) >= 3:
                polys.append(cur)
            cur = [(x, y)]
            cmd = "l" if rel else "L"
        elif c == "L":
            nx, ny = _nums(" ".join(tokens[i:i + 2]))
            i += 2
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            cur.append((x, y))
        elif c == "H":
            (nx,) = _nums(tokens[i])
            i += 1
            x = x + nx if rel else nx
            cur.append((x, y))
        elif c == "V":
            (ny,) = _nums(tokens[i])
            i += 1
            y = y + ny if rel else ny
            cur.append((x, y))
        elif c == "C":
            v = _nums(" ".join(tokens[i:i + 6]))
            i += 6
            pts = [(x, y)]
            for k in range(0, 6, 2):
                px, py = v[k], v[k + 1]
                if rel:
                    px += x
                    py += y
                pts.append((px, py))
            flat = []
            _flatten_cubic(pts[0], pts[1], pts[2], pts[3], flat)
            cur.extend(flat)
            x, y = pts[3]
        elif c == "S":
            v = _nums(" ".join(tokens[i:i + 4]))
            i += 4
            # réflexion du point de contrôle précédent (approximation si autre cmd)
            p1 = (2 * x - cur[-1][0], 2 * y - cur[-1][1]) if cur else (x, y)
            p2 = (v[0] + x, v[1] + y) if rel else (v[0], v[1])
            p3 = (v[2] + x, v[3] + y) if rel else (v[2], v[3])
            flat = []
            _flatten_cubic((x, y), p1, p2, p3, flat)
            cur.extend(flat)
            x, y = p3
        elif c == "Q":
            v = _nums(" ".join(tokens[i:i + 4]))
            i += 4
            p1 = (v[0] + x, v[1] + y) if rel else (v[0], v[1])
            p2 = (v[2] + x, v[3] + y) if rel else (v[2], v[3])
            flat = []
            _flatten_quad((x, y), p1, p2, flat)
            cur.extend(flat)
            x, y = p2
        elif c == "T":
            v = _nums(" ".join(tokens[i:i + 2]))
            i += 2
            p1 = (2 * x - cur[-1][0], 2 * y - cur[-1][1]) if cur else (x, y)
            p2 = (v[0] + x, v[1] + y) if rel else (v[0], v[1])
            flat = []
            _flatten_quad((x, y), p1, p2, flat)
            cur.extend(flat)
            x, y = p2
        elif c == "A":
            v = _nums(" ".join(tokens[i:i + 7]))
            i += 7
            nx, ny = (x + v[5], y + v[6]) if rel else (v[5], v[6])
            _arc_to_points(x, y, v[0], v[1], v[2], int(v[3]), int(v[4]), nx, ny, cur)
            x, y = nx, ny
        else:
            i += 1
    if len(cur) >= 3:
        polys.append(cur)
    return polys


def _strip(tag):
    return tag.split("}")[-1]


def _unit_scale(width_attr, viewbox):
    """Facteur user-unit -> mm, déduit de l'attribut width (défaut px 96dpi)."""
    if width_attr:
        m = re.match(r"^\s*(" + _NUM + r")\s*([a-z%]*)$", width_attr)
        if m:
            val = float(m.group(1))
            unit = m.group(2) or "px"
            return {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72,
                    "pc": 25.4 / 6, "px": 25.4 / 96, "": 25.4 / 96}.get(unit, 25.4 / 96) * val
    return None


def svg_to_polygons(source, width_mm=None):
    """Parse un SVG (chemin ou texte XML) -> (polygones en mm, warnings).

    Origine en haut à gauche du viewBox, axe Y inversé (board y-up).
    width_mm : si donné, met à l'échelle pour que la largeur fasse width_mm.
    """
    warnings = []
    if source.lstrip()[:5] == "<?xml" or "<svg" in source[:500]:
        text = source
    else:
        with open(source, encoding="utf-8") as f:
            text = f.read()
    root = ET.fromstring(text)
    if _strip(root.tag) != "svg":
        raise ValueError("le fichier n'est pas un <svg>")
    vb = root.get("viewBox")
    if vb:
        v = _nums(vb)
        vx, vy, vw, vh = v[0], v[1], v[2], v[3]
    else:
        vw = float(_nums(root.get("width", "100"))[0])
        vh = float(_nums(root.get("height", "100"))[0])
        vx = vy = 0.0
    w_mm_natural = _unit_scale(root.get("width"), vb)
    unit_mm = (w_mm_natural / vw) if w_mm_natural else (25.4 / 96)
    scale = unit_mm
    if width_mm:
        scale = float(width_mm) / (vw * unit_mm)

    polys = []

    def walk(el, m):
        tag = _strip(el.tag)
        tm = _mat_mul(m, parse_transform(el.get("transform")))
        if tag in ("defs", "metadata", "style", "script", "title", "desc"):
            if tag in ("script",):
                warnings.append("élément <script> ignoré")
            return
        if tag in ("linearGradient", "radialGradient", "filter", "mask", "clipPath",
                   "pattern", "marker", "symbol"):
            return
        if tag in ("text", "tspan", "image", "use"):
            warnings.append(f"élément <{tag}> ignoré (non vectoriel simple)")
            return
        pts = None
        if tag == "path":
            pts = _path_polygons(el.get("d", ""), warnings)
        elif tag == "rect":
            x, y = float(_nums(el.get("x", "0"))[0] if el.get("x") else 0), float(_nums(el.get("y", "0"))[0] if el.get("y") else 0)
            w = float(_nums(el.get("width", "0"))[0])
            h = float(_nums(el.get("height", "0"))[0])
            if w > 0 and h > 0:
                pts = [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)]]
        elif tag == "circle":
            cx = float(_nums(el.get("cx", "0"))[0] if el.get("cx") else 0)
            cy = float(_nums(el.get("cy", "0"))[0] if el.get("cy") else 0)
            r = float(_nums(el.get("r", "0"))[0])
            if r > 0:
                pts = [[(cx + r * math.cos(2 * math.pi * i / 48),
                         cy + r * math.sin(2 * math.pi * i / 48)) for i in range(48)]]
        elif tag == "ellipse":
            cx = float(_nums(el.get("cx", "0"))[0] if el.get("cx") else 0)
            cy = float(_nums(el.get("cy", "0"))[0] if el.get("cy") else 0)
            rx = float(_nums(el.get("rx", "0"))[0])
            ry = float(_nums(el.get("ry", "0"))[0])
            if rx > 0 and ry > 0:
                pts = [[(cx + rx * math.cos(2 * math.pi * i / 48),
                         cy + ry * math.sin(2 * math.pi * i / 48)) for i in range(48)]]
        elif tag == "line":
            x1 = float(_nums(el.get("x1", "0"))[0]); y1 = float(_nums(el.get("y1", "0"))[0])
            x2 = float(_nums(el.get("x2", "0"))[0]); y2 = float(_nums(el.get("y2", "0"))[0])
            pts = [[(x1, y1), (x2, y2)]]
        elif tag in ("polyline", "polygon"):
            v = _nums(el.get("points", ""))
            p = [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]
            if tag == "polygon" and len(p) >= 3:
                pts = [p]
            elif len(p) == 2:
                pts = [p]
        if pts:
            for poly in pts:
                if len(poly) < 2:
                    continue
                out = [_apply(tm, px, py) for px, py in poly]
                # origine en bas à gauche du viewBox, axe Y inversé (board y-up), échelle mm
                mm = [((px - vx) * scale, (vy + vh - py) * scale) for px, py in out]
                if len(mm) >= 3:
                    polys.append(mm)
                elif len(mm) == 2:
                    polys.append(mm + [mm[-1]])
        for child in el:
            walk(child, tm)

    walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
    return polys, warnings


def place_logo(polys, x, y, rot=0.0):
    """Positionne les polygones du logo (origine bas-gauche) en (x, y) avec rotation."""
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for poly in polys:
        out.append([(x + px * ca - py * sa, y + px * sa + py * ca) for px, py in poly])
    return out
