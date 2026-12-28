"""Export .kicad_pcb (KiCad 8) from BoardState — the board ouvre directement
in KiCad (editable, DRC KiCad, re-export Gerber).

Mapping : placement -> (footprint ... (pad ... (net N))), routing ->
(segment ...)/(via ...), plans -> (zone ... (polygon ...)), outline/cutouts/NPTH
-> gr_line/gr_arc/gr_poly/gr_circle on Edge.Cuts. Deterministic.
"""

import math
import os

from .drc import layer_order
from .geometry import arc_points, cutout_polygons, npth_absolute_points, outline_elements, slot_outline_points

_PCB_VERSION = "20241229"

# layer pcbc -> (nom KiCad, id)
def _kicad_layer(state, name):
    order = layer_order(state)
    if name == "top" or name == order[0]:
        return "F.Cu", 0
    if name == "bottom" or name == order[-1]:
        return "B.Cu", 31
    if name in order:
        i = order.index(name)  # L2 -> In1.Cu (id 1), L3 -> In2.Cu (id 2)...
        return f"In{i}.Cu", i
    return "F.Cu", 0


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _f(v):
    return f"{float(v):.4f}"


def _net_table(state):
    """Nets used : pads components + nets routed. Returns (liste_noms, dict nom->id)."""
    nets = []
    for entry in state.data["placement"].values():
        for pad in (entry.get("footprint") or {}).get("pads", []):
            n = pad.get("net")
            if n and n not in nets:
                nets.append(n)
    for n in state.data["routing"]["nets"]:
        if n not in nets:
            nets.append(n)
    return nets, {n: i + 1 for i, n in enumerate(sorted(nets))}


def _layers_block(state):
    order = layer_order(state)
    names = {"F.Cu", "B.Cu", "Edge.Cuts", "F.Mask", "B.Mask", "F.SilkS", "B.SilkS",
             "F.CrtYd", "B.CrtYd", "F.Paste", "B.Paste"}
    for lname in order:
        names.add(_kicad_layer(state, lname)[0])
    ids = {"F.Cu": 0, "B.Cu": 31, "B.Paste": 34, "F.Paste": 35, "B.SilkS": 36,
           "F.SilkS": 37, "B.Mask": 38, "F.Mask": 39, "Edge.Cuts": 44,
           "B.CrtYd": 46, "F.CrtYd": 47}
    for i in range(1, 31):
        ids[f"In{i}.Cu"] = i
    lines = ["  (layers"]
    for name in sorted(names, key=lambda n: ids.get(n, 99)):
        kind = "signal" if name.endswith(".Cu") else ("user" if name == "Edge.Cuts" else "user")
        lines.append(f'    ({ids.get(name, 44)} {_q(name)} {kind})')
    lines.append("  )")
    return "\n".join(lines)


