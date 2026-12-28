import math
import os

from .drc import _pad_positions, run_drc

_SCALE = 10 ** 6  # format 4.6 in mm -> coordinates in 1e-6 mm


def _coord(v):
    return str(int(round(float(v) * _SCALE)))


def _aperture_number(apertures, shape, *dims):
    key = (shape,) + tuple(round(float(d), 6) for d in dims)
    if key not in apertures:
        apertures[key] = 10 + len(apertures)
    return apertures[key]


def _gerber_header(apertures, layer_name, function):
    lines = [
        "G04 pcbc board export*",
        "%MOMM*%",
        "%FSLAX46Y46*%",
        f"%TF.FileFunction,{function}*%",
        f"%TF.FilePolarity,Positive*%",
        f"%LPD*%",
        f"%TF.Part,Single*%",
        f"%TF.SameCoordinates,{layer_name}*%",
    ]
    for (shape, *dims), num in sorted(apertures.items(), key=lambda kv: kv[1]):
        if shape == "C":
            lines.append(f"%ADD{num}C,{dims[0]:.6f}*%")
        elif shape == "R":
            lines.append(f"%ADD{num}R,{dims[0]:.6f}X{dims[1]:.6f}*%")
    return lines


def _plane_draws(state, apertures, layer):
    """Dessine the plans of `layer` : region in polarity dark, anti-pads
    (zones of clearance) in polarity clear -> vrais holes in the copper."""
    from .drc import layer_index, layer_order, sync_plane_antipads
    from .planes import plane_region_polygon
    sync_plane_antipads(state)
    body = []
    order = layer_order(state)
    board = state.data["board"]
    for pname in sorted(state.data["planes"]):
        plane = state.data["planes"][pname]
        if plane["layer"] != layer:
            continue
        poly = plane_region_polygon(plane, board)
        body.append("%LPD*%")
        body.append("G36*")
        body.append(f"X{_coord(poly[0][0])}Y{_coord(poly[0][1])}D02*")
        for (px, py) in poly[1:]:
            body.append(f"X{_coord(px)}Y{_coord(py)}D01*")
        body.append(f"X{_coord(poly[0][0])}Y{_coord(poly[0][1])}D01*")
        body.append("G37*")
        if plane.get("antipads"):
            body.append("%LPC*%")
            for ap in sorted(plane["antipads"], key=lambda a: (a["x"], a["y"])):
                num = _aperture_number(apertures, "C", 2.0 * float(ap["r"]))
                body.append(f"D{num}*")
                body.append(f"X{_coord(ap['x'])}Y{_coord(ap['y'])}D03*")
            body.append("%LPD*%")
    return body


def _inner_copper_gerber(state, layer, cu_name):
    """Layer copper interne : ex. L2 -> In1.Cu.gbr (pistes + vias + plans)."""
    return _layer_gerber(state, layer, func="Inner")


def _stair_corner_triangles(segs):
    """Triangles of chanfrein 45° at corners to 90° of paths in escalier (same net,
    same layer, same width) : lissent the rendu gerber of traces in diagonale.
    Returns a list of triangles [(ax, ay), (bx, by), (cx, cy)]."""
    import math
    # Chain the segments by endpoints communes (points arrondis to 1e-6)
    def key(p):
        return (round(p[0], 6), round(p[1], 6))
    adj = {}
    for i, seg in enumerate(segs):
        adj.setdefault(key(seg["from"]), []).append((i, False))
        adj.setdefault(key(seg["to"]), []).append((i, True))
    used = [False] * len(segs)
    tris = []
    for i0, seg in enumerate(segs):
        if used[i0]:
            continue
        # marche the Chain from seg
        chain = [seg]
        used[i0] = True
        cur = key(seg["to"])
        while True:
            nxt = None
            for (j, is_to) in adj.get(cur, []):
                if not used[j]:
                    nxt = (j, is_to)
                    break
            if nxt is None:
                break
            j, is_to = nxt
            used[j] = True
            chain.append(segs[j])
            cur = key(segs[j]["to"]) if key(segs[j]["from"]) == cur else key(segs[j]["from"])
        # corners to 90° the long of the Chain
        for a, b in zip(chain, chain[1:]):
            # point common at deux segments
            common = None
            for p in (a["from"], a["to"]):
                if key(p) in (key(b["from"]), key(b["to"])):
                    common = p
            if common is None:
                continue
            d1 = (a["to"][0] - a["from"][0], a["to"][1] - a["from"][1])
            d2 = (b["to"][0] - b["from"][0], b["to"][1] - b["from"][1])
            l1 = math.hypot(*d1) or 1.0
            l2 = math.hypot(*d2) or 1.0
            u1 = (d1[0] / l1, d1[1] / l1)   # direction entrante (towards the corner)
            u2 = (d2[0] / l2, d2[1] / l2)   # direction sortante
            if abs(u1[0] * u2[0] + u1[1] * u2[1]) > 1e-9:
                continue  # not a corner to 90° (collinear or demi-tour)
            w = float(a.get("width_mm", 0.2))
            h = w / 2.0
            # triangle at corner : vertex + 2 points to w/2 the long of 2 directions entrantes
            p1 = (common[0] - u1[0] * h, common[1] - u1[1] * h)
            p2 = (common[0] + u2[0] * h, common[1] + u2[1] * h)
            tris.append([common, p1, p2])
    return tris


