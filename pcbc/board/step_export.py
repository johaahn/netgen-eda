"""Export STEP AP214 3D of the board (façon KiCad : solide extrudé + styles
de couleur) :

- la carte est un prisme extrudé du contour (Edge.Cuts) sur `thickness_mm`
  (défaut 1.6), les trous PTH (vias + pads traversants) et NPTH (cercles,
  slots, polygones) et les découpes internes sont des cavités traversantes ;
- avec `traces=True` : les pistes des couches top/bottom sont des volumes
  cuivre (épaisseur 35 µm, couleur cuivre — visible en impression 3D couleur
  ou comme texture), les vias sont des cylindres cuivre traversants ;
- avec `solder_mask=True` (vernis) : une fine couche de vernis (verte) recouvre
  chaque face avec les ouvertures de masque (pads + vias) ; `solder_mask=False`
  laisse le cuivre des pistes apparent (carte "sans vernis") ;
- chaque composant placé est un boîtier parallélépipédique (w_mm x h_mm x
  height_mm du footprint, défaut 1.5) posé sur la face top (z = épaisseur)
  ou bottom (z négatif), tourné de `rot` ;
- les faces recoivent une couleur via STYLED_ITEM (carte verte, cuivre,
  composants gris), comme l'export STEP de KiCad.

Pur stdlib, déterministe. -> `write_step(state, path)`.
"""

import math

_CU_MM = 0.035      # épaisseur cuivre standard
_MASK_MM = 0.02     # épaisseur de vernis (solder mask)


def _f(v):
    s = f"{float(v):.6f}"
    return s


