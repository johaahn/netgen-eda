import os

from .drc import _pad_positions, run_drc

_SCALE = 10 ** 6  # format 4.6 en mm -> coordonnées en 1e-6 mm


def _coord(v):
    return str(int(round(float(v) * _SCALE)))


def _aperture_number(apertures, shape, *dims):
    key = (shape,) + tuple(round(float(d), 6) for d in dims)
    if key not in apertures:
        apertures[key] = 10 + len(apertures)
    return apertures[key]


def _gerber_header(apertures, layer_name, function):
    lines = [
        "G04 netgen-eda board export*",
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
    """Dessine les plans de `layer` : région en polarité dark, anti-pads
    (zones de clearance) en polarité clear -> vrais trous dans le cuivre."""
    from .drc import layer_index, layer_order, sync_plane_antipads
    sync_plane_antipads(state)
    body = []
    order = layer_order(state)
    for pname in sorted(state.data["planes"]):
        plane = state.data["planes"][pname]
        if plane["layer"] != layer:
            continue
        region = plane.get("region")
        if not region:
            continue
        x0, y0, x1, y1 = region["x0"], region["y0"], region["x1"], region["y1"]
        body.append("%LPD*%")
        body.append("G36*")
        body.append(f"X{_coord(x0)}Y{_coord(y0)}D02*")
        body.append(f"X{_coord(x1)}Y{_coord(y0)}D01*")
        body.append(f"X{_coord(x1)}Y{_coord(y1)}D01*")
        body.append(f"X{_coord(x0)}Y{_coord(y1)}D01*")
        body.append(f"X{_coord(x0)}Y{_coord(y0)}D01*")
        body.append("G37*")
        if plane.get("antipads"):
            body.append("%LPC*%")
            for ap in plane["antipads"]:
                num = _aperture_number(apertures, "C", 2.0 * float(ap["r"]))
                body.append(f"D{num}*")
                body.append(f"X{_coord(ap['x'])}Y{_coord(ap['y'])}D03*")
            body.append("%LPD*%")
    return body


def _inner_copper_gerber(state, layer, cu_name):
    """Couche cuivre interne (plan) : ex. L2 -> In1.Cu.gbr."""
    apertures = {}
    body = _plane_draws(state, apertures, layer)
    header = _gerber_header(apertures, layer, f"Copper,{cu_name},Inner")
    return "\n".join(header + body + ["M02*", ""])


def _layer_gerber(state, layer):
    """Contenu Gerber d'une couche cuivre ('top' -> F.Cu, 'bottom' -> B.Cu)."""
    apertures = {}
    body = []
    for ref, entry in sorted(state.data["placement"].items()):
        comp_layer = entry.get("layer", "top")
        for pad in _pad_positions(ref, entry):
            if comp_layer != layer:
                continue
            num = _aperture_number(apertures, "C", pad["size_mm"])
            body.append(f"D{num}*")
            body.append(f"X{_coord(pad['x'])}Y{_coord(pad['y'])}D03*")
    for name in sorted(state.data["routing"]["nets"]):
        entry = state.data["routing"]["nets"][name]
        net_width = entry.get("width_mm", 0.2)
        for seg in entry.get("segments", []):
            if seg.get("layer", "top") != layer:
                continue
            w = float(seg.get("width_mm", net_width))
            num = _aperture_number(apertures, "C", w)
            body.append(f"D{num}*")
            body.append(
                f"X{_coord(seg['from'][0])}Y{_coord(seg['from'][1])}D02*"
                f"X{_coord(seg['to'][0])}Y{_coord(seg['to'][1])}D01*"
            )
        for via in entry.get("vias", []):
            num = _aperture_number(apertures, "C", float(via.get("pad_mm", 0.6)))
            body.append(f"D{num}*")
            body.append(f"X{_coord(via['x'])}Y{_coord(via['y'])}D03*")
    body.extend(_plane_draws(state, apertures, layer))
    header = _gerber_header(apertures, layer, "Copper,L1,Top" if layer == "top" else "Copper,L2,Bot")
    return "\n".join(header + body + ["M02*", ""])


def _outline_gerber(state):
    board = state.data["board"]
    w, h = float(board["width_mm"]), float(board["height_mm"])
    apertures = {("C", 0.1): 10}
    header = _gerber_header(apertures, "outline", "Profile,NP")
    x0, y0, x1, y1 = _coord(0), _coord(0), _coord(w), _coord(h)
    body = [
        "D10*",
        f"X{x0}Y{y0}D02*",
        f"X{x1}Y{y0}D01*",
        f"X{x1}Y{y1}D01*",
        f"X{x0}Y{y1}D01*",
        f"X{x0}Y{y0}D01*",
    ]
    return "\n".join(header + body + ["M02*", ""])


def write_gerber(state, outdir, check=True):
    """Exporte les Gerber (F.Cu, B.Cu, Edge.Cuts) depuis l'état de la carte.

    Déterministe : même état -> fichiers identiques. Si `check`, refuse
    d'exporter quand le DRC a des violations (géométrie + continuité).
    Retourne la liste des fichiers écrits.
    """
    if check:
        violations = [v for v in run_drc(state) if v.severity == "error"]
        if violations:
            msgs = "; ".join(f"{v.rule}: {v.message}" for v in violations[:10])
            raise ValueError(f"DRC non clean ({len(violations)} violations) : {msgs}")
    os.makedirs(outdir, exist_ok=True)
    files = {
        "F.Cu.gbr": _layer_gerber(state, "top"),
        "B.Cu.gbr": _layer_gerber(state, "bottom"),
        "Edge.Cuts.gbr": _outline_gerber(state),
    }
    from .drc import layer_order
    order = layer_order(state)
    for idx, lname in enumerate(order):
        if lname in ("top", "bottom"):
            continue
        files[f"In{idx}.Cu.gbr"] = _inner_copper_gerber(state, lname, f"L{idx + 1}")
    written = []
    for name, content in files.items():
        path = os.path.join(outdir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        written.append(path)
    return written