def _footprint_block(state, ref, entry, net_ids):
    x, y = float(entry["x"]), float(entry["y"])
    rot = float(entry.get("rot", 0)) % 360
    layer = entry.get("layer", "top")
    cu, _lid = _kicad_layer(state, layer)
    front = cu == "F.Cu"
    fp = entry.get("footprint") or {}
    lines = [
        f'  (footprint {_q("pcbc:" + ref)}',
        f'    (layer {_q(cu)})',
        f'    (at {_f(x)} {_f(y)} {rot:g})',
        f'    (attr smd)',
        f'    (fp_text reference {_q(ref)} (at 0 0) (layer {_q("F.SilkS" if front else "B.SilkS")}) '
        f'(effects (font (size 1 1) (thickness 0.15))))',
    ]
    # Pads écrits avec leurs offsets D'ORIGINE du footprint (non pivotés) :
    # the rotation `(at x y rot)` of the footprint les pivote ensuite dans KiCad
    # (les écrire pivotés ferait double rotation, ex. 90° -> 180°).
    for pad in fp.get("pads", []):
        num = str(pad.get("number", ""))
        px, py = float(pad["x"]), float(pad["y"])
        net_id = net_ids.get(pad.get("net"), 0)
        net_attr = f' (net {net_id} {_q(pad.get("net") or "")})' if net_id else ""
        if pad.get("shape") == "rect":
            lines.append(
                f'    (pad {_q(num)} smd rect (at {_f(px)} {_f(py)}) '
                f'(size {_f(pad["w_mm"])} {_f(pad["h_mm"])})'
                f' (layers {_q(cu)} {_q("F.Paste" if front else "B.Paste")} {_q("F.Mask" if front else "B.Mask")}){net_attr})'
            )
        else:
            d = float(pad.get("size_mm", max(float(pad.get("w_mm", 1.0)), float(pad.get("h_mm", 1.0)))))
            if "drill_mm" in pad:
                lines.append(
                    f'    (pad {_q(num)} thru_hole circle (at {_f(px)} {_f(py)}) (size {_f(d)} {_f(d)}) '
                    f'(drill {_f(pad["drill_mm"])}) (layers "F.Cu" "B.Cu" "F.Mask" "B.Mask"){net_attr})'
                )
            else:
                lines.append(
                    f'    (pad {_q(num)} smd circle (at {_f(px)} {_f(py)}) (size {_f(d)} {_f(d)})'
                    f' (layers {_q(cu)} {_q("F.Paste" if front else "B.Paste")} {_q("F.Mask" if front else "B.Mask")}){net_attr})'
                )
    lines.append("  )")
    return "\n".join(lines)


def _routing_blocks(state, net_ids):
    seg_lines, via_lines = [], []
    for name in sorted(state.data["routing"]["nets"]):
        entry = state.data["routing"]["nets"][name]
        net_id = net_ids.get(name, 0)
        nw = entry.get("width_mm", 0.2)
        for seg in entry.get("segments", []):
            cu, _ = _kicad_layer(state, seg.get("layer", "top"))
            w = float(seg.get("width_mm", nw))
            seg_lines.append(
                f'  (segment (start {_f(seg["from"][0])} {_f(seg["from"][1])}) '
                f'(end {_f(seg["to"][0])} {_f(seg["to"][1])}) (width {_f(w)}) '
                f'(layer {_q(cu)}) (net {net_id}))'
            )
        for via in entry.get("vias", []):
            i, j = _via_span_layers(state, via)
            l0 = _kicad_layer(state, i)[0]
            l1 = _kicad_layer(state, j)[0]
            via_lines.append(
                f'  (via (at {_f(via["x"])} {_f(via["y"])}) (size {_f(via.get("pad_mm", 0.6))}) '
                f'(drill {_f(via.get("drill_mm", 0.3))}) (layers {_q(l0)} {_q(l1)}) (net {net_id}))'
            )
    return seg_lines, via_lines


def _via_span_layers(state, via):
    from .drc import via_span, layer_order
    i, j = via_span(state, via)
    order = layer_order(state)
    return order[i], order[j]