def _signed_area(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def _ccw(poly):
    return list(poly) if _signed_area(poly) > 0 else list(reversed(poly))


def _circle_polygon(cx, cy, r, n=24):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _slot_polygon(cx, cy, w, l, angle_deg, n=8):
    a = math.radians(angle_deg)
    d = max(0.0, (l - w) / 2.0)
    ux, uy = math.cos(a), math.sin(a)
    px, py = -uy, ux
    pts = []
    for i in range(n + 1):  # demi-cercle extrémité +d
        t = math.pi * i / n
        off = -d + d * math.cos(t), d * math.sin(t)
        pts.append((cx + off[0] * ux + off[1] * px, cy + off[0] * uy + off[1] * py))
    for i in range(n + 1):  # demi-cercle extrémité -d
        t = math.pi * i / n
        off = d - d * math.cos(t), -d * math.sin(t)
        pts.append((cx + off[0] * ux + off[1] * px, cy + off[0] * uy + off[1] * py))
    return _ccw(pts)


class _StepBuilder:
    def __init__(self):
        self.entities = []

    def add(self, text):
        self.entities.append(f"#{len(self.entities) + 1}={text};")
        return len(self.entities)

    def point(self, p):
        return self.add(f"CARTESIAN_POINT('',({_f(p[0])},{_f(p[1])},{_f(p[2])}))")

    def direction(self, d):
        return self.add(f"DIRECTION('',({_f(d[0])},{_f(d[1])},{_f(d[2])}))")

    def style(self, name, r, g, b):
        colour = self.add(f"COLOUR_RGB('{name}',{_f(r)},{_f(g)},{_f(b)})")
        fill = self.add(f"FILL_AREA_STYLE('',(#{colour}))")
        ssf = self.add(f"SURFACE_STYLE_FILL_AREA(#{fill})")
        sss = self.add(f"SURFACE_SIDE_STYLE('',(#{ssf}))")
        ssu = self.add(f"SURFACE_STYLE_USAGE(.BOTH.,#{sss})")
        psa = self.add(f"PRESENTATION_STYLE_ASSIGNMENT((#{ssu}))")
        return psa

    def _loop_edges(self, loop3d):
        """loop3d : points 3D dans le sens de la boucle. Retourne (edge_loop, liste oriented_edges)."""
        n = len(loop3d)
        verts = [self.add(f"VERTEX_POINT('',#{self.point(p)})") for p in loop3d]
        oes = []
        for i in range(n):
            p0, p1 = loop3d[i], loop3d[(i + 1) % n]
            d = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            line = self.add(f"LINE('',#{self.point(p0)},#{self.direction(d)})")
            edge = self.add(f"EDGE_CURVE('',#{verts[i]},#{verts[(i + 1) % n]},#{line},.T.)")
            oes.append(self.add(f"ORIENTED_EDGE('',*,*,#{edge},.T.)"))
        loop = self.add(f"EDGE_LOOP('',({','.join('#' + str(e) for e in oes)}))")
        return loop

    def face(self, loop3d, holes3d=(), style_psa=None, name=""):
        """Face planaire : loop3d orienté CCW vu de l'extérieur (normale sortante),
        holes3d : boucles de trous (CCW en XY projeté), style_psa : PRESENTATION_STYLE_ASSIGNMENT."""
        nx = sum((loop3d[i][1] - loop3d[(i + 1) % len(loop3d)][1]) *
                 (loop3d[i][2] + loop3d[(i + 1) % len(loop3d)][2]) for i in range(len(loop3d)))
        ny = sum((loop3d[i][2] - loop3d[(i + 1) % len(loop3d)][2]) *
                 (loop3d[i][0] + loop3d[(i + 1) % len(loop3d)][0]) for i in range(len(loop3d)))
        nz = sum((loop3d[i][0] - loop3d[(i + 1) % len(loop3d)][0]) *
                 (loop3d[i][1] + loop3d[(i + 1) % len(loop3d)][1]) for i in range(len(loop3d)))
        p0 = loop3d[0]
        p1 = loop3d[1]
        ap = self.add(f"AXIS2_PLACEMENT_3D('',#{self.point(p0)},#{self.direction((nx, ny, nz))},"
                      f"#{self.direction((p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]))})")
        plane = self.add(f"PLANE('{name}',#{ap})")
        outer = self.add(f"FACE_OUTER_BOUND('',#{self._loop_edges(loop3d)},.T.)")
        bounds = [outer]
        for h in holes3d:
            bounds.append(self.add(f"FACE_BOUND('',#{self._loop_edges(list(reversed(h)))},.T.)"))
        face = self.add(f"ADVANCED_FACE('{name}',#{plane},({','.join('#' + str(b) for b in bounds)}),.T.)")
        if style_psa is not None:
            self.add(f"STYLED_ITEM('',(#{style_psa}),#{face})")
        return face

    def prism(self, outer_xy, z0, z1, holes_xy=(), style_psa=None, name=""):
        """Solide = prisme extrudé : outer_xy CCW, trous traversants holes_xy (CCW)."""
        outer = _ccw([(float(p[0]), float(p[1])) for p in outer_xy])
        holes = [_ccw([(float(p[0]), float(p[1])) for p in h]) for h in holes_xy]
        faces = []
        top = [(x, y, z1) for x, y in outer]
        top_holes = [[(x, y, z1) for x, y in h] for h in holes]
        faces.append(self.face(top, top_holes, style_psa, name))
        bot = [(x, y, z0) for x, y in reversed(outer)]
        bot_holes = [[(x, y, z0) for x, y in reversed(h)] for h in holes]
        faces.append(self.face(bot, bot_holes, style_psa, name))
        n = len(outer)
        for i in range(n):  # parois extérieures (normale sortante pour boucle CCW)
            p0, p1 = outer[i], outer[(i + 1) % n]
            faces.append(self.face([(p0[0], p0[1], z0), (p1[0], p1[1], z0),
                                    (p1[0], p1[1], z1), (p0[0], p0[1], z1)], (), style_psa, name))
        for h in holes:  # parois des trous (normale vers le vide)
            m = len(h)
            for i in range(m):
                p0, p1 = h[i], h[(i + 1) % m]
                faces.append(self.face([(p0[0], p0[1], z0), (p1[0], p1[1], z0),
                                        (p1[0], p1[1], z1), (p0[0], p0[1], z1)], (), style_psa, name))
        shell = self.add(f"CLOSED_SHELL('{name}',({','.join('#' + str(f) for f in faces)}))")
        return self.add(f"MANIFOLD_SOLID_BREP('{name}',#{shell})")


def _hole_loops(state):
    """Boucles CCW des trous traversants : vias, pads THT, NPTH (cercles, slots, polygones)."""
    from .drc import _pad_positions
    from .geometry import cutout_polygons, npth_absolute_points
    board = state.data["board"]
    loops = []
    for name in sorted(state.data["routing"]["nets"]):
        for via in state.data["routing"]["nets"][name].get("vias", []):
            r = float(via.get("drill_mm", 0.3)) / 2.0
            loops.append(_circle_polygon(float(via["x"]), float(via["y"]), r))
    for ref, entry in sorted(state.data["placement"].items()):
        for pad in _pad_positions(ref, entry):
            if "drill_mm" in pad:
                loops.append(_circle_polygon(pad["x"], pad["y"], float(pad["drill_mm"]) / 2.0))
    for hole in board.get("npth") or []:
        shape = hole.get("shape", {})
        if shape.get("type") == "circle":
            loops.append(_circle_polygon(float(hole["x"]), float(hole["y"]),
                                         float(shape["diameter_mm"]) / 2.0))
        elif shape.get("type") == "slot":
            loops.append(_slot_polygon(float(hole["x"]), float(hole["y"]),
                                       float(shape["width_mm"]), float(shape["length_mm"]),
                                       float(shape.get("angle", 0.0))))
        else:
            pts = npth_absolute_points(hole) or []
            if len(pts) >= 3:
                loops.append(_ccw(pts))
    for cut in cutout_polygons(board):
        if len(cut) >= 3:
            loops.append(_ccw(cut))
    return loops


def _rect_at(cx, cy, w, l, angle_deg):
    """Rectangle CCW de w x l centré en (cx, cy), tourné de angle_deg."""
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    rect = []
    for dx, dy in ((-w / 2, -l / 2), (w / 2, -l / 2), (w / 2, l / 2), (-w / 2, l / 2)):
        rect.append((cx + dx * c - dy * s, cy + dx * s + dy * c))
    return _ccw(rect)


def _trace_solids(b, state, thickness, copper):
    """Solides cuivre : pistes des couches externes top/bottom (boîtes de
    largeur width_mm, alias L1/Ln acceptés) + vias."""
    from .drc import layer_index, layer_order
    order = layer_order(state)
    solids = []
    for name in sorted(state.data["routing"]["nets"]):
        entry = state.data["routing"]["nets"][name]
        for seg in entry.get("segments", []):
            idx = layer_index(state, seg.get("layer", "top"))
            if idx != 0 and idx != len(order) - 1:
                continue  # couche interne : pas de cuivre apparent en surface
            (x1, y1), (x2, y2) = seg["from"], seg["to"]
            w = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
            length = math.hypot(x2 - x1, y2 - y1) + w
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
            rect = _rect_at((x1 + x2) / 2, (y1 + y2) / 2, w, length, ang)
            if idx == 0:
                solids.append(b.prism(rect, thickness, thickness + _CU_MM, (), copper, f"trace_{name}"))
            else:
                solids.append(b.prism(rect, -_CU_MM, 0.0, (), copper, f"trace_{name}"))
        for via in entry.get("vias", []):
            r = float(via.get("pad_mm", 0.6)) / 2.0
            loop = _circle_polygon(float(via["x"]), float(via["y"]), r)
            solids.append(b.prism(loop, 0.0, thickness, (), copper, f"via_{name}"))
    return solids


def _mask_solids(b, state, thickness, mask_style):
    """Couches de vernis (solder mask) top/bottom avec ouvertures pads + vias."""
    from .fab import _mask_opening_circles
    from .geometry import outline_polygon
    outer = outline_polygon(state.data["board"])
    solids = []
    for layer, z0, z1 in (("top", thickness + _CU_MM, thickness + _CU_MM + _MASK_MM),
                           ("bottom", -_CU_MM - _MASK_MM, -_CU_MM)):
        holes = [_circle_polygon(x, y, d / 2.0)
                 for x, y, d in _mask_opening_circles(state, layer)]
        solids.append(b.prism(outer, z0, z1, holes, mask_style, f"mask_{layer}"))
    return solids


def _component_box(entry):
    """Rectangle (CCW) du boîtier + plage z, d'après le placement."""
    fp = entry.get("footprint") or {}
    w = float(fp.get("w_mm", 2.0))
    h = float(fp.get("h_mm", 2.0))
    height = float(fp.get("height_mm", 1.5))
    rot = math.radians(float(entry.get("rot", 0)))
    c, s = math.cos(rot), math.sin(rot)
    cx, cy = float(entry["x"]), float(entry["y"])
    rect = []
    for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        rect.append((cx + dx * c - dy * s, cy + dx * s + dy * c))
    if entry.get("layer", "top") == "bottom":
        return _ccw(rect), -height, 0.0
    return _ccw(rect), None, height  # z0/z1 relatifs : top -> [épaisseur, épaisseur+height]


def write_step(state, path, include_components=True, traces=True, solder_mask=True):
    """Écrit le modèle STEP AP214 3D de la carte dans `path`.
    `traces` : pistes cuivre top/bottom + vias en volumes cuivre couleur cuivre.
    `solder_mask` : couche de vernis par face (avec ouvertures pads/vias) ;
    à False le cuivre des pistes reste apparent (carte sans vernis).
    Retourne le chemin écrit."""
    from .geometry import outline_polygon
    board = state.data["board"]
    thickness = float(board.get("thickness_mm", 1.6))
    b = _StepBuilder()
    green = b.style("board_green", 0.0, 0.35, 0.10)
    mask_green = b.style("mask_green", 0.0, 0.27, 0.08)
    copper = b.style("copper", 0.72, 0.45, 0.20)
    gray = b.style("component_gray", 0.65, 0.65, 0.65)
    outer = outline_polygon(board)
    solids = [b.prism(outer, 0.0, thickness, _hole_loops(state), green, "board")]
    if solder_mask:
        solids += _mask_solids(b, state, thickness, mask_green)
    if traces:
        solids += _trace_solids(b, state, thickness, copper)
    if include_components:
        for ref, entry in sorted(state.data["placement"].items()):
            rect, z0, z1 = _component_box(entry)
            if z0 is None:
                z0, z1 = thickness, thickness + z1
            solids.append(b.prism(rect, z0, z1, (), gray, ref))
    # --- en-tête AP214 + produit ---
    app = b.add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
    b.add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app})")
    pctx = b.add(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
    prod = b.add(f"PRODUCT('board','pcbc board','',(#{pctx}))")
    pdf = b.add(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
    pd = b.add(f"PRODUCT_DEFINITION('design','',#{pdf},#{pctx})")
    pds = b.add(f"PRODUCT_DEFINITION_SHAPE('','',#{pd})")
    origin = b.point((0.0, 0.0, 0.0))
    axis = b.add(f"AXIS2_PLACEMENT_3D('',#{origin},#{b.direction((0, 0, 1))},#{b.direction((1, 0, 0))})")
    abr = b.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('board',(#{axis},"
                f"{','.join('#' + str(s) for s in solids)}),#{pctx})")
    b.add(f"SHAPE_DEFINITION_REPRESENTATION(#{pds},#{abr})")
    header = [
        "ISO-10303-21;",
        "HEADER;",
        "FILE_DESCRIPTION((''),'2;1');",
        "FILE_NAME('board.step','2000-01-01T00:00:00',('pcbc'),('netgen-eda'),'pcbc','pcbc','');",
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));",
        "ENDSEC;",
        "DATA;",
    ]
    content = "\n".join(header + b.entities + ["ENDSEC;", "END-ISO-10303-21;", ""])
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return path