def _same_layer(state, a, b):
    """Égalité of couches avec alias top/bottom <-> premier/dernier of the stackup
    (2L: top/bottom ; 4L+: L1..Ln avec L1 = top, Ln = bottom)."""
    from .drc import layer_index
    try:
        return layer_index(state, a) == layer_index(state, b)
    except KeyError:
        return a == b


def _layer_gerber(state, layer, func=None):
    """Contenu Gerber of a layer copper (order[0] -> F.Cu, order[-1] -> B.Cu,
    interne -> In{i}.Cu). `func` = suffixe FileFunction (Top/Inner/Bot)."""
    apertures = {}
    body = []
    for ref, entry in sorted(state.data["placement"].items()):
        comp_layer = entry.get("layer", "top")
        for pad in _pad_positions(ref, entry):
            if not _same_layer(state, comp_layer, layer):
                continue
            if pad.get("shape") == "rect":
                num = _aperture_number(apertures, "R", pad["w_mm"], pad["h_mm"])
            else:
                num = _aperture_number(apertures, "C", pad["size_mm"])
            body.append(f"D{num}*")
            body.append(f"X{_coord(pad['x'])}Y{_coord(pad['y'])}D03*")
    for name in sorted(state.data["routing"]["nets"]):
        entry = state.data["routing"]["nets"][name]
        net_width = entry.get("width_mm", 0.2)
        segs_layer = [seg for seg in entry.get("segments", [])
                      if _same_layer(state, seg.get("layer", "top"), layer)]
        for seg in segs_layer:
            w = float(seg.get("width_mm", net_width))
            num = _aperture_number(apertures, "C", w)
            body.append(f"D{num}*")
            body.append(
                f"X{_coord(seg['from'][0])}Y{_coord(seg['from'][1])}D02*"
                f"X{_coord(seg['to'][0])}Y{_coord(seg['to'][1])}D01*"
            )
        # triangles of lissage of escaliers (rendu gerber in diagonale lisse)
        for tri in _stair_corner_triangles(segs_layer):
            body.append("G36*")
            body.append(f"X{_coord(tri[0][0])}Y{_coord(tri[0][1])}D02*")
            body.append(f"X{_coord(tri[1][0])}Y{_coord(tri[1][1])}D01*")
            body.append(f"X{_coord(tri[2][0])}Y{_coord(tri[2][1])}D01*")
            body.append(f"X{_coord(tri[0][0])}Y{_coord(tri[0][1])}D01*")
            body.append("G37*")
        for via in entry.get("vias", []):
            num = _aperture_number(apertures, "C", float(via.get("pad_mm", 0.6)))
            body.append(f"D{num}*")
            body.append(f"X{_coord(via['x'])}Y{_coord(via['y'])}D03*")
    body.extend(_plane_draws(state, apertures, layer))
    if func is None:
        func = "Top" if layer == "top" else "Bot"
    cu = layer if str(layer).startswith("L") else ("L1" if func == "Top" else "L2")
    header = _gerber_header(apertures, layer, f"Copper,{cu},{func}")
    return "\n".join(header + body + ["M02*", ""])


