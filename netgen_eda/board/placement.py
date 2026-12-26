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


def placement_stats(state, schematic=None):
    """Statistiques de la carte : surface (contour-aware), densité footprints, HPWL
    estimé depuis le placement, routage. Retourne un dict (affiché par `stats()`)."""
    from .drc import _component_dist, ipc_rules, net_length_mm
    from .geometry import cutout_polygons, outline_polygon, polygon_signed_area
    board = state.data["board"]
    if board.get("outline"):
        area = abs(polygon_signed_area(outline_polygon(board)))
        area -= sum(abs(polygon_signed_area(c)) for c in cutout_polygons(board))
    else:
        area = float(board["width_mm"]) * float(board["height_mm"])
    placement = state.data["placement"]
    fp_area = 0.0
    for e in placement.values():
        fp = e.get("footprint") or {}
        fp_area += float(fp.get("w_mm", 2.0)) * float(fp.get("h_mm", 2.0))
    clearance = ipc_rules(board.get("ipc_class", "2"))["clearance_mm"]
    refs = sorted(placement)
    min_gap = None
    for i, ra in enumerate(refs):
        for rb in refs[i + 1:]:
            d = _component_dist(placement[ra], placement[rb], clearance) - clearance
            if min_gap is None or d < min_gap:
                min_gap = d
    stats = {
        "board_area_mm2": area,
        "footprint_area_mm2": fp_area,
        "density_pct": 100.0 * fp_area / area if area > 0 else 0.0,
        "n_components": len(placement),
        "n_fixed": len(state.data["constraints"]["fixed_components"]),
        "min_component_gap_mm": min_gap,
    }
    if schematic is not None:
        centers = {ref: (float(e["x"]), float(e["y"])) for ref, e in placement.items()}
        hpwl = 0.0
        for net in schematic.nets:
            pts = [centers[p.component.designator] for p in net.pins
                   if getattr(p.component, "designator", None) in centers]
            if len(pts) >= 2:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                hpwl += (max(xs) - min(xs)) + (max(ys) - min(ys))
        stats["n_nets"] = len(schematic.nets)
        stats["hpwl_mm"] = hpwl
    routing = state.data["routing"]["nets"]
    stats["n_nets_routed"] = sum(1 for e in routing.values() if e.get("segments"))
    stats["trace_length_mm"] = sum(net_length_mm(state, n) for n, e in routing.items()
                                   if e.get("segments"))
    stats["n_vias"] = sum(len(e.get("vias", [])) for e in routing.values())
    return stats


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

    # Voisins de même rail d'alim (nets déclarés set_power / servis par un plan) :
    # attraction renforcée pour regrouper les composants d'une même alim près du plan.
    power_nets = set()
    try:
        from ..core_schematic import power_plans
        for net_names in power_plans(schematic).values():
            power_nets.update(net_names)
    except Exception:
        pass
    power_nets.update(p["net"] for p in state.data.get("planes", {}).values())
    power_neighbors = {r: set() for r in refs}
    for net in schematic.nets:
        name = getattr(net, "name", None)
        if name in power_nets:
            members = {p.component.designator for p in net.pins
                       if getattr(p.component, "designator", None)}
            for r in members:
                power_neighbors[r].update(members)

    # paires `near` (règles utilisateur) : attraction forte
    near_neighbors = {r: set() for r in refs}
    for rule in state.data["rules"]["custom_rules"]:
        if rule.get("kind") != "near":
            continue
        ra, rb = rule.get("ref_a"), rule.get("ref_b")
        if ra in idx and rb in idx:
            near_neighbors[ra].add(rb)
            near_neighbors[rb].add(ra)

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
    # Init en treillis sur les points valides de la carte (évite d'empiler la spirale
    # sur le bord intérieur d'un anneau) ; repli en spirale dorée si besoin.
    from .geometry import inside_board
    step = max(grid_mm * 8, 4.0)
    lattice = []
    yy = step / 2
    while yy < h_board and len(lattice) < len(refs):
        xx = step / 2
        while xx < w_board and len(lattice) < len(refs):
            if inside_board(state, xx, yy, margin=1.0):
                lattice.append((xx, yy))
            xx += step
        yy += step
    for i, ref in enumerate(refs):
        if ref not in pos:
            if i < len(lattice):
                pos[ref] = lattice[i]
            else:
                angle = i * 2.399963
                radius = grid_mm * 2 * math.sqrt(i + 1)
                pos[ref] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))

    sizes = {r: _size_of(footprints, r) for r in refs}
    payload = {
        "width": w_board, "height": h_board, "grid": grid_mm, "clearance": clearance,
        "refs": refs, "fixed": sorted(fixed),
        "sizes": [sizes[r] for r in refs],
        "neighbors": [sorted(idx[o] for o in neighbors[r] if o in idx) for r in refs],
        "power_neighbors": [sorted(idx[o] for o in power_neighbors[r] if o in idx) for r in refs],
        "near_neighbors": [sorted(idx[o] for o in near_neighbors[r] if o in idx) for r in refs],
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
