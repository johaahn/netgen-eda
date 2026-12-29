"""Moteur PNS KiCad (oracle vendor, GPL) exposé comme engine="kicad" de route().
Même contrat que le moteur A* Rust : state pcbc -> segments/vias appliqués
en retour. Tout passe en coordonnées entières nm (R17).
"""

import ctypes
import json
import os

from .drc import _pad_positions, layer_order


def _wrap(d):
    from .state import BoardState
    st = BoardState()
    st.data = d
    return st

_NM = 1_000_000.0
_SO = os.path.join(os.path.dirname(__file__), "..", "..", "vendor", "kicad-pns",
                   "build", "libpns_oracle.so")
_lib = None


def _load():
    global _lib
    if _lib is None:
        _lib = ctypes.CDLL(os.path.abspath(_SO))
        _lib.pns_route_json.restype = ctypes.c_char_p
        _lib.pns_route_json.argtypes = [ctypes.c_char_p]
    return _lib


def build_oracle_payload(state, nets):
    """state pcbc -> JSON oracle (nm entiers)."""
    d = state.data if hasattr(state, "data") else state
    board = d["board"]
    order = layer_order(state if hasattr(state, "data") else _wrap(d))
    lidx = {n: i for i, n in enumerate(order)}
    nl = len(order)
    clr = float(board.get("design_rules", {}).get("clearance_mm", 0.2))
    dr = board.get("design_rules", {})
    obstacles = []
    for ref, entry in d["placement"].items():
        pl = lidx.get(entry.get("layer", "top"), 0)
        for p in _pad_positions(ref, entry):
            net = p.get("net") or ""
            if not net:
                continue
            w = float(p.get("w_mm", p.get("size_mm", 1.0)))
            h = float(p.get("h_mm", p.get("w_mm", p.get("size_mm", 1.0))))
            obstacles.append({
                "kind": "pad", "net": net, "at": [round(p["x"] * _NM), round(p["y"] * _NM)],
                "w": round(w * _NM), "h": round(h * _NM), "layer": pl,
                "pth": bool(p.get("drill_mm")), "rot": float(p.get("rot", 0.0)),
            })
    for name, e in d["routing"]["nets"].items():
        nw = float(e.get("width_mm", 0.2))
        for s in e.get("segments", []):
            obstacles.append({
                "kind": "seg", "net": name,
                "a": [round(s["from"][0] * _NM), round(s["from"][1] * _NM)],
                "b": [round(s["to"][0] * _NM), round(s["to"][1] * _NM)],
                "w": round(float(s.get("width_mm", nw)) * _NM),
                "layer": lidx.get(s.get("layer", "top"), 0),
            })
        for v in e.get("vias", []):
            obstacles.append({
                "kind": "via", "net": name,
                "at": [round(v["x"] * _NM), round(v["y"] * _NM)],
                "diam": round(float(v.get("pad_mm", 0.6)) * _NM),
                "drill": round(float(v.get("drill_mm", 0.3)) * _NM),
                "lo": 0, "hi": nl - 1,
            })
    jobs = []
    for net in nets:
        pads = [p for ref, e in d["placement"].items() for p in _pad_positions(ref, e)
                if p.get("net") == net]
        if len(pads) < 2:
            continue
        pads.sort(key=lambda p: (p["x"], p["y"]))
        p0 = pads[0]
        for p1 in pads[1:]:
            jobs.append({
                "net": net, "width_nm": round(float(d["routing"]["nets"].get(net, {}).get(
                    "width_mm", dr.get("trace_width_mm", 0.2))) * _NM),
                "via_diam_nm": round(float(dr.get("via_pad_mm", 0.6)) * _NM),
                "via_drill_nm": round(float(dr.get("via_drill_mm", 0.3)) * _NM),
                "start": [round(p0["x"] * _NM), round(p0["y"] * _NM)],
                "goal": [round(p1["x"] * _NM), round(p1["y"] * _NM)],
                "layer": lidx.get(p0.get("layer", "top"), 0),
            })
    return {
        "board": {"layers": nl},
        "clearance_nm": round(clr * _NM),
        "obstacles": obstacles,
        "jobs": jobs,
    }


def route_kicad(state, nets, grid_mm=0.05):
    """Route via la lib PNS KiCad (vendor). Retourne {net: {"ok", "segments", "vias"}}
    avec coordonnées en mm (float), comme le moteur A*."""
    payload = build_oracle_payload(state, nets)
    out = json.loads(_load().pns_route_json(json.dumps(payload).encode()).decode())
    results = {}
    segs_by_net = {}
    for job in out.get("jobs", []):
        net = job["net"]
        e = segs_by_net.setdefault(net, {"segments": [], "vias": []})
        for s in job.get("segments", []):
            e["segments"].append({
                "from": [s[0] / _NM, s[1] / _NM], "to": [s[2] / _NM, s[3] / _NM],
                "layer": layer_order(state.data)[s[4]] if s[4] < len(layer_order(state.data)) else "top",
                "width_mm": s[5] / _NM,
            })
        for v in job.get("vias", []):
            e["vias"].append({"x": v[0] / _NM, "y": v[1] / _NM})
    for net in nets:
        e = segs_by_net.get(net, {"segments": [], "vias": []})
        results[net] = {"ok": bool(e["segments"]), "segments": e["segments"], "vias": e["vias"]}
        if e["segments"]:
            entry = state.data["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
            entry["segments"] = e["segments"]
            entry["vias"] = e["vias"]
    return results