def _outline_gerber(state):
    from .geometry import (
        cutout_polygons,
        npth_absolute_points,
        npth_shapes,
        outline_elements,
        slot_outline_points,
    )
    board = state.data["board"]
    apertures = {("C", 0.1): 10}
    body = ["D10*"]

    def _polyline(elements):
        first = elements[0][1]
        body.append(f"X{_coord(first[0])}Y{_coord(first[1])}D02*")
        for el in elements:
            if el[0] == "line":
                x1, y1 = el[2]
                body.append(f"X{_coord(x1)}Y{_coord(y1)}D01*")
            else:
                _k, p0, p1, center, cw = el
                g = "G02" if cw else "G03"
                body.append(f"{g}*")
                body.append(
                    f"X{_coord(p1[0])}Y{_coord(p1[1])}"
                    f"I{_coord(center[0] - p0[0])}J{_coord(center[1] - p0[1])}D01*"
                )
        start = elements[0][1]
        last = elements[-1][2]
        if abs(last[0] - start[0]) > 1e-9 or abs(last[1] - start[1]) > 1e-9:
            body.append(f"X{_coord(start[0])}Y{_coord(start[1])}D01*")

    _polyline(outline_elements(board))
    for cut in cutout_polygons(board):
        body.append(f"X{_coord(cut[0][0])}Y{_coord(cut[0][1])}D02*")
        for px, py in cut[1:]:
            body.append(f"X{_coord(px)}Y{_coord(py)}D01*")
        body.append(f"X{_coord(cut[0][0])}Y{_coord(cut[0][1])}D01*")

    # holes NPTH drawn also on Edge.Cuts (flashs / regions)
    for hole in npth_shapes(board):
        shape = hole.get("shape", {})
        stype = shape.get("type", "circle")
        hx, hy = float(hole["x"]), float(hole["y"])
        if stype == "circle":
            num = _aperture_number(apertures, "C", float(shape["diameter_mm"]))
            body.append(f"D{num}*")
            body.append(f"X{_coord(hx)}Y{_coord(hy)}D03*")
        elif stype == "slot":
            pts = slot_outline_points(hole)
            body.append("G36*")
            body.append(f"X{_coord(pts[0][0])}Y{_coord(pts[0][1])}D02*")
            for px, py in pts[1:]:
                body.append(f"X{_coord(px)}Y{_coord(py)}D01*")
            body.append(f"X{_coord(pts[0][0])}Y{_coord(pts[0][1])}D01*")
            body.append("G37*")
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                body.append("G36*")
                body.append(f"X{_coord(pts[0][0])}Y{_coord(pts[0][1])}D02*")
                for px, py in pts[1:]:
                    body.append(f"X{_coord(px)}Y{_coord(py)}D01*")
                body.append(f"X{_coord(pts[0][0])}Y{_coord(pts[0][1])}D01*")
                body.append("G37*")
    header = _gerber_header(apertures, "outline", "Profile,NP")
    return "\n".join(header + body + ["M02*", ""])


def _fmt_mm(v):
    return f"{float(v):.4f}"


