import html
import math

_LAYER_COLORS = {
    "top": "#d42a2a",
    "bottom": "#2a6fd4",
    "outline": "#222222",
    "keepout": "#ffcccc",
    "component": "#2a2a2a",
    "component_fill": "#eeeeee",
    "via": "#7a3fd4",
}
# couches internes 4L/6L/8L : L1 = top, Ln = bottom, internes enchaînées
_INNER_SVG = ["#2ea043", "#e6a023", "#5a5ac8", "#c857c8", "#3fb0ac", "#b08040"]


def layer_color_svg(state, layer):
    """Couleur SVG d'une couche : top/bottom -> leurs couleurs, L1/Ln -> idem,
    internes L2.. -> palette enchaînée."""
    from .drc import layer_order, layer_index
    order = layer_order(state)
    if layer in _LAYER_COLORS:
        return _LAYER_COLORS[layer]
    try:
        idx = layer_index(state, layer)
    except Exception:
        return "#c85ac8"
    if idx == 0:
        return _LAYER_COLORS["top"]
    if idx == len(order) - 1:
        return _LAYER_COLORS["bottom"]
    return _INNER_SVG[(idx - 1) % len(_INNER_SVG)]


def render_svg(state, path=None, scale=5.0, show_keep_out=True, layers=None,
               show_violations=False):
    """Rendu SVG of the board (outline, zones interdites, components, traces, vias).

    Pur stdlib : utile for the inspection visuelle and for nourrir a model
    vision (analyse of image of the board after conversion SVG -> PNG).
    `layers=None` : fusion de TOUTES les couches, couleur par couche (du fond
    vers le haut). `layers=["top"]` / `["bottom", "L2"]` : filtre — seules ces
    couches sont dessinées (vias toujours dessinés, ils traversent).
    `show_violations=True` : cercles de violations DRC par-dessus (rouge = erreur,
    orange = warning) avec `<title>` = règle + message.
    """
    from .geometry import cutout_polygons, outline_polygon, npth_absolute_points
    board = state.data["board"]
    w, h = float(board["width_mm"]), float(board["height_mm"])
    W, H = w * scale, h * scale
    poly = outline_polygon(board)
    d = "M" + " L".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in poly) + " Z"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" '
        f'viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<path d="{d}" fill="none" stroke="{_LAYER_COLORS["outline"]}" '
        f'stroke-width="{scale * 0.3:.1f}"/>',
    ]
    for cut in cutout_polygons(board):
        cd = "M" + " L".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in cut) + " Z"
        parts.append(
            f'<path d="{cd}" fill="#ffffff" stroke="{_LAYER_COLORS["outline"]}" '
            f'stroke-width="{scale * 0.3:.1f}"/>'
        )
    for hole in board.get("npth") or []:
        hx, hy = float(hole["x"]) * scale, float(hole["y"]) * scale
        shape = hole.get("shape", {})
        stype = shape.get("type", "circle")
        if stype == "circle":
            r = float(shape["diameter_mm"]) * scale / 2.0
            parts.append(
                f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{r:.1f}" fill="#ffffff" '
                f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}"/>'
            )
        elif stype == "slot":
            sw = float(shape["width_mm"]) * scale
            sl = float(shape["length_mm"]) * scale
            ang = float(shape.get("angle", 0.0))
            parts.append(
                f'<rect x="{hx - sl / 2:.1f}" y="{hy - sw / 2:.1f}" width="{sl:.1f}" '
                f'height="{sw:.1f}" rx="{sw / 2:.1f}" fill="#ffffff" '
                f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}" '
                f'transform="rotate({ang:.1f} {hx:.1f} {hy:.1f})"/>'
            )
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                pstr = " ".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in pts)
                parts.append(
                    f'<polygon points="{pstr}" fill="#ffffff" '
                    f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}"/>'
                )
    if show_keep_out:
        for zone in state.data["constraints"]["keep_out"]:
            parts.append(
                f'<rect x="{zone["x0"] * scale:.1f}" y="{zone["y0"] * scale:.1f}" '
                f'width="{(zone["x1"] - zone["x0"]) * scale:.1f}" '
                f'height="{(zone["y1"] - zone["y0"]) * scale:.1f}" '
                f'fill="{_LAYER_COLORS["keepout"]}" fill-opacity="0.6"/>'
            )
    for pname, plane in sorted(state.data.get("planes", {}).items()):
        from .planes import plane_region_polygon
        if layers is not None and plane.get("layer", "bottom") not in {str(x) for x in layers}:
            continue
        poly = plane_region_polygon(plane, board)
        color = layer_color_svg(state, plane.get("layer", "bottom"))
        d = "M" + " L".join(f"{px * scale:.1f} {py * scale:.1f}" for px, py in poly) + " Z"
        cx = sum(p[0] for p in poly) / len(poly) * scale
        cy = sum(p[1] for p in poly) / len(poly) * scale
        parts.append(
            f'<path d="{d}" fill="{color}" fill-opacity="0.15" stroke="{color}" stroke-width="0.5">'
            f'<title>plan {html.escape(pname)} ({html.escape(plane["net"])}, {plane.get("layer", "bottom")})</title></path>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{cy:.1f}" '
            f'font-size="{scale:.1f}" text-anchor="middle" fill="{color}" fill-opacity="0.7">'
            f'{html.escape(pname)}</text>'
        )
    from .drc import layer_order
    wanted = None if layers is None else {str(x) for x in layers}
    draw_order = list(reversed(layer_order(state)))  # fond -> haut
    for layer in draw_order:
        if wanted is not None and layer not in wanted:
            continue
        for name, entry in state.data["routing"]["nets"].items():
            for seg in entry.get("segments", []):
                if seg.get("layer", "top") != layer:
                    continue
                (x1, y1), (x2, y2) = seg["from"], seg["to"]
                width = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
                parts.append(
                    f'<line x1="{x1 * scale:.1f}" y1="{y1 * scale:.1f}" '
                    f'x2="{x2 * scale:.1f}" y2="{y2 * scale:.1f}" '
                    f'stroke="{layer_color_svg(state, layer)}" stroke-width="{width * scale:.1f}" '
                    f'stroke-linecap="round"><title>{html.escape(name)} ({html.escape(layer)})</title></line>'
                )
    for name, entry in state.data["routing"]["nets"].items():
        for via in entry.get("vias", []):
            pad = float(via.get("pad_mm", 0.6))
            parts.append(
                f'<circle cx="{via["x"] * scale:.1f}" cy="{via["y"] * scale:.1f}" '
                f'r="{pad * scale / 2:.1f}" fill="{_LAYER_COLORS["via"]}">'
                f'<title>via {html.escape(name)}</title></circle>'
            )
    for ref, entry in state.data["placement"].items():
        fp = entry.get("footprint") or {}
        fw, fh = float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))
        rot = float(entry.get("rot", 0)) % 360
        if rot % 90 == 0:
            if rot % 180 != 0:
                fw, fh = fh, fw
        elif rot != 0:
            r = math.radians(rot)
            c, s = abs(math.cos(r)), abs(math.sin(r))
            fw, fh = fw * c + fh * s, fw * s + fh * c
        x, y = float(entry["x"]) * scale - fw * scale / 2, float(entry["y"]) * scale - fh * scale / 2
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{fw * scale:.1f}" height="{fh * scale:.1f}" '
            f'fill="{_LAYER_COLORS["component_fill"]}" stroke="{_LAYER_COLORS["component"]}" '
            f'stroke-width="{scale * 0.2:.1f}" rx="{scale * 0.2:.1f}">'
            f'<title>{html.escape(ref)}</title></rect>'
        )
        parts.append(
            f'<text x="{float(entry["x"]) * scale:.1f}" y="{float(entry["y"]) * scale:.1f}" '
            f'font-size="{scale * 0.8:.1f}" text-anchor="middle" dominant-baseline="middle">'
            f'{html.escape(ref)}</text>'
        )
    if show_violations:
        from .drc import run_drc, _pad_positions
        for v in run_drc(state):
            col = "#dc1e1e" if v.severity == "error" else "#ff8c00"
            pts = []
            if v.x is not None and v.y is not None:
                pts.append((float(v.x), float(v.y)))
            elif v.net:
                pts += [(float(p["x"]), float(p["y"]))
                        for ref, e in state.data["placement"].items()
                        for p in _pad_positions(ref, e) if p.get("net") == v.net]
            elif v.ref and v.ref in state.data["placement"]:
                e = state.data["placement"][v.ref]
                pts.append((float(e["x"]), float(e["y"])))
            for (vx, vy) in pts[:8]:
                parts.append(
                    f'<circle cx="{vx * scale:.1f}" cy="{vy * scale:.1f}" r="{0.8 * scale:.1f}" '
                    f'fill="{col}" fill-opacity="0.85" stroke="#ffffff" stroke-width="{scale * 0.15:.1f}">'
                    f'<title>{html.escape(v.rule)} ({html.escape(v.severity)}): {html.escape(v.message)}</title></circle>'
                )
    parts.append("</svg>")
    svg = "\n".join(parts)
    if path is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    return svg


