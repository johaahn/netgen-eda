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
                     allow_via=True, via_cost=5.0, max_expansions=2000000):
    """A* en Rust. Retourne {"segments": [...], "vias": [...]} ou None."""
    if not HAS_RUST:
        return None
    from .drc import _bbox, _pad_positions, class_rules, clearance_between, ipc_rules
    from .planes import region_of
    board = state.data["board"]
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
                                    0 if pad["layer"] == "top" else 1])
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
        if plane.get("layer", "bottom") not in ("top", "bottom"):
            continue  # plan interne : ne bloque pas les couches signal
        x0, y0, x1, y1 = region_of(plane, board)
        c = float(plane.get("clearance_mm", clearance))
        layer_boxes.append([x0 - c, y0 - c, x1 + c, y1 + c, 0 if plane.get("layer", "bottom") == "top" else 1])
    segs = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        nw = float(entry.get("width_mm", class_rules(state, name)["trace_width_mm"]))
        pc = clearance_between(state, net, name) if net is not None else clearance
        for seg in entry.get("segments", []):
            w = float(seg.get("width_mm", nw))
            segs.append([seg["from"][0], seg["from"][1], seg["to"][0], seg["to"][1],
                         0 if seg.get("layer", "top") == "top" else 1, w + 2 * pc])
    circles = []
    for name, entry in state.data["routing"]["nets"].items():
        if name == net:
            continue
        for via in entry.get("vias", []):
            circles.append([via["x"], via["y"], float(via.get("pad_mm", 0.6)) / 2 + clearance, 3])
    payload = {
        "width": board["width_mm"], "height": board["height_mm"],
        "circles": circles,
        "grid": grid_mm, "clearance": clearance,
        "boxes": boxes, "layer_boxes": layer_boxes, "segs": segs,
        "start": list(start), "goal": list(goal),
        "start_layer": 0 if layer == "top" else 1,
        "pad_pts": pad_pts, "via_cost": via_cost, "allow_via": allow_via,
        "max_expansions": max_expansions,
    }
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
    for seg in data["segments"]:
        seg["width_mm"] = width
    for via in data["vias"]:
        via["drill_mm"] = rules["via_drill_mm"]
        via["pad_mm"] = rules["via_pad_mm"]
    return data
