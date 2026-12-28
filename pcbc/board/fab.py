"""Package of fabrication complet for EMS (fabrication PCB + assemblage +
approvisionnement) :

- Gerber of ALL the layers : copper (F/B/In*), Edge.Cuts, drill Excellon,
  **F.Paste/B.Paste** (pads SMD only), **F.Mask/B.Mask** (ouvertures pads
  and vias), **F.SilkS/B.SilkS** (contours components + reference) ;
- **pick-and-place** `pnp.csv` (ref, value, footprint, x, y, rot, side, mpns) ;
- **BOM** `bom.csv` (from the schematic if provided, colonne `datasheet`) ;
- **STEP 3D** `board.step` (AP214 : carte extrudée + boîtiers composants, couleurs) ;
- **dessin 2D coté** `drawing.svg` (vue de dessus, cotes X/Y) ;
- IPC-2581 + .kicad_pcb + README.txt -> `fab_package(state, outdir, schematic)`.
"""

import os

from .drc import _pad_positions
from .gerber_export import _aperture_number, _coord, _gerber_header, write_gerber


def _pad_layer_side(state, entry):
    return entry.get("layer", "top")


def _region(body, zone, apertures, clear=False):
    """Ajoute a region rectangulaire (G36/G37), in polarity clear if requested."""
    body.append("%LPC*%" if clear else "%LPD*%")
    body.append("G36*")
    x0, y0, x1, y1 = zone["x0"], zone["y0"], zone["x1"], zone["y1"]
    body.append(f"X{_coord(x0)}Y{_coord(y0)}D02*")
    body.append(f"X{_coord(x1)}Y{_coord(y0)}D01*")
    body.append(f"X{_coord(x1)}Y{_coord(y1)}D01*")
    body.append(f"X{_coord(x0)}Y{_coord(y1)}D01*")
    body.append(f"X{_coord(x0)}Y{_coord(y0)}D01*")
    body.append("G37*")
    body.append("%LPD*%")


def _paste_gerber(state, layer):
    """Layer paste (F.Paste/B.Paste) : pads SMD (without drill), narrowed of
    board.paste_shrink_pct, out zones paste_keep_out."""
    board = state.data["board"]
    shrink = 1.0 - float(board.get("paste_shrink_pct", 0.0)) / 100.0
    apertures = {}
    body = []
    front = layer == "top"
    for ref, entry in sorted(state.data["placement"].items()):
        if (entry.get("layer", "top") == "top") != front:
            continue
        for pad in _pad_positions(ref, entry):
            if "drill_mm" in pad:
                continue  # THT : not of paste
            if pad.get("shape") == "rect":
                num = _aperture_number(apertures, "R", pad["w_mm"] * shrink, pad["h_mm"] * shrink)
            else:
                num = _aperture_number(apertures, "C", pad["size_mm"] * shrink)
            body.append(f"D{num}*")
            body.append(f"X{_coord(pad['x'])}Y{_coord(pad['y'])}D03*")
    for zone in state.data["constraints"].get("paste_keep_out", []):
        _region(body, zone, apertures, clear=True)
    header = _gerber_header(apertures, "paste", "Paste,Top" if front else "Paste,Bot")
    return "\n".join(header + body + ["M02*", ""])


def _mask_opening_circles(state, layer):
    """Ouvertures du masque de soudure pour une face : liste de (x, y, diamètre_mm)
    couvrant pads + vias (pad + 2*mask_swell_mm ; pad exposé mask=False : +0.2 mm ;
    mask_opening_mm explicite sinon)."""
    board = state.data["board"]
    swell = float(board.get("mask_swell_mm", 0.1))
    front = layer == "top"
    circles = []
    for ref, entry in sorted(state.data["placement"].items()):
        if (entry.get("layer", "top") == "top") != front:
            continue
        for pad in _pad_positions(ref, entry):
            raw = pad.get("mask_opening_mm")
            if raw is not None:
                d = float(raw)
            else:
                base = pad.get("w_mm", pad["size_mm"]) if pad.get("shape") == "rect" else pad["size_mm"]
                d = base + 2 * swell + (0.2 if pad.get("mask") is False else 0.0)
            circles.append((pad["x"], pad["y"], d))
    for name in sorted(state.data["routing"]["nets"]):
        for via in state.data["routing"]["nets"][name].get("vias", []):
            circles.append((via["x"], via["y"], float(via.get("pad_mm", 0.6)) + 2 * swell))
    return circles