def _zone_block(state, pname, plane, net_ids):
    from .planes import region_of
    board = state.data["board"]
    cu, _ = _kicad_layer(state, plane["layer"])
    x0, y0, x1, y1 = region_of(plane, board)
    net_id = net_ids.get(plane["net"], 0)
    pts = " ".join(f"(xy {_f(x)} {_f(y)})" for x, y in
                   [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    return (
        f'  (zone (net {net_id}) (net_name {_q(plane["net"])}) (layer {_q(cu)}) '
        f'(polygon (pts {pts})) (fill yes))'
    )


def _edge_blocks(state):
    board = state.data["board"]
    lines = []
    stroke = '(stroke (width 0.05) (type solid))'
    for el in outline_elements(board):
        if el[0] == "line":
            lines.append(
                f'  (gr_line (start {_f(el[1][0])} {_f(el[1][1])}) (end {_f(el[2][0])} {_f(el[2][1])}) '
                f'(layer "Edge.Cuts") {stroke})'
            )
        else:
            _k, p0, p1, center, cw = el
            mid = arc_points(p0, p1, center, cw, step_deg=5.0)
            m = mid[len(mid) // 2]
            lines.append(
                f'  (gr_arc (start {_f(center[0])} {_f(center[1])}) (mid {_f(m[0])} {_f(m[1])}) '
                f'(end {_f(p1[0])} {_f(p1[1])}) (layer "Edge.Cuts") {stroke})'
            )
    for cut in cutout_polygons(board):
        pts = " ".join(f"(xy {_f(x)} {_f(y)})" for x, y in cut)
        lines.append(f'  (gr_poly (pts {pts}) (layer "Edge.Cuts") {stroke})')
    for hole in board.get("npth") or []:
        shape = hole.get("shape", {})
        hx, hy = float(hole["x"]), float(hole["y"])
        if shape.get("type") == "circle":
            r = float(shape["diameter_mm"]) / 2.0
            lines.append(
                f'  (gr_circle (center {_f(hx)} {_f(hy)}) (end {_f(hx + r)} {_f(hy)}) '
                f'(layer "Edge.Cuts") {stroke})'
            )
        elif shape.get("type") == "slot":
            pts = " ".join(f"(xy {_f(x)} {_f(y)})" for x, y in slot_outline_points(hole))
            lines.append(f'  (gr_poly (pts {pts}) (layer "Edge.Cuts") {stroke})')
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                pstr = " ".join(f"(xy {_f(x)} {_f(y)})" for x, y in pts)
                lines.append(f'  (gr_poly (pts {pstr}) (layer "Edge.Cuts") {stroke})')
    return lines


def write_kicad_pcb(state, path):
    """Written a .kicad_pcb KiCad 8 complet from the state of the board. Deterministic."""
    nets, net_ids = _net_table(state)
    seg_lines, via_lines = _routing_blocks(state, net_ids)
    parts = [
        "(kicad_pcb",
        f'  (version {_PCB_VERSION})',
        '  (generator "pcbc")',
        '  (generator_version "8.0")',
        "  (general (thickness 1.6))",
        _layers_block(state),
        '  (net 0 "")',
    ]
    for n in sorted(nets):
        parts.append(f'  (net {net_ids[n]} {_q(n)})')
    for ref in sorted(state.data["placement"]):
        parts.append(_footprint_block(state, ref, state.data["placement"][ref], net_ids))
    parts.extend(seg_lines)
    parts.extend(via_lines)
    for pname in sorted(state.data.get("planes", {})):
        parts.append(_zone_block(state, pname, state.data["planes"][pname], net_ids))
    parts.extend(_edge_blocks(state))
    parts.append(")")
    content = "\n".join(parts) + "\n"
    if path is not None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    return content


# ---------------------------------------------------------------------------
# Lecture : .kicad_pcb -> BoardState (aller-retour KiCad <-> pcbc)
# ---------------------------------------------------------------------------

def _cu_to_pcbc(cu_name, nlayers):
    """Nom de couche KiCad -> couche pcbc ('top'/'bottom'/'L2'...)."""
    if cu_name == "F.Cu":
        return "top" if nlayers == 2 else "L1"
    if cu_name == "B.Cu":
        return "bottom" if nlayers == 2 else f"L{nlayers}"
    if cu_name.endswith(".Cu") and cu_name.startswith("In"):
        try:
            k = int(cu_name[2:-3])
        except ValueError:
            return "top"
        return f"L{k + 1}"
    return "top"


def _find_all(node, key):
    out = []
    if isinstance(node, list):
        if node and node[0] == key:
            out.append(node)
        for child in node:
            out.extend(_find_all(child, key))
    return out


def _child(node, key):
    for c in node[1:] if isinstance(node, list) else []:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


def load_kicad_pcb(path, state=None):
    """Charge un .kicad_pcb (écrit par pcbc ou par KiCad) dans un BoardState :
    contour Edge.Cuts -> board, footprints -> placement (pads + nets),
    segments/vias -> routing, zones -> planes.

    Les coordonnées sont lues telles quelles (convention pcbc = convention
    d'écriture de write_kicad_pcb, aller-retour fidèle).
    """
    from .kicad_lib import parse_sexpr
    from .state import BoardState
    with open(path, encoding="utf-8") as f:
        root = parse_sexpr(f.read())
    if not (isinstance(root, list) and root and root[0] == "kicad_pcb"):
        raise ValueError(f"pas un .kicad_pcb: {path}")

    # table des nets
    net_names = {0: ""}
    for e in root:
        if isinstance(e, list) and e and e[0] == "net" and len(e) > 1 \
                and isinstance(e[1], (int, float)):
            net_names[int(e[1])] = str(e[2]) if len(e) > 2 else ""

    # couches cuivre -> nombre de couches
    cu_layers = []
    layers_block = _child(root, "layers")
    if layers_block:
        for c in layers_block[1:]:
            if isinstance(c, list) and len(c) > 1 and isinstance(c[1], str) \
                    and c[1].endswith(".Cu"):
                cu_layers.append(c[1])
    nlayers = max(len(cu_layers), 2)

    # contour Edge.Cuts -> bbox
    xs, ys = [], []
    for el in _find_all(root, "gr_line") + _find_all(root, "gr_arc") \
            + _find_all(root, "gr_circle") + _find_all(root, "gr_poly"):
        lay = _child(el, "layer")
        if not lay or lay[1] != "Edge.Cuts":
            continue
        for tag in ("start", "end", "center", "mid"):
            p = _child(el, tag)
            if p and len(p) > 2:
                xs.append(float(p[1])); ys.append(float(p[2]))
        pts = _child(el, "pts")
        if pts:
            for xy in _find_all(pts, "xy"):
                xs.append(float(xy[1])); ys.append(float(xy[2]))
    if not xs:
        xs, ys = [0.0, 100.0], [0.0, 80.0]
    w, h = max(xs) - min(xs), max(ys) - min(ys)

    if state is None:
        state = BoardState()
    state.set_board(w, h, layers=nlayers, ipc_class="2")
    state.data["board"]["outline"] = [[min(xs), min(ys)], [max(xs), min(ys)],
                                       [max(xs), max(ys)], [min(xs), max(ys)]]

    # footprints -> placement
    for fp in _find_all(root, "footprint"):
        ref = None
        at = [0.0, 0.0, 0.0]
        cu = "F.Cu"
        pads = []
        for sub in fp[1:]:
            if not isinstance(sub, list) or not sub:
                continue
            h = sub[0]
            if h == "layer":
                cu = str(sub[1])
            elif h == "at" and len(sub) > 2:
                at = [float(sub[1]), float(sub[2]),
                      float(sub[3]) if len(sub) > 3 else 0.0]
            elif h == "fp_text" and len(sub) > 2 and sub[1] == "reference":
                ref = str(sub[2])
            elif h == "property" and len(sub) > 2 and sub[1] == "Reference":
                ref = str(sub[2])
            elif h == "pad":
                num = str(sub[1]).strip('"')
                pshape = str(sub[2]) if len(sub) > 2 else "circle"
                pat = [0.0, 0.0]
                psize = None
                pdrill = None
                pnet = None
                for s2 in sub[3:]:
                    if not isinstance(s2, list) or not s2:
                        continue
                    h2 = s2[0]
                    if h2 == "at":
                        pat = [float(s2[1]), float(s2[2])]
                    elif h2 == "size":
                        psize = [float(s2[1]), float(s2[2])]
                    elif h2 == "drill":
                        pdrill = float(s2[1]) if isinstance(s2[1], (int, float)) else 0.0
                    elif h2 == "net" and len(s2) > 1 and isinstance(s2[1], (int, float)):
                        pnet = net_names.get(int(s2[1]))
                if psize is None:
                    continue
                pad = {"number": num, "x": pat[0], "y": pat[1], "net": pnet or None}
                if pshape == "circle":
                    pad["shape"] = "circle"
                    pad["size_mm"] = psize[0]
                else:
                    pad["shape"] = "rect"
                    pad["w_mm"] = psize[0]
                    pad["h_mm"] = psize[1]
                if pdrill:
                    pad["drill_mm"] = pdrill
                pads.append(pad)
        if ref is None:
            continue
        if pads:
            px = [p["x"] for p in pads]; py = [p["y"] for p in pads]
            ext = max(max((p.get("w_mm") or p.get("size_mm", 0.5)) / 2,
                          (p.get("h_mm") or p.get("size_mm", 0.5)) / 2) for p in pads)
            fp_dict = {"w_mm": max(px) - min(px) + 2 * ext,
                       "h_mm": max(py) - min(py) + 2 * ext, "pads": pads}
        else:
            fp_dict = {"w_mm": 2.0, "h_mm": 2.0, "pads": []}
        layer = _cu_to_pcbc(cu, nlayers)
        if layer == "bottom" or layer == f"L{nlayers}":
            layer = "bottom"
        state.place(ref, at[0], at[1], rot=at[2], layer=layer, footprint=fp_dict)

    # segments / vias -> routing (accumulés par net : route_net remplace)
    segs_by_net, vias_by_net = {}, {}
    for seg in _find_all(root, "segment"):
        st = _child(seg, "start"); en = _child(seg, "end")
        lay = _child(seg, "layer"); net = _child(seg, "net")
        wid = _child(seg, "width")
        if not (st and en and lay and net):
            continue
        name = net_names.get(int(net[1]), "") if isinstance(net[1], (int, float)) else str(net[1])
        if not name:
            continue
        segs_by_net.setdefault(name, []).append({
            "from": [float(st[1]), float(st[2])],
            "to": [float(en[1]), float(en[2])],
            "layer": _cu_to_pcbc(str(lay[1]), nlayers),
            "width_mm": float(wid[1]) if wid and len(wid) > 1 else 0.2,
        })
    for via in _find_all(root, "via"):
        at = _child(via, "at"); net = _child(via, "net")
        size = _child(via, "size"); drill = _child(via, "drill")
        lays = _child(via, "layers")
        if not (at and net):
            continue
        name = net_names.get(int(net[1]), "") if isinstance(net[1], (int, float)) else str(net[1])
        if not name:
            continue
        v = {"x": float(at[1]), "y": float(at[2]),
             "pad_mm": float(size[1]) if size and len(size) > 1 else 0.6,
             "drill_mm": float(drill[1]) if drill and len(drill) > 1 else 0.3}
        if lays and len(lays) > 2:
            l0, l1 = str(lays[1]), str(lays[2])
            # F.Cu -> B.Cu = through (pas de type) ; sinon blind/buried
            if not (l0 == "F.Cu" and l1 == "B.Cu"):
                v["from_layer"] = _cu_to_pcbc(l0, nlayers)
                v["to_layer"] = _cu_to_pcbc(l1, nlayers)
                v["type"] = "blind"
        vias_by_net.setdefault(name, []).append(v)
    for name in sorted(set(segs_by_net) | set(vias_by_net)):
        state.route_net(name, segments=segs_by_net.get(name, []),
                        vias=vias_by_net.get(name, []))

    # zones -> plans (bbox rect du polygone)
    for zone in _find_all(root, "zone"):
        net = _child(zone, "net"); lay = _child(zone, "layer")
        poly = _child(zone, "polygon"); pts = _child(poly, "pts") if poly else None
        nn = _child(zone, "net_name")
        if not (lay and pts):
            continue
        name = ""
        if net and len(net) > 1 and isinstance(net[1], (int, float)):
            name = net_names.get(int(net[1]), "")
        if not name and nn and len(nn) > 1:
            name = str(nn[1])  # zone sur net 0 : fallback net_name
        if not name:
            continue
        xys = [(float(xy[1]), float(xy[2])) for xy in _find_all(pts, "xy")]
        if not xys:
            continue
        region = {"x0": min(p[0] for p in xys), "y0": min(p[1] for p in xys),
                  "x1": max(p[0] for p in xys), "y1": max(p[1] for p in xys)}
        state.add_plane(f"zone:{name}", name,
                        layer=_cu_to_pcbc(str(lay[1]), nlayers), region=region)
    return state