def _drill_file(state):
    """File of drill Excellon (metric) : vias metallized (PTH) then
    holes no metallized (NPTH, ronds or oblongs in G85)."""
    from .drc import _pad_positions as _pp
    plated = sorted({float(v.get("drill_mm", 0.3))
                     for entry in state.data["routing"]["nets"].values()
                     for v in entry.get("vias", [])} |
                    {float(p["drill_mm"])
                     for entry in state.data["placement"].values()
                     for p in (entry.get("footprint") or {}).get("pads", [])
                     if "drill_mm" in p and p.get("plated", True)})
    holes = state.data["board"].get("npth") or []
    npth_circles = []  # (tool_d, x, y)
    npth_slots = []    # (tool_w, x, y, i, j)
    for ref, entry in sorted(state.data["placement"].items()):
        for pad in _pp(ref, entry):
            if pad.get("drill_mm") is not None and pad.get("plated") is False:
                npth_circles.append((float(pad["drill_mm"]), pad["x"], pad["y"]))
    for hole in holes:
        shape = hole.get("shape", {})
        if shape.get("type") == "slot":
            w = float(shape["width_mm"])
            l = float(shape["length_mm"])
            a = math.radians(float(shape.get("angle", 0.0)))
            d = max(0.0, (l - w) / 2.0)
            npth_slots.append((w, float(hole["x"]), float(hole["y"]),
                               math.cos(a) * d, math.sin(a) * d))
        else:
            d = float(shape.get("diameter_mm", 0.0)) if shape.get("type") == "circle" else None
            if d is None:  # polygon : drill approached by the center of the bbox
                from .geometry import npth_bbox
                bx0, by0, bx1, by1 = npth_bbox(hole)
                d = max(bx1 - bx0, by1 - by0)
            npth_circles.append((d, float(hole["x"]), float(hole["y"])))
    npth_tools = sorted({d for d, _x, _y in npth_circles} | {w for w, *_ in npth_slots})
    lines = [
        "M48",
        "; pcbc drill file (Excellon, metric)",
        "FMAT,2",
        "METRIC,TZ",
    ]
    if plated:
        lines.append(";TYPE=PLATED")
        for i, d in enumerate(plated):
            lines.append(f"T{i + 1:02d}C{d:.3f}")
    if npth_tools:
        lines.append(";TYPE=NON_PLATED")
        base = len(plated)
        for i, d in enumerate(npth_tools):
            lines.append(f"T{base + i + 1:02d}C{d:.3f}")
    lines.append("%")
    lines.append("G90")
    lines.append("G05")
    for i, d in enumerate(plated):
        lines.append(f"T{i + 1:02d}")
        for name in sorted(state.data["routing"]["nets"]):
            for v in state.data["routing"]["nets"][name].get("vias", []):
                if float(v.get("drill_mm", 0.3)) == d:
                    lines.append(f"X{_fmt_mm(v['x'])}Y{_fmt_mm(v['y'])}")
        for ref, entry in sorted(state.data["placement"].items()):
            for pad in _pp(ref, entry):
                if pad.get("drill_mm") == d and pad.get("plated", True):
                    lines.append(f"X{_fmt_mm(pad['x'])}Y{_fmt_mm(pad['y'])}")
    base = len(plated)
    for i, d in enumerate(npth_tools):
        lines.append(f"T{base + i + 1:02d}")
        for cd, x, y in npth_circles:
            if cd == d:
                lines.append(f"X{_fmt_mm(x)}Y{_fmt_mm(y)}")
        for w, x, y, gi, gj in npth_slots:
            if w == d:
                lines.append(f"G85X{_fmt_mm(x)}Y{_fmt_mm(y)}I{_fmt_mm(gi)}J{_fmt_mm(gj)}")
    lines.append("M30")
    return "\n".join(lines + [""])


def write_gerber(state, outdir, check=True):
    """Exporte the Gerber (F.Cu, B.Cu, Edge.Cuts) + the drill Excellon (drill.drl,
    vias PTH + holes NPTH) from the state of the board.

    Deterministic : same state -> files identiques. If `check`, refuse
    of export when the DRC a of violations (geometry + continuity).
    Returns the list of files written.
    """
    if check:
        violations = [v for v in run_drc(state) if v.severity == "error"]
        if violations:
            msgs = "; ".join(f"{v.rule}: {v.message}" for v in violations[:10])
            raise ValueError(f"DRC no clean ({len(violations)} violations) : {msgs}")
    os.makedirs(outdir, exist_ok=True)
    from .drc import layer_order
    order = layer_order(state)
    files = {"Edge.Cuts.gbr": _outline_gerber(state), "drill.drl": _drill_file(state)}
    for idx, lname in enumerate(order):
        if idx == 0:
            files["F.Cu.gbr"] = _layer_gerber(state, lname, func="Top")
        elif idx == len(order) - 1:
            files["B.Cu.gbr"] = _layer_gerber(state, lname, func="Bot")
        else:
            files[f"In{idx}.Cu.gbr"] = _layer_gerber(state, lname, func="Inner")
    written = []
    for name, content in files.items():
        path = os.path.join(outdir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        written.append(path)
    return written