def _mask_gerber(state, layer):
    """Masque of solder (F.Mask/B.Mask) : ouvertures = pads + vias (voir
    `_mask_opening_circles`), zones mask_openings (ouvertures forced),
    zones mask_keep_out (not of masque)."""
    apertures = {}
    body = []
    for x, y, d in _mask_opening_circles(state, layer):
        num = _aperture_number(apertures, "C", d)
        body.append(f"D{num}*")
        body.append(f"X{_coord(x)}Y{_coord(y)}D03*")
    for zone in state.data["constraints"].get("mask_openings", []):
        _region(body, zone, apertures, clear=False)
    for zone in state.data["constraints"].get("mask_keep_out", []):
        _region(body, zone, apertures, clear=True)
    header = _gerber_header(apertures, "mask", "SolderMask,Top" if layer == "top" else "SolderMask,Bot")
    return "\n".join(header + body + ["M02*", ""])


def _silkscreen_gerber(state, layer):
    """Silkscreen (F.SilkS/B.SilkS) : outline (courtyard) of each component."""
    apertures = {("C", 0.15): 10}
    header = _gerber_header(apertures, "silk", "Legend,Top" if layer == "top" else "Legend,Bot")
    body = ["D10*"]
    front = layer == "top"
    for ref, entry in sorted(state.data["placement"].items()):
        if (entry.get("layer", "top") == "top") != front:
            continue
        fp = entry.get("footprint") or {}
        w = float(fp.get("w_mm", 2.0))
        h = float(fp.get("h_mm", 2.0))
        rot = float(entry.get("rot", 0)) % 180
        if rot != 0:
            w, h = h, w
        x, y = float(entry["x"]), float(entry["y"])
        x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
        body.append(f"X{_coord(x0)}Y{_coord(y0)}D02*")
        body.append(f"X{_coord(x1)}Y{_coord(y0)}D01*")
        body.append(f"X{_coord(x1)}Y{_coord(y1)}D01*")
        body.append(f"X{_coord(x0)}Y{_coord(y1)}D01*")
        body.append(f"X{_coord(x0)}Y{_coord(y0)}D01*")
    # primitives silkscreen libres (board.silk)
    for el in state.data["board"].get("silk") or []:
        elayer = el.get("layer", "top")
        if (elayer == "top") != front and elayer in ("top", "bottom"):
            continue
        if el["kind"] == "text":
            # text exact in comment G04 + box englobante drawn
            body.append(f"G04 {el['text']}*")
            tw = len(el["text"]) * el["size"] * 0.6
            th = el["size"]
            x0, y0 = el["x"], el["y"] - th
            body.append(f"X{_coord(x0)}Y{_coord(y0)}D02*")
            body.append(f"X{_coord(x0 + tw)}Y{_coord(y0)}D01*")
            body.append(f"X{_coord(x0 + tw)}Y{_coord(y0 + th)}D01*")
            body.append(f"X{_coord(x0)}Y{_coord(y0 + th)}D01*")
            body.append(f"X{_coord(x0)}Y{_coord(y0)}D01*")
        elif el["kind"] == "line":
            body.append(f"X{_coord(el['x0'])}Y{_coord(el['y0'])}D02*")
            body.append(f"X{_coord(el['x1'])}Y{_coord(el['y1'])}D01*")
        elif el["kind"] == "logo":
            for poly in el.get("polys", []):
                if len(poly) < 3:
                    continue
                body.append("G36*")
                body.append(f"X{_coord(poly[0][0])}Y{_coord(poly[0][1])}D02*")
                for px, py in poly[1:]:
                    body.append(f"X{_coord(px)}Y{_coord(py)}D01*")
                body.append(f"X{_coord(poly[0][0])}Y{_coord(poly[0][1])}D01*")
                body.append("G37*")
        elif el["kind"] == "rect":
            x0, y0, x1, y1 = el["x0"], el["y0"], el["x1"], el["y1"]
            body.append(f"X{_coord(x0)}Y{_coord(y0)}D02*")
            body.append(f"X{_coord(x1)}Y{_coord(y0)}D01*")
            body.append(f"X{_coord(x1)}Y{_coord(y1)}D01*")
            body.append(f"X{_coord(x0)}Y{_coord(y1)}D01*")
            body.append(f"X{_coord(x0)}Y{_coord(y0)}D01*")
    return "\n".join(header + body + ["M02*", ""])