# ---------------------------------------------------------------------------
# Rendu PNG pur Python (zlib) — aucun dépendance externe, utilisable même
# quand le routage est incomplet (inspection visuelle du placement seul).
# ---------------------------------------------------------------------------

def _png_bytes(w, h, rgb):
    import struct as _struct
    import zlib as _zlib

    def chunk(tag, data):
        return (_struct.pack(">I", len(data)) + tag + data
                + _struct.pack(">I", _zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", _struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", _zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


class _Canvas:
    def __init__(self, w_mm, h_mm, scale):
        self.w = max(1, int(round(w_mm * scale)))
        self.h = max(1, int(round(h_mm * scale)))
        self.s = scale
        self.px = bytearray(self.w * self.h * 3)
        for i in range(self.w * self.h):
            self.px[i * 3] = 255
            self.px[i * 3 + 1] = 255
            self.px[i * 3 + 2] = 255

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i] = c[0]
            self.px[i + 1] = c[1]
            self.px[i + 2] = c[2]

    def blend(self, x, y, c, a):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            for k in range(3):
                self.px[i + k] = int(self.px[i + k] * (1 - a) + c[k] * a)

    def circle(self, cx, cy, r, c, fill=True, a=1.0):
        x0, x1 = int(cx - r) - 1, int(cx + r) + 2
        y0, y1 = int(cy - r) - 1, int(cy + r) + 2
        r2 = r * r
        for y in range(y0, y1):
            for x in range(x0, x1):
                d2 = (x - cx) ** 2 + (y - cy) ** 2
                if fill:
                    if d2 <= r2:
                        self.blend(x, y, c, a)
                else:
                    if r2 - r <= d2 <= r2 + r:
                        self.set(x, y, c)

    def line(self, x1, y1, x2, y2, width, c, a=1.0):
        r = max(1, width) / 2.0
        steps = max(1, int(math.hypot(x2 - x1, y2 - y1)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + t * (x2 - x1), y1 + t * (y2 - y1), r, c, fill=True, a=a)

    def poly(self, pts, c, fill=True, a=1.0):
        if not pts:
            return
        if fill:
            ys = [p[1] for p in pts]
            y0, y1 = int(min(ys)), int(max(ys))
            n = len(pts)
            for y in range(y0, y1 + 1):
                xs = []
                for i in range(n):
                    ax, ay = pts[i]
                    bx, by = pts[(i + 1) % n]
                    if (ay > y) != (by > y):
                        xs.append((bx - ax) * (y - ay) / (by - ay) + ax)
                xs.sort()
                for k in range(0, len(xs) - 1, 2):
                    for x in range(int(xs[k]), int(xs[k + 1]) + 1):
                        self.blend(x, y, c, a)
        else:
            n = len(pts)
            for i in range(n):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % n]
                self.line(ax, ay, bx, by, 2, c)

    def rect(self, x0, y0, x1, y1, c, fill=True, a=1.0):
        if fill:
            for y in range(int(y0), int(y1) + 1):
                for x in range(int(x0), int(x1) + 1):
                    self.blend(x, y, c, a)
        else:
            self.line(x0, y0, x1, y0, 2, c)
            self.line(x1, y0, x1, y1, 2, c)
            self.line(x1, y1, x0, y1, 2, c)
            self.line(x0, y1, x0, y0, 2, c)

    def save(self, path):
        with open(path, "wb") as f:
            f.write(_png_bytes(self.w, self.h, bytes(self.px)))


_PNG_LAYER_COLORS = {
    "top": (212, 42, 42), "L1": (212, 42, 42),
    "bottom": (42, 111, 212), "L4": (42, 111, 212),
    "L2": (46, 160, 67), "L3": (230, 160, 40),
    "inner": (90, 90, 200),
}
_PNG_INNER = [(46, 160, 67), (230, 160, 40), (90, 90, 200), (200, 90, 200),
              (63, 176, 172), (176, 128, 64), (120, 120, 120), (150, 150, 60)]


def _png_layer_color(state, layer):
    from .drc import layer_order, layer_index
    if layer in _PNG_LAYER_COLORS:
        return _PNG_LAYER_COLORS[layer]
    try:
        idx = layer_index(state, layer)
    except Exception:
        return _PNG_LAYER_COLORS["inner"]
    order = layer_order(state)
    if idx == 0:
        return _PNG_LAYER_COLORS["top"]
    if idx == len(order) - 1:
        return _PNG_LAYER_COLORS["bottom"]
    return _PNG_INNER[(idx - 1) % len(_PNG_INNER)]


def render_png(state, path, scale=10.0, highlight_nets=None, show_planes=True,
               ratsnest=False, view=None, layers=None, show_violations=False):
    """Rendu PNG of the board (outline, cutouts, plans, composants/pads, traces,
    vias) — pur stdlib, fonctionne aussi bien après placement qu'après un
    routage incomplet. `highlight_nets` : nets dont les segments sont dessinés
    en surbrillance (ex. nets en erreur DRC). `ratsnest` : lignes fines entre
    les pads de chaque net non routé / non connecté (à Baba).
    `layers=None` : fusion de TOUTES les couches, couleur par couche ;
    `layers=["bottom"]` / `["L1", "L2"]` : filtre — seules ces couches de
    traces/plans sont dessinées (vias toujours dessinés).
    `show_violations=True` : marqueurs DRC au-dessus (rouge = erreur, orange =
    warning ; cercle à (x,y) si coordonnées, sinon pads du net / centre du ref),
    et les nets en échec (net_routed/net_connectivity) ajoutés à la surbrillance."""
    from .geometry import cutout_polygons, outline_polygon, npth_absolute_points
    from .drc import _pad_positions, layer_order, run_drc
    board = state.data["board"]
    w, h = float(board["width_mm"]), float(board["height_mm"])
    ox, oy = 0.0, 0.0
    if view is not None:
        ox, oy = float(view[0]), float(view[1])
        w, h = float(view[2]) - ox, float(view[3]) - oy
    cv = _Canvas(w, h, scale)
    s = scale

    def X(px):
        return (px - ox) * s

    def Y(py):
        return (py - oy) * s
    order = layer_order(state)
    # plans en fond
    wanted = None if layers is None else {str(x) for x in layers}
    if show_planes:
        from .planes import plane_region_polygon
        for pname, plane in sorted(state.data.get("planes", {}).items()):
            if wanted is not None and plane.get("layer", "bottom") not in wanted:
                continue
            poly = plane_region_polygon(plane, board)
            if not poly:
                continue
            c = _png_layer_color(state, plane.get("layer", "bottom"))
            cv.poly([(X(p[0]), Y(p[1])) for p in poly], c, fill=True, a=0.18)
            cv.poly([(X(p[0]), Y(p[1])) for p in poly], c, fill=False)
    # cutouts + NPTH en blanc
    for cut in cutout_polygons(board):
        cv.poly([(X(p[0]), Y(p[1])) for p in cut], (255, 255, 255), fill=True, a=1.0)
        cv.poly([(X(p[0]), Y(p[1])) for p in cut], (34, 34, 34), fill=False)
    for hole in board.get("npth") or []:
        hx, hy = X(float(hole["x"])), Y(float(hole["y"]))
        shape = hole.get("shape", {})
        if shape.get("type", "circle") == "circle":
            r = float(shape["diameter_mm"]) * s / 2.0
            cv.circle(hx, hy, r, (255, 255, 255), fill=True)
            cv.circle(hx, hy, r, (34, 34, 34), fill=False)
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                cv.poly([(X(p[0]), Y(p[1])) for p in pts], (255, 255, 255), fill=True)
                cv.poly([(X(p[0]), Y(p[1])) for p in pts], (34, 34, 34), fill=False)
    # outline
    poly = outline_polygon(board)
    cv.poly([(X(p[0]), Y(p[1])) for p in poly], (34, 34, 34), fill=False)
    # violations DRC (pour inspection par un agent/LLM) : marqueurs + nets en échec
    violations = []
    if show_violations:
        violations = run_drc(state)
        hl = set(highlight_nets or [])
        hl |= {v.net for v in violations
               if v.rule in ("net_connectivity", "net_routed") and v.net}
    # traces par couche (du fond vers le haut : couches internes d'abord)
    hl = set(highlight_nets or []) | (hl if show_violations else set())
    for layer in reversed(order):
        if wanted is not None and layer not in wanted:
            continue
        c = _png_layer_color(state, layer)
        for name, entry in state.data["routing"]["nets"].items():
            for seg in entry.get("segments", []):
                if seg.get("layer", "top") != layer:
                    continue
                (x1, y1), (x2, y2) = seg["from"], seg["to"]
                width = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
                col = (255, 0, 255) if name in hl else c
                cv.line(X(x1), Y(y1), X(x2), Y(y2), max(1.5, width * s), col)
    # vias
    for name, entry in state.data["routing"]["nets"].items():
        for via in entry.get("vias", []):
            pad = float(via.get("pad_mm", 0.6))
            col = (255, 0, 255) if name in hl else (122, 63, 212)
            cv.circle(X(float(via["x"])), Y(float(via["y"])), pad * s / 2.0, col, fill=True)
    # ratsnest : lignes entre pads des nets non connectés (avant les composants,
    # pour rester visibles sous les boîtiers)
    if ratsnest:
        bad = {v.net for v in run_drc(state)
               if v.rule in ("net_connectivity", "net_routed") and v.net}
        for name in sorted(bad):
            pads = [p for ref, e in state.data["placement"].items()
                    for p in _pad_positions(ref, e) if p.get("net") == name]
            for p in pads[1:]:
                a = pads[0]
                cv.line(X(float(a["x"])), Y(float(a["y"])),
                        X(float(p["x"])), Y(float(p["y"])), 1.0, (255, 128, 0))
    # composants + pads
    for ref, entry in state.data["placement"].items():
        fp = entry.get("footprint") or {}
        fw, fh = float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))
        rot = float(entry.get("rot", 0)) % 360
        if rot % 90 == 0:
            if rot % 180 != 0:
                fw, fh = fh, fw
        elif rot != 0:
            r = math.radians(rot)
            c_, s_ = abs(math.cos(r)), abs(math.sin(r))
            fw, fh = fw * c_ + fh * s_, fw * s_ + fh * c_
        x, y = float(entry["x"]), float(entry["y"])
        cv.rect(X(x - fw / 2), Y(y - fh / 2), X(x + fw / 2), Y(y + fh / 2),
                (238, 238, 238), fill=True, a=1.0)
        cv.rect(X(x - fw / 2), Y(y - fh / 2), X(x + fw / 2), Y(y + fh / 2),
                (42, 42, 42), fill=False)
        for p in _pad_positions(ref, entry):
            ps = float(p.get("size_mm", 0.5))
            cv.circle(X(float(p["x"])), Y(float(p["y"])), ps * s / 2.0, (212, 168, 42), fill=True)
    # marqueurs de violations par-dessus tout
    if show_violations:
        for v in violations:
            col = (220, 30, 30) if v.severity == "error" else (255, 140, 0)
            r = max(2.0, 0.8 * s)
            pts = []
            if v.x is not None and v.y is not None:
                pts.append((float(v.x), float(v.y)))
            elif v.net:
                pts += [(float(p["x"]), float(p["y"]))
                        for ref, e in state.data["placement"].items()
                        for p in _pad_positions(ref, e) if p.get("net") == v.net]
            elif v.ref and v.ref in state.data["placement"]:
                e = state.data["placement"][v.ref]
                pts.append((float(e["x"]), float(e["y"])))
            for (vx, vy) in pts[:8]:
                cv.circle(X(vx), Y(vy), r, col, fill=True)
                cv.circle(X(vx), Y(vy), r, (255, 255, 255), fill=False)
    cv.save(path)
    return path


