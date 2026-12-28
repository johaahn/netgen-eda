"""Export IPC-2581 (under-set pragmatique, XML Deterministic) from BoardState.

Contenu : profil of board (`<Profile>` : polygon + arcs + Cutouts internes),
layers copper (pads, traces, vias), outils of drill (`<DrillTool>` metallized
or no) and holes (`<Drill><Hole>`). Units : mm.
"""

import os
from xml.sax.saxutils import quoteattr

from .drc import _pad_positions


def _f(v):
    return f"{float(v):.4f}"


def _profile_xml(state, out):
    from .geometry import cutout_polygons, outline_elements
    board = state.data["board"]
    out.append("    <Profile>")
    elements = outline_elements(board)
    out.append('      <Polygon role="Outer">')
    out.append("        <Polyline>")
    for el in elements:
        if el[0] == "line":
            x1, y1 = el[2]
            out.append(
                f'          <Segment><Line x1="{_f(el[1][0])}" y1="{_f(el[1][1])}" '
                f'x2="{_f(x1)}" y2="{_f(y1)}"/></Segment>'
            )
        else:
            _k, p0, p1, center, cw = el
            out.append(
                f'          <Segment><Arc x1="{_f(p0[0])}" y1="{_f(p0[1])}" '
                f'x2="{_f(p1[0])}" y2="{_f(p1[1])}" cx="{_f(center[0])}" cy="{_f(center[1])}" '
                f'dir="{"CW" if cw else "CCW"}"/></Segment>'
            )
    out.append("        </Polyline>")
    out.append("      </Polygon>")
    for cut in cutout_polygons(board):
        out.append('      <Polygon role="Cutout">')
        out.append("        <Polyline>")
        for i, (x, y) in enumerate(cut):
            x2, y2 = cut[(i + 1) % len(cut)]
            out.append(
                f'          <Segment><Line x1="{_f(x)}" y1="{_f(y)}" '
                f'x2="{_f(x2)}" y2="{_f(y2)}"/></Segment>'
            )
        out.append("        </Polyline>")
        out.append("      </Polygon>")
    out.append("    </Profile>")


def _same_layer(state, a, b):
    """Égalité de couches avec alias top/bottom <-> L1/Ln."""
    from .drc import layer_index
    try:
        return layer_index(state, a) == layer_index(state, b)
    except KeyError:
        return a == b


def _layer_xml(state, out, layer, cu_name, side):
    out.append(f'    <Layer name="{cu_name}" type="Copper" side="{side}">')
    for ref, entry in sorted(state.data["placement"].items()):
        if not _same_layer(state, entry.get("layer", "top"), layer):
            continue
        for pad in _pad_positions(ref, entry):
            if pad.get("shape") == "rect":
                geom = f'<Rect width="{_f(pad["w_mm"])}" height="{_f(pad["h_mm"])}"/>'
            else:
                geom = f'<Circle diameter="{_f(pad["size_mm"])}"/>'
            out.append(
                f'      <Feature><Pad refDes={quoteattr(ref)} pin={quoteattr(str(pad.get("number", "")))} '
                f'net={quoteattr(str(pad["net"]))} x="{_f(pad["x"])}" y="{_f(pad["y"])}">'
                f'{geom}</Pad></Feature>'
            )
    for name in sorted(state.data["routing"]["nets"]):
        entry = state.data["routing"]["nets"][name]
        nw = entry.get("width_mm", 0.2)
        for seg in entry.get("segments", []):
            if not _same_layer(state, seg.get("layer", "top"), layer):
                continue
            w = float(seg.get("width_mm", nw))
            out.append(
                f'      <Feature><Trace net={quoteattr(name)} x1="{_f(seg["from"][0])}" y1="{_f(seg["from"][1])}" '
                f'x2="{_f(seg["to"][0])}" y2="{_f(seg["to"][1])}" width="{_f(w)}"/></Feature>'
            )
        for via in entry.get("vias", []):
            out.append(
                f'      <Feature><Via net={quoteattr(name)} x="{_f(via["x"])}" y="{_f(via["y"])}" '
                f'diameter="{_f(via.get("pad_mm", 0.6))}" drill="{_f(via.get("drill_mm", 0.3))}"/></Feature>'
            )
    out.append("    </Layer>")