def write_pnp_csv(state, path, schematic=None):
    """File pick-and-place (centroid) CSV for the assembleuse.
    `schematic` (ou `state.schematic`) fournit value/footprint/MPNs des composants."""
    sch = schematic if schematic is not None else getattr(state, "schematic", None)
    comps = list(getattr(sch, "components", None) or [])
    lines = ["Ref;Value;Footprint;X_mm;Y_mm;Rot;Side;MPNs"]
    for ref, entry in sorted(state.data["placement"].items()):
        value, mpns, comp_fp = "", "", ""
        for c in comps:
            if getattr(c, "designator", None) == ref:
                value = getattr(c, "value", "") or ""
                mpns = ",".join(getattr(c, "mpns", []) or [])
                comp_fp = getattr(c, "footprint", "") or ""
                break
        fp = (entry.get("footprint") or {}).get("name", "") or comp_fp
        side = "top" if entry.get("layer", "top") == "top" else "bottom"
        lines.append(f"{ref};{value};{fp};{entry['x']:.3f};{entry['y']:.3f};"
                     f"{entry.get('rot', 0):g};{side};{mpns}")
    content = "\n".join(lines) + "\n"
    if path is not None:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    return content


def fab_package(state, outdir, schematic=None):
    """Folder complet for EMS : Gerber all layers + drill + IPC-2581 +
    .kicad_pcb + pnp.csv + bom.csv + README.txt. Returns the list of files."""
    from .ipc2581 import write_ipc2581
    from .kicad_pcb import write_kicad_pcb
    from .step_export import write_step
    from .render import render_drawing_svg
    os.makedirs(outdir, exist_ok=True)
    written = write_gerber(state, outdir, check=False)
    extra = {
        "F.Paste.gbr": _paste_gerber(state, "top"),
        "B.Paste.gbr": _paste_gerber(state, "bottom"),
        "F.Mask.gbr": _mask_gerber(state, "top"),
        "B.Mask.gbr": _mask_gerber(state, "bottom"),
        "F.SilkS.gbr": _silkscreen_gerber(state, "top"),
        "B.SilkS.gbr": _silkscreen_gerber(state, "bottom"),
    }
    for name, content in extra.items():
        p = os.path.join(outdir, name)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        written.append(p)
    pnp = os.path.join(outdir, "pnp.csv")
    write_pnp_csv(state, pnp, schematic=schematic)
    written.append(pnp)
    if schematic is not None:
        bom = os.path.join(outdir, "bom.csv")
        schematic.write_bom(bom)
        written.append(bom)
    write_ipc2581(state, os.path.join(outdir, "board.xml"))
    written.append(os.path.join(outdir, "board.xml"))
    write_kicad_pcb(state, os.path.join(outdir, "board.kicad_pcb"))
    written.append(os.path.join(outdir, "board.kicad_pcb"))
    write_step(state, os.path.join(outdir, "board.step"))
    written.append(os.path.join(outdir, "board.step"))
    render_drawing_svg(state, os.path.join(outdir, "drawing.svg"))
    written.append(os.path.join(outdir, "drawing.svg"))
    readme = os.path.join(outdir, "README.txt")
    with open(readme, "w", encoding="utf-8") as f:
        f.write("Package fabrication EMS (pcbc)\n"
                "- Gerber: F.Cu/B.Cu/In*.Cu, Edge.Cuts, F.Mask/B.Mask, F.SilkS/B.SilkS, F.Paste/B.Paste\n"
                "- drill.drl (Excellon, PTH + NPTH)\n"
                "- board.xml (IPC-2581), board.kicad_pcb (KiCad 8)\n"
                "- board.step (STEP AP214 3D : carte + pistes cuivre top/bottom + vernis + composants),\n"
                "  drawing.svg (vue de dessus cotée X/Y)\n"
                "- pnp.csv (pick-and-place), bom.csv (BOM avec colonne datasheet)\n")
    written.append(readme)
    return written