def render_drawing_svg(state, path=None, scale=5.0, margin_mm=18.0):
    """Dessin 2D coté de la carte vue de dessus (plan) : contour, découpes,
    trous NPTH, composants avec leur référence, et cotes X (largeur) et Y
    (hauteur) de l'encombrement de la carte avec flèches et cotes en mm.

    Pur stdlib. Retourne le SVG ; l'écrit dans `path` si fourni."""
    from .geometry import cutout_polygons, outline_polygon, polygon_bbox, npth_absolute_points
    board = state.data["board"]
    poly = outline_polygon(board)
    minx, miny, maxx, maxy = polygon_bbox(poly)
    dim_x = maxx - minx
    dim_y = maxy - miny
    m = margin_mm
    W = (maxx - minx + 2 * m) * scale
    H = (maxy - miny + 2 * m) * scale

    def X(px):
        return (px - minx + m) * scale

    def Y(py):
        return (py - miny + m) * scale

    def esc(s):
        return html.escape(str(s))

    dim_c = "#0a6cff"
    txt_c = "#222222"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" '
        f'viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<text x="{W / 2:.1f}" y="{m * scale * 0.55:.1f}" font-size="{scale * 1.6:.1f}" '
        f'text-anchor="middle" fill="{txt_c}" font-family="monospace">Vue de dessus — cotes en mm</text>',
    ]
    d = "M" + " L".join(f"{X(px):.1f},{Y(py):.1f}" for px, py in poly) + " Z"
    parts.append(f'<path d="{d}" fill="#e8f5e9" stroke="#222222" stroke-width="{scale * 0.25:.1f}"/>')
    for cut in cutout_polygons(board):
        cd = "M" + " L".join(f"{X(px):.1f},{Y(py):.1f}" for px, py in cut) + " Z"
        parts.append(f'<path d="{cd}" fill="#ffffff" stroke="#222222" stroke-width="{scale * 0.2:.1f}"/>')
    for hole in board.get("npth") or []:
        hx, hy = X(float(hole["x"])), Y(float(hole["y"]))
        shape = hole.get("shape", {})
        stype = shape.get("type", "circle")
        if stype == "circle":
            r = float(shape["diameter_mm"]) * scale / 2.0
            parts.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{r:.1f}" fill="#ffffff" '
                         f'stroke="#222222" stroke-width="{scale * 0.2:.1f}"/>')
        elif stype == "slot":
            sw = float(shape["width_mm"]) * scale
            sl = float(shape["length_mm"]) * scale
            ang = float(shape.get("angle", 0.0))
            parts.append(f'<rect x="{hx - sl / 2:.1f}" y="{hy - sw / 2:.1f}" width="{sl:.1f}" '
                         f'height="{sw:.1f}" rx="{sw / 2:.1f}" fill="#ffffff" stroke="#222222" '
                         f'stroke-width="{scale * 0.2:.1f}" transform="rotate({ang:.1f} {hx:.1f} {hy:.1f})"/>')
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                pstr = " ".join(f"{X(px):.1f},{Y(py):.1f}" for px, py in pts)
                parts.append(f'<polygon points="{pstr}" fill="#ffffff" stroke="#222222" '
                             f'stroke-width="{scale * 0.2:.1f}"/>')
    for ref, entry in sorted(state.data["placement"].items()):
        if entry.get("layer", "top") != "top":
            continue
        fp = entry.get("footprint") or {}
        fw, fh = float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))
        rot = float(entry.get("rot", 0)) % 360
        if rot % 90 == 0 and rot % 180 != 0:
            fw, fh = fh, fw
        x = X(float(entry["x"])) - fw * scale / 2
        y = Y(float(entry["y"])) - fh * scale / 2
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{fw * scale:.1f}" height="{fh * scale:.1f}" '
                     f'fill="#eeeeee" stroke="#2a2a2a" stroke-width="{scale * 0.15:.1f}"/>')
        parts.append(f'<text x="{X(float(entry["x"])):.1f}" y="{Y(float(entry["y"])):.1f}" '
                     f'font-size="{scale * 0.7:.1f}" text-anchor="middle" dominant-baseline="middle" '
                     f'fill="#2a2a2a" font-family="monospace">{esc(ref)}</text>')

    # --- cotes X (en dessous) et Y (à gauche) ---
    aw = scale * 1.2  # demi-longueur de la flèche
    y_dim = Y(maxy) + m * scale * 0.55
    x_dim = X(minx) - m * scale * 0.55
    parts.append(f'<line x1="{X(minx):.1f}" y1="{Y(maxy):.1f}" x2="{X(minx):.1f}" y2="{y_dim + aw:.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    parts.append(f'<line x1="{X(maxx):.1f}" y1="{Y(maxy):.1f}" x2="{X(maxx):.1f}" y2="{y_dim + aw:.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    parts.append(f'<line x1="{X(minx):.1f}" y1="{y_dim:.1f}" x2="{X(maxx):.1f}" y2="{y_dim:.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    for xx, sgn in ((X(minx), 1), (X(maxx), -1)):
        parts.append(f'<polygon points="{xx:.1f},{y_dim:.1f} '
                     f'{xx + sgn * aw:.1f},{y_dim - aw * 0.35:.1f} {xx + sgn * aw:.1f},{y_dim + aw * 0.35:.1f}" '
                     f'fill="{dim_c}"/>')
    parts.append(f'<text x="{(X(minx) + X(maxx)) / 2:.1f}" y="{y_dim + scale * 1.5:.1f}" '
                 f'font-size="{scale * 1.1:.1f}" text-anchor="middle" fill="{dim_c}" '
                 f'font-family="monospace">X = {dim_x:.2f} mm</text>')
    parts.append(f'<line x1="{X(minx):.1f}" y1="{Y(miny):.1f}" x2="{x_dim - aw:.1f}" y2="{Y(miny):.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    parts.append(f'<line x1="{X(minx):.1f}" y1="{Y(maxy):.1f}" x2="{x_dim - aw:.1f}" y2="{Y(maxy):.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    parts.append(f'<line x1="{x_dim:.1f}" y1="{Y(miny):.1f}" x2="{x_dim:.1f}" y2="{Y(maxy):.1f}" '
                 f'stroke="{dim_c}" stroke-width="{scale * 0.12:.1f}"/>')
    for yy, sgn in ((Y(miny), 1), (Y(maxy), -1)):
        parts.append(f'<polygon points="{x_dim:.1f},{yy:.1f} '
                     f'{x_dim - aw * 0.35:.1f},{yy + sgn * aw:.1f} {x_dim + aw * 0.35:.1f},{yy + sgn * aw:.1f}" '
                     f'fill="{dim_c}"/>')
    parts.append(f'<text x="{x_dim - scale * 1.5:.1f}" y="{(Y(miny) + Y(maxy)) / 2:.1f}" '
                 f'font-size="{scale * 1.1:.1f}" text-anchor="middle" fill="{dim_c}" '
                 f'font-family="monospace" transform="rotate(-90 {x_dim - scale * 1.5:.1f} '
                 f'{(Y(miny) + Y(maxy)) / 2:.1f})">Y = {dim_y:.2f} mm</text>')
    parts.append("</svg>")
    svg = "\n".join(parts)
    if path is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    return svg
