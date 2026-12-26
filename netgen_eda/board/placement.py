"""Placement automatique : force-directed en Rust (netgen_rust, obligatoire).

Le Python pur a été supprimé. Build : cd rust && cargo build --release &&
cp target/release/libnetgen_rust.so netgen_rust.so (voir rust/build.sh).
"""

import json
import math

from .drc import ipc_rules
from .geometry import cutout_polygons, outline_polygon, polygon_centroid
from .router_rust import HAS_RUST, netgen_rust

if not HAS_RUST:
    raise ImportError(
        "netgen_rust (extension Rust) requise pour le placement : "
        "cd rust && cargo build --release && cp target/release/libnetgen_rust.so netgen_rust.so"
    )


def _size_of(footprints, ref):
    fp = (footprints or {}).get(ref) or {}
    return float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))


def auto_place(state, schematic, footprints=None, grid_mm=0.5, iterations=300,
               init_positions=None):
    """Place automatiquement les composants non fixés (Rust). Retourne {ref: (x, y, rot)}.

    `footprints` : {designator: {"w_mm","h_mm", ...}} ; défaut 2x2 mm.
    `init_positions` : {designator: (x, y) ou (x, y, rot)} positions de départ figées.
    La rotation n'est pas limitée aux pas de 90° : les boîtes tournées (OBB) sont
    gérées en collision (SAT) et chaque composant non fixé optimise son angle par
    pas de 15°. Si `board.outline` est défini (forme complexe), les composants sont
    maintenus dans le contour (hors `cutouts`) et la spirale de départ part du
    centroïde du polygone.
    """
    board = state.data["board"]
    w_board, h_board = float(board["width_mm"]), float(board["height_mm"])
    clearance = ipc_rules(board.get("ipc_class", "2"))["clearance_mm"]
    fixed = set(state.data["constraints"]["fixed_components"])

    comps = [c for c in schematic.components if getattr(c, "mounted", True)]
    refs = [c.designator for c in comps]
    idx = {r: i for i, r in enumerate(refs)}

    neighbors = {r: set() for r in refs}
    for net in schematic.nets:
        members = {p.component.designator for p in net.pins
                   if getattr(p.component, "designator", None)}
        for r in members:
            neighbors[r].update(members)

    pos = {}
    init_rot = {}
    for ref, entry in state.data["placement"].items():
        pos[ref] = (float(entry["x"]), float(entry["y"]))
        init_rot[ref] = float(entry.get("rot", 0))
    for ref, xy in (init_positions or {}).items():
        if ref in idx:
            pos[ref] = (float(xy[0]), float(xy[1]))
            if len(xy) > 2:
                init_rot[ref] = float(xy[2])
    outline = outline_polygon(board) if board.get("outline") else []
    # Barycentre de départ : centroïde du contour si forme complexe, sinon centre de la boîte.
    cx, cy = polygon_centroid(outline) if outline else (w_board / 2, h_board / 2)
    for i, ref in enumerate(refs):
        if ref not in pos:
            angle = i * 2.399963
            radius = grid_mm * 2 * math.sqrt(i + 1)
            pos[ref] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    sizes = {r: _size_of(footprints, r) for r in refs}
    payload = {
        "width": w_board, "height": h_board, "grid": grid_mm, "clearance": clearance,
        "refs": refs, "fixed": sorted(fixed),
        "sizes": [sizes[r] for r in refs],
        "neighbors": [sorted(idx[o] for o in neighbors[r] if o in idx) for r in refs],
        "init": [pos[r] for r in refs],
        "rots": [init_rot.get(r, 0) for r in refs],
        "outline": [list(pt) for pt in outline],
        "cutouts": [[list(pt) for pt in cut] for cut in cutout_polygons(board)],
        "iterations": iterations,
    }
    out = json.loads(netgen_rust.auto_place(json.dumps(payload)))
    placed = {}
    for i, ref in enumerate(refs):
        pos[ref] = tuple(out["pos"][i])
        init_rot[ref] = float(out["rots"][i])
    for ref in refs:
        if ref in fixed and ref in state.data["placement"]:
            continue
        x, y = pos[ref]
        fp = (footprints or {}).get(ref)
        state.place(ref, x, y, rot=init_rot.get(ref, 0), footprint=fp)
        placed[ref] = (x, y, init_rot.get(ref, 0))
    return placed
