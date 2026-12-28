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
