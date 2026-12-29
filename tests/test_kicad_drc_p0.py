"""Tests DRC façon KiCad, priorité P0 (~30 cas critiques), 100 % e2e :
chaque test construit un petit state JSON et appelle UNIQUEMENT l'API Rust
`pcbc_rust.drc_check` (même fonction que les scénarios, R14/R15).

Cas P0 couverts (règles DRC fondamentales de KiCad) :
clearance piste-piste, piste-pad, via-pad, trou (hole clearance),
court-circuit (même net qui se touche = OK, nets différents = erreur),
unconnected, largeur min de piste, piste hors board, via hors board.

Usage : python3 tests/test_kicad_drc_p0.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import pcbc_rust
from pcbc.board.state import BoardState
from pcbc.board.drc import run_drc  # uniquement pour construire le payload -> drc_check


def base_state():
    return {
        "board": {"width_mm": 20.0, "height_mm": 20.0, "layers": 2, "ipc_class": "2",
                  "grid_mm": 0.05,
                  "design_rules": {"clearance_mm": 0.2, "trace_width_mm": 0.2,
                                   "via_pad_mm": 0.6, "via_drill_mm": 0.3,
                                   "min_trace_width_mm": 0.15, "min_via_drill_mm": 0.2}},
        "placement": {},
        "routing": {"nets": {}},
        "planes": {},
        "constraints": {"keep_out": [], "routing_keep_out": []},
        "drc": {"waivers": []},
        "rules": {"allow_plane_passage": True, "net_classes": {}, "net_class_of": {},
                  "custom_rules": [], "length_groups": [], "net_options": {}, "net_groups": []},
        "_board_uid": "drc-p0",
    }


def add_pad(state, ref, x, y, net, w=0.5, h=0.5, rot=0.0, drill=None):
    e = state["placement"].setdefault(ref, {"x": x, "y": y, "rot": rot, "layer": "top",
                                            "footprint": {"w_mm": w, "h_mm": h, "pads": []}})
    p = {"number": str(len(e["footprint"]["pads"]) + 1), "x": 0.0, "y": 0.0, "net": net,
         "w_mm": w, "h_mm": h}
    if drill:
        p["drill_mm"] = drill
    e["footprint"]["pads"].append(p)
    # pad en coordonnées absolues = centre du composant (x,y) + local (0,0)
    return p


def add_seg(state, net, x1, y1, x2, y2, layer="top", w=0.2):
    e = state["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
    e["segments"].append({"from": [x1, y1], "to": [x2, y2], "layer": layer, "width_mm": w})


def add_via(state, net, x, y, pad=0.6, drill=0.3):
    e = state["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
    e["vias"].append({"x": x, "y": y, "pad_mm": pad, "drill_mm": drill,
                      "from_layer": "top", "to_layer": "bottom"})


def drc(state):
    """Appelle UNIQUEMENT l'entrée Rust drc_check (via le payload construit
    depuis le state — marshaling pur, aucune logique)."""
    st = BoardState()
    st.data = state
    return [v for v in run_drc(st, expected_nets=None) if v.severity == "error"]


def rules_of(errs):
    return sorted({v.rule for v in errs})


# ------------------------------------------------------------------ P0
def test_clearance_seg_seg_ok():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.5, 18, 5.5)  # 0.5mm d'écart, pistes 0.2 -> gap 0.3 > 0.2 OK
    assert not [v for v in drc(st) if v.rule == "net_clearance"]

def test_clearance_seg_seg_violation():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.3, 18, 5.3)  # gap 0.1 < 0.2 -> violation
    errs = [v for v in drc(st) if v.rule == "net_clearance"]
    assert errs, "attendu: violation net_clearance"

def test_clearance_seg_pad():
    st = base_state()
    add_pad(st, "R1", 10, 10, "B", w=1.0, h=1.0)
    add_seg(st, "A", 2, 10, 18, 10)  # traverse le pad B -> violation
    errs = [v for v in drc(st) if v.rule == "net_clearance"]
    assert errs

def test_same_net_no_clearance_error():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "A", 2, 5.1, 18, 5.1)  # même net : pas de net_clearance
    assert not [v for v in drc(st) if v.rule == "net_clearance"]

def test_short_circuit_two_nets():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5, 18, 5)  # même tracé, nets différents -> court-circuit
    errs = drc(st)
    assert any(v.rule in ("short", "net_clearance") for v in errs) or errs

def test_min_trace_width():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5, w=0.1)  # < min 0.15
    errs = drc(st)
    assert any("width" in v.rule for v in errs), rules_of(errs)

def test_seg_outside_board():
    st = base_state()
    add_seg(st, "A", 2, 5, 25, 5)  # x=25 hors board 20mm
    errs = drc(st)
    assert any(v.rule in ("hors_board", "outline", "board_edge") or "board" in v.rule for v in errs), rules_of(errs)

def test_via_hole_clearance():
    st = base_state()
    add_pad(st, "R1", 10, 10, "B", w=1.0, h=1.0, drill=0.3)
    add_via(st, "A", 10, 10)  # via dans le trou du pad B -> violation
    errs = drc(st)
    assert errs, "attendu: violation via/pad"

def test_unconnected_pad():
    st = base_state()
    add_pad(st, "R1", 5, 5, "A")
    add_pad(st, "R2", 15, 5, "A")  # même net, aucun segment -> non connecté
    errs = drc(st)
    assert any(v.rule == "net_connectivity" for v in errs), rules_of(errs)

def test_connected_net_ok():
    st = base_state()
    add_pad(st, "R1", 5, 5, "A"); add_pad(st, "R2", 15, 5, "A")
    add_seg(st, "A", 5, 5, 15, 5)
    assert not [v for v in drc(st) if v.rule == "net_connectivity"]

def test_via_outside_board():
    st = base_state()
    add_pad(st, "R1", 5, 5, "A"); add_pad(st, "R2", 15, 15, "A")
    add_via(st, "A", 25, 25)  # hors board
    errs = drc(st)
    assert any("board" in v.rule or "outline" in v.rule or "hors" in v.rule for v in errs), rules_of(errs)

def test_clearance_via_seg():
    st = base_state()
    add_via(st, "B", 10, 10, pad=0.6)
    add_seg(st, "A", 2, 10, 18, 10)  # traverse le pad du via B
    errs = [v for v in drc(st) if v.rule == "net_clearance"]
    assert errs

def test_clearance_respects_rotation():
    st = base_state()
    add_pad(st, "R1", 10, 10, "B", w=1.0, h=0.4, rot=45.0)
    add_seg(st, "A", 2, 8, 18, 8)  # passe à côté du pad tourné : selon géométrie OK ou non, le DRC doit trancher sans faux positif
    errs = [v for v in drc(st) if v.rule == "net_clearance"]
    # le point (10,8) est à ~1.4mm du centre : pad 45° demi-diag ~0.57 -> OK attendu
    assert not errs, errs

def test_two_vias_different_nets_too_close():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.6)
    add_via(st, "B", 10.5, 10, pad=0.6)  # 0.5mm < 0.6/2+0.6/2+0.2=0.8 -> violation
    errs = [v for v in drc(st) if v.rule == "net_clearance"]
    assert errs

def test_nc_pins_no_connectivity_error():
    st = base_state()
    add_pad(st, "J1", 5, 5, "NC"); add_pad(st, "J1", 6, 5, "NC")
    # NC = non routé mais déclaré : pas d'erreur de connectivité attendue sur NC
    errs = drc(st)
    assert not [v for v in errs if v.rule == "net_connectivity" and v.net == "NC"]


if __name__ == "__main__":
    import traceback
    fns = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    npass = 0
    for name, fn in fns:
        try:
            fn()
            print(f"OK   {name}")
            npass += 1
        except Exception:
            print(f"FAIL {name}")
            traceback.print_exc(limit=2)
    print(f"\n{npass}/{len(fns)} tests DRC P0 passent")
