"""Package de fabrication complet pour EMS (fabrication PCB + assemblage +
approvisionnement) :

- Gerber de TOUTES les couches : cuivre (F/B/In*), Edge.Cuts, perçage Excellon,
  **F.Paste/B.Paste** (pads SMD uniquement), **F.Mask/B.Mask** (ouvertures pads
  et vias), **F.SilkS/B.SilkS** (contours composants + référence) ;
- **pick-and-place** `pnp.csv` (ref, value, footprint, x, y, rot, side, mpns) ;
- **BOM** `bom.csv` (depuis le schéma si fourni) ;
- IPC-2581 + .kicad_pcb + README.txt -> `fab_package(state, outdir, schematic)`.
"""

import os

from .drc import _pad_positions
from .gerber_export import _aperture_number, _coord, _gerber_header, write_gerber


def _pad_layer_side(state, entry):
    return entry.get("layer", "top")


def _region(body, zone, apertures, clear=False):
    """Ajoute une région rectangulaire (G36/G37), en polarité clear si demandé."""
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
    """Couche pâte (F.Paste/B.Paste) : pads SMD (sans perçage), rétrécis de
    board.paste_shrink_pct, hors zones paste_keep_out."""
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
                continue  # THT : pas de pâte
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


def _mask_gerber(state, layer):
    """Masque de soudure (F.Mask/B.Mask) : ouvertures = pads + vias, pad + 2*mask_swell_mm
    (pad exposé mask=False : +0.2 mm de plus ; mask_opening_mm explicite sinon),
    zones mask_openings (ouvertures forcées), zones mask_keep_out (pas de masque)."""
    board = state.data["board"]
    swell = float(board.get("mask_swell_mm", 0.1))
    apertures = {}
    body = []
    front = layer == "top"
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
            num = _aperture_number(apertures, "C", d)
            body.append(f"D{num}*")
            body.append(f"X{_coord(pad['x'])}Y{_coord(pad['y'])}D03*")
    for name in sorted(state.data["routing"]["nets"]):
        for via in state.data["routing"]["nets"][name].get("vias", []):
            num = _aperture_number(apertures, "C", float(via.get("pad_mm", 0.6)) + 2 * swell)
            body.append(f"D{num}*")
            body.append(f"X{_coord(via['x'])}Y{_coord(via['y'])}D03*")
    for zone in state.data["constraints"].get("mask_openings", []):
        _region(body, zone, apertures, clear=False)
    for zone in state.data["constraints"].get("mask_keep_out", []):
        _region(body, zone, apertures, clear=True)
    header = _gerber_header(apertures, "mask", "SolderMask,Top" if front else "SolderMask,Bot")
    return "\n".join(header + body + ["M02*", ""])


def _silkscreen_gerber(state, layer):
    """Sérigraphie (F.SilkS/B.SilkS) : contour (courtyard) de chaque composant."""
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
    # primitives sérigraphie libres (board.silk)
    for el in state.data["board"].get("silk") or []:
        elayer = el.get("layer", "top")
        if (elayer == "top") != front and elayer in ("top", "bottom"):
            continue
        if el["kind"] == "text":
            # texte exact en commentaire G04 + boîte englobante dessinée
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


def write_pnp_csv(state, path):
    """Fichier pick-and-place (centroid) CSV pour l'assembleuse."""
    lines = ["Ref;Value;Footprint;X_mm;Y_mm;Rot;Side;MPNs"]
    for ref, entry in sorted(state.data["placement"].items()):
        comp = getattr(getattr(state, "schematic", None), "components", None) or []
        value, mpns = "", ""
        for c in comp:
            if getattr(c, "designator", None) == ref or c is getattr(state, "_comp_of", lambda r: None)(ref):
                value = getattr(c, "value", "") or ""
                mpns = ",".join(getattr(c, "mpns", []) or [])
                break
        fp = (entry.get("footprint") or {}).get("name", "")
        side = "top" if entry.get("layer", "top") == "top" else "bottom"
        lines.append(f"{ref};{value};{fp};{entry['x']:.3f};{entry['y']:.3f};"
                     f"{entry.get('rot', 0):g};{side};{mpns}")
    content = "\n".join(lines) + "\n"
    if path is not None:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    return content


def fab_package(state, outdir, schematic=None):
    """Dossier complet pour EMS : Gerber toutes couches + drill + IPC-2581 +
    .kicad_pcb + pnp.csv + bom.csv + README.txt. Retourne la liste des fichiers."""
    from .ipc2581 import write_ipc2581
    from .kicad_pcb import write_kicad_pcb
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
    write_pnp_csv(state, pnp)
    written.append(pnp)
    if schematic is not None:
        bom = os.path.join(outdir, "bom.csv")
        schematic.write_bom(bom)
        written.append(bom)
    write_ipc2581(state, os.path.join(outdir, "board.xml"))
    written.append(os.path.join(outdir, "board.xml"))
    write_kicad_pcb(state, os.path.join(outdir, "board.kicad_pcb"))
    written.append(os.path.join(outdir, "board.kicad_pcb"))
    readme = os.path.join(outdir, "README.txt")
    with open(readme, "w", encoding="utf-8") as f:
        f.write("Package fabrication EMS (netgen-eda)\n"
                "- Gerber: F.Cu/B.Cu/In*.Cu, Edge.Cuts, F.Mask/B.Mask, F.SilkS/B.SilkS, F.Paste/B.Paste\n"
                "- drill.drl (Excellon, PTH + NPTH)\n"
                "- board.xml (IPC-2581), board.kicad_pcb (KiCad 8)\n"
                "- pnp.csv (pick-and-place), bom.csv (BOM)\n")
    written.append(readme)
    return written