def _drill_xml(state, out):
    """Outils of drill + holes. Vias + pads THT métallisés = PLATED ;
    NPTH (board + pads plated=False) = NON_PLATED."""
    plated = sorted({float(v.get("drill_mm", 0.3))
                     for e in state.data["routing"]["nets"].values()
                     for v in e.get("vias", [])})
    npth_pads = []  # (diameter, x, y)
    for ref, entry in sorted(state.data["placement"].items()):
        for pad in _pad_positions(ref, entry):
            if pad.get("drill_mm") is None:
                continue
            if pad.get("plated", True):
                plated = sorted(set(plated) | {float(pad["drill_mm"])})
            else:
                npth_pads.append((float(pad["drill_mm"]), pad["x"], pad["y"]))
    plated = sorted(set(plated))
    holes = state.data["board"].get("npth") or []
    npth_tools = []
    for hole in holes:
        shape = hole.get("shape", {})
        if shape.get("type") == "slot":
            npth_tools.append(("slot", float(shape["width_mm"]), float(shape["length_mm"]),
                               float(shape.get("angle", 0.0)), float(hole["x"]), float(hole["y"])))
        else:
            npth_tools.append(("circle", float(shape.get("diameter_mm", 0.0)), 0.0, 0.0,
                               float(hole["x"]), float(hole["y"])))
    for d, x, y in npth_pads:
        npth_tools.append(("circle", d, 0.0, 0.0, x, y))
    out.append("    <Tools>")
    for i, d in enumerate(plated):
        out.append(f'      <DrillTool id="T{i + 1:02d}" diameter_mm="{_f(d)}" plated="Yes"/>')
    base = len(plated)
    seen = sorted({d for kind, d, *_ in npth_tools if kind == "circle"} |
                  {d for kind, d, *_ in npth_tools if kind == "slot"})
    tool_of = {}
    for i, d in enumerate(seen):
        out.append(f'      <DrillTool id="T{base + i + 1:02d}" diameter_mm="{_f(d)}" plated="No"/>')
        tool_of[d] = f"T{base + i + 1:02d}"
    out.append("    </Tools>")
    out.append("    <Drill>")
    for i, d in enumerate(plated):
        for name in sorted(state.data["routing"]["nets"]):
            for v in state.data["routing"]["nets"][name].get("vias", []):
                if float(v.get("drill_mm", 0.3)) == d:
                    out.append(f'      <Hole tool="T{i + 1:02d}" x="{_f(v["x"])}" y="{_f(v["y"])}" plated="Yes"/>')
        for ref, entry in sorted(state.data["placement"].items()):
            for pad in _pad_positions(ref, entry):
                if pad.get("drill_mm") == d and pad.get("plated", True):
                    out.append(f'      <Hole tool="T{i + 1:02d}" x="{_f(pad["x"])}" y="{_f(pad["y"])}" plated="Yes"/>')
    for kind, d, length, angle, x, y in npth_tools:
        if kind == "slot":
            out.append(
                f'      <Hole tool="{tool_of[d]}" x="{_f(x)}" y="{_f(y)}" plated="No" '
                f'slot="Yes" slotLength="{_f(length)}" slotAngle="{_f(angle)}"/>'
            )
        else:
            out.append(f'      <Hole tool="{tool_of[d]}" x="{_f(x)}" y="{_f(y)}" plated="No"/>')
    out.append("    </Drill>")


def write_ipc2581(state, path):
    """Écrit un fichier IPC-2581 (sous-ensemble) pour la carte, toutes couches
    cuivre (F.Cu, In*.Cu, B.Cu) avec pistes/vias/pads. Déterministe."""
    from .drc import layer_order
    order = layer_order(state)
    cu_names = []
    for idx, lname in enumerate(order):
        if idx == 0:
            cu_names.append((lname, "F.Cu", "Top"))
        elif idx == len(order) - 1:
            cu_names.append((lname, "B.Cu", "Bottom"))
        else:
            cu_names.append((lname, f"In{idx}.Cu", "Inner"))
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<IPC-2581 revision="B" units="MM">',
        "  <Content>",
    ]
    for _l, cu, side in cu_names:
        out.append(f'    <Layer name="{cu}" type="Copper" polarity="Positive" side="{side}"/>')
    out += [
        '    <Layer name="Edge.Cuts" type="Drawing"/>',
        "  </Content>",
        '  <Step name="board">',
    ]
    _profile_xml(state, out)
    for lname, cu, side in cu_names:
        _layer_xml(state, out, lname, cu, side)
    _drill_xml(state, out)
    out.append("  </Step>")
    out.append("</IPC-2581>")
    content = "\n".join(out) + "\n"
    if path is not None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    return content
