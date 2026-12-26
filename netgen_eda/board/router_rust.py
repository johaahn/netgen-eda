"""Accélérateur Rust (pyo3) pour le routeur A* — fallback Python si absent.

Build : cd rust && cargo build --release && cp target/release/libnetgen_rust.so netgen_rust.so
"""

import json
import os

try:
    import netgen_rust  # .so à côté, ou sur PYTHONPATH
    HAS_RUST = True
except ImportError:
    try:
        import importlib.util
        _so = os.path.join(os.path.dirname(__file__), "..", "..", "rust", "netgen_rust.so")
        if os.path.exists(_so):
            spec = importlib.util.spec_from_file_location("netgen_rust", _so)
            netgen_rust = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(netgen_rust)
            HAS_RUST = True
        else:
            HAS_RUST = False
    except Exception:
        HAS_RUST = False


def rust_astar_route(state, start, goal, net=None, layer="top", grid_mm=0.1,
                     allow_via=True, via_cost=5.0, max_expansions=2000000,
                     soft=False, penalty=3.0, history=None, time_budget_ms=2000):
    """A* en Rust. Retourne {"segments": [...], "vias": [...]} ou None."""
    if not HAS_RUST:
        return None
    from .drc import _bbox, _pad_positions, class_rules, clearance_between, ipc_rules, layer_order, via_span
    from .planes import region_of
    board = state.data["board"]
    order = layer_order(state)
    nl = len(order)
    lidx = {name: i for i, name in enumerate(order)}
    def L(name):
        return lidx.get(name, 0 if name == "top" else nl - 1)
    rules = ipc_rules(board.get("ipc_class", "2"))
    clearance = rules["clearance_mm"]
    target_pads = set()
    pad_pts = []
    if net is not None:
        for ref, entry in state.data["placement"].items():
            for pad in _pad_positions(ref, entry):
                if pad["net"] == net:
                    target_pads.add(ref)
                    pad_pts.append([pad["x"], pad["y"], pad["size_mm"] / 2 + clearance + 2 * grid_mm,
                                    L(pad["layer"])])
    boxes = []
    for ref, entry in state.data["placement"].items():
        if ref in target_pads:
            continue
        boxes.append(list(_bbox(entry)))
    for zone in state.data["constraints"]["keep_out"] + state.data["constraints"].get("routing_keep_out", []):
        boxes.append([zone["x0"], zone["y0"], zone["x1"], zone["y1"]])
    layer_boxes = []
    for pname, plane in state.data.get("planes", {}).items():
        if net is not None and plane["net"] == net:
            continue
        if plane.get("layer", "bottom") not in order:
            continue  # couche inconnue du stackup : ignorée
        x0, y0, x1, y1 = region_of(plane, board)
        c = float(plane.get("clearance_mm", clearance)) + rules["trace_width_mm"] / 2
        layer_boxes.append([x0 - c, y0 - c, x1 + c, y1 + c, L(plane["layer"])])
    segs_all = []
    soft_segs = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        nw = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        pc = clearance_between(state, net, name) if net is not None else clearance
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", nw))
            row = [seg["from"][0], seg["from"][1], seg["to"][0], seg["to"][1],
                   L(seg.get("layer", "top")), w + 2 * pc]
            if soft:
                soft_segs.append(row + [penalty])
            else:
                segs_all.append(row)
    vias_all = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        for via in entry.get("vias", []):
            i, j = via_span(state, via)
            mask = 0
            for l in range(i, j + 1):
                mask |= 1 << l
            vias_all.append([via["x"], via["y"], float(via.get("pad_mm", 0.6)) / 2 + clearance, mask])
    # DELTA : seules les pistes/vias routées depuis le dernier appel sont envoyées
    # (le marquage cumulatif ROUTED est conservé côté Rust entre les appels)
    sent = state.data.setdefault("_routed_sent", {"segs": 0, "vias": 0})
    segs = segs_all[sent["segs"]:]
    circles = vias_all[sent["vias"]:]
    sent["segs"] = len(segs_all)
    sent["vias"] = len(vias_all)
    # trous non métallisés (NPTH) et découpes internes : obstacles statiques, toutes couches
    from .geometry import cutout_polygons, npth_circle_obstacles, outline_polygon, polygon_circle_obstacles
    full_mask = (1 << nl) - 1
    for hole in board.get("npth") or []:
        for cx, cy, r in npth_circle_obstacles(hole, step_mm=grid_mm):
            circles.append([cx, cy, r + clearance + rules["trace_width_mm"] / 2, full_mask])
    for cut in cutout_polygons(board):
        for cx, cy, r in polygon_circle_obstacles(cut, step_mm=grid_mm):
            circles.append([cx, cy, r + clearance + rules["trace_width_mm"] / 2, full_mask])
    outline = outline_polygon(board) if board.get("outline") else []
    import uuid as _uuid
    payload = {
        "board_uid": str(state.data.get("_board_uid") or state.data.setdefault("_board_uid", _uuid.uuid4())),
        "width": board["width_mm"], "height": board["height_mm"],
        "circles": circles,
        "outline": [list(pt) for pt in outline],
        "cutout_polys": [[list(pt) for pt in cut] for cut in cutout_polygons(board)],
        "grid": grid_mm, "clearance": clearance,
        "boxes": boxes, "layer_boxes": layer_boxes, "segs": segs,
        "start": list(start), "goal": list(goal),
        "start_layer": L(layer),
        "n_layers": nl, "layer_names": list(order),
        "pad_pts": pad_pts, "via_cost": via_cost, "allow_via": allow_via,
        "max_expansions": max_expansions,
        "soft_segs": soft_segs, "history": [list(h) for h in (history or [])],
        "time_budget_ms": int(time_budget_ms),
    }
    # id numérique du net routé (pour la grille owner : owner==net_id est déblocable)
    net_ids = state.data.setdefault("_net_ids", {})
    payload["net_id"] = net_ids.setdefault(net, len(net_ids) + 2) if net is not None else 0
    # PAS de fenêtre de recherche : l'A* Rust couvre la carte entière (grille fixe,
    # buffers statiques réutilisés, aucune allocation à l'exécution)
    out = netgen_rust.astar_route(json.dumps(payload))
    if out == "null":
        return None
    data = json.loads(out)
    width = None
    if net is not None:
        entry = state.data["routing"]["nets"].get(net)
        if entry is not None and "width_mm" in entry:
            width = entry["width_mm"]
    width = width or (class_rules(state, net)["trace_width_mm"] if net is not None else rules["trace_width_mm"])
    # la largeur de piste se conforme à la grille : multiple de board.grid_mm
    from .geometry import board_grid_mm
    _g = board_grid_mm(state.data["board"])
    import math as _m
    width = _m.ceil(width / _g - 1e-9) * _g  # multiple de la grille, jamais sous la largeur min
    for seg in data["segments"]:
        seg["width_mm"] = width
    for via in data["vias"]:
        via["drill_mm"] = rules["via_drill_mm"]
        via["pad_mm"] = rules["via_pad_mm"]
    return data
