"""Helper partagé (R14) : tous les tests unitaires passent par la MÊME API
Rust que les scénarios complets — `pcbc_rust.route` / `pcbc_rust.unroute`.
Aucun appel au routeur Python legacy dans les tests migrés.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pcbc.board.router_rust import pcbc_rust, HAS_RUST  # noqa: E402
from pcbc.board.state import BoardState  # noqa: E402
from pcbc.board.drc import run_drc  # noqa: E402


def _normalize(state):
    """Complète les clés attendues par l'API Rust si le BoardState ne les a pas."""
    d = state.data if isinstance(state, BoardState) else state
    b = d.setdefault("board", {})
    # uid unique par géométrie de board : la grille ROUTED Rust est globale et
    # dimensionnée au premier appel pour ce uid.
    # uid explicite prioritaire : sinon la grille ROUTED Rust (globale au
    # processus) serait partagée entre tests de même géométrie.
    d.setdefault("_board_uid", "test-%sx%s-%s" % (b.get("width_mm"), b.get("height_mm"), b.get("layers")))
    b.setdefault("design_rules", {"clearance_mm": 0.2, "trace_width_mm": 0.2,
                                  "via_pad_mm": 0.6, "via_drill_mm": 0.3,
                                  "min_trace_width_mm": 0.15, "min_via_drill_mm": 0.2})
    b.setdefault("grid_mm", 0.05)
    dr = b["design_rules"]
    d.setdefault("routing", {}).setdefault("nets", {})
    d.setdefault("planes", {})
    d.setdefault("constraints", {"keep_out": [], "routing_keep_out": []})
    d.setdefault("drc", {"waivers": []})
    d.setdefault("rules", {"net_classes": {}, "net_class_of": {}, "custom_rules": [],
                           "length_groups": [], "net_options": {}, "net_groups": []})
    for e in d.get("placement", {}).values():
        for p in (e.get("footprint") or {}).get("pads", []):
            if "w_mm" not in p and "size_mm" in p:
                p["w_mm"] = p["h_mm"] = p["size_mm"]
    return d


def route(state, nets, grid_mm=0.05, engine="astar"):
    """Route des nets via l'API unique (R14). 3 moteurs :
    engine="astar" (défaut) -> A* Rust ; engine="pns" -> port PNS Rust (entiers nm,
    bit-exact vs oracle, R17) ; engine="kicad" -> lib PNS KiCad vendor (pns_kicad).
    Applique les résultats dans state.data. Retourne le dict results {net: {...}}."""
    assert engine in ("astar", "pns", "kicad"), f"engine inconnu: {engine}"
    if engine == "kicad":
        from pcbc.board.pns_kicad import route_kicad
        if isinstance(state, dict):
            from pcbc.board.state import BoardState
            st = BoardState()
            st.data = state
            state = st
        return route_kicad(state, nets, grid_mm=grid_mm)
    assert HAS_RUST, "extension Rust requise (R14)"
    d = _normalize(state)
    dr = d["board"]["design_rules"]
    out = json.loads(pcbc_rust.route(
        json.dumps({"state": d, "route_nets": list(nets), "grid": grid_mm, "engine": engine}), None))
    results = out["results"]
    for net, r in results.items():
        if not r.get("ok"):
            continue
        e = d["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        e["segments"] = [{"from": s[0:2], "to": s[2:4], "layer": s[4], "width_mm": s[5]}
                         for s in r.get("segments", [])]
        e["vias"] = [{"x": v[0], "y": v[1], "from_layer": v[2], "to_layer": v[3],
                      "pad_mm": dr["via_pad_mm"], "drill_mm": dr["via_drill_mm"]}
                     for v in r.get("vias", [])]
    return results


def unroute(state, nets):
    """Rip-up via pcbc_rust.unroute (même entrée que les scénarios)."""
    assert HAS_RUST, "extension Rust requise (R14)"
    d = _normalize(state)
    pcbc_rust.unroute(json.dumps({"state": d, "nets": list(nets)}))
    for net in nets:
        e = d["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        e["segments"] = []
        e["vias"] = []


def drc_errors(state, expected_nets=None):
    st = state if isinstance(state, BoardState) else _wrap(state)
    return [v for v in run_drc(st, expected_nets=expected_nets) if v.severity == "error"]


def _wrap(d):
    st = BoardState()
    st.data = d
    return st
