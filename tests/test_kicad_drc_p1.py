"""Tests DRC façon KiCad, priorité P1 (~30 cas), 100 % e2e :
mêmes règles que P0 mais cas plus fins issus des tests KiCad
(qa/tests/pcbnew/drc/test_drc_physical_clearance.cpp, test_drc_hole_clearance*,
 test_drc_via_stack.cpp, test_drc_linewidth.cpp, test_drc_copper_outside_board*,
 test_drc_keepout_disallow.cpp, test_drc_regressions.cpp, ...).

Chaque test construit un state et appelle UNIQUEMENT drc_check (R14/R15).

Usage : python3 tests/test_kicad_drc_p1.py
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from pcbc.board.state import BoardState
from pcbc.board.drc import run_drc
from tests.test_kicad_drc_p0 import base_state, add_pad, add_seg, add_via, drc, rules_of


def add_npth(state, x, y, d=3.0):
    state["board"].setdefault("npth", []).append(
        {"x": x, "y": y, "shape": {"type": "circle", "diameter_mm": d}})


def add_cutout(state, pts):
    state["board"].setdefault("cutouts", []).append(pts)


def add_keepout(state, x0, y0, x1, y1):
    state.setdefault("constraints", {}).setdefault("routing_keep_out", []).append(
        {"x0": x0, "y0": y0, "x1": x1, "y1": y1})


# ---------------------------------------------------------------- P1
def test_P1_seg_seg_clearance_exact_boundary():
    # gap exactement = clearance -> OK (pas de violation au contact)
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)          # w 0.2
    add_seg(st, "B", 2, 5.4, 18, 5.4)       # gap = 0.4-0.2 = 0.2 = clearance -> OK
    assert not [v for v in drc(st) if v.rule == "net_clearance"], rules_of(drc(st))

def test_P1_seg_seg_clearance_just_under():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.39, 18, 5.39)     # gap 0.19 < 0.2
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P1_pad_seg_clearance_ok():
    st = base_state()
    add_pad(st, "R1", 10, 10, "B", w=1.0, h=1.0)
    add_seg(st, "A", 2, 10.7, 18, 10.7)     # pad bord à y=10.5, piste à 10.7 w0.2 -> gap 0.1? non: 10.7-0.1=10.6, pad haut 10.5 -> gap 0.1 <0.2
    # écart correct : piste à 10.7 -> violation attendue
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P1_pad_seg_clearance_ok_far():
    st = base_state()
    add_pad(st, "R1", 10, 10, "B", w=1.0, h=1.0)
    add_seg(st, "A", 2, 10.8, 18, 10.8)     # gap = 10.8-0.1-10.5 = 0.2 = clearance -> OK
    assert not [v for v in drc(st) if v.rule == "net_clearance"]

def test_P1_via_via_clearance():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.6, drill=0.3)
    add_via(st, "B", 10, 10.9, pad=0.6, drill=0.3)  # gap = 0.9-0.6 = 0.3 > 0.2 OK
    assert not [v for v in drc(st) if v.rule == "net_clearance"], rules_of(drc(st))

def test_P1_via_via_clearance_violation():
    st = base_state()
    add_via(st, "A", 10, 10)
    add_via(st, "B", 10, 10.7)              # gap = 0.7-0.6 = 0.1 < 0.2
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P1_via_seg_clearance():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.6)
    add_seg(st, "B", 2, 10.5, 18, 10.5)      # gap = 0.5-0.3-0.1 = 0.1 < 0.2
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P1_hole_to_hole():
    st = base_state()
    add_via(st, "A", 10, 10, drill=0.3)
    add_via(st, "B", 10, 10.4, drill=0.3)  # trous: gap = 0.4-0.3 = 0.1 < 0.2 (hole-to-hole)
    errs = drc(st)
    assert errs, "attendu violation hole-to-hole"

def test_P1_hole_clearance_ok():
    st = base_state()
    add_via(st, "A", 10, 10, drill=0.3)
    add_via(st, "B", 10, 10.8, drill=0.3)   # pads: gap 0.8-0.6=0.2 ok ; trous: 0.8-0.3=0.5 ok
    assert not [v for v in drc(st) if v.rule in ("net_clearance", "hole_clearance")], rules_of(drc(st))

def test_P1_min_via_drill():
    st = base_state()
    add_via(st, "A", 10, 10, drill=0.1)   # < min 0.2
    assert any(v.rule == "min_via_drill" for v in drc(st)), rules_of(drc(st))

def test_P1_min_via_pad():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.3, drill=0.2)  # pad 0.3, drill 0.2 -> annular 0.05
    errs = drc(st)
    assert any(v.rule in ("min_via_pad", "annular_ring") for v in errs), rules_of(errs)

def test_P1_via_ok():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.6, drill=0.3)
    assert not drc(st), [str(v) for v in drc(st)]

def test_P1_via_outside_board():
    st = base_state()
    add_via(st, "A", 25, 10)               # hors board 20mm
    errs = drc(st)
    assert errs, "via hors board attendu"

def test_P1_seg_via_outside_board():
    st = base_state()
    add_seg(st, "A", 2, 5, 25, 5)
    errs = drc(st)
    assert any("board" in v.rule or "outline" in v.rule for v in errs), rules_of(errs)

def test_P1_npth_clearance():
    st = base_state()
    add_npth(st, 10, 10, d=3.0)
    add_seg(st, "A", 2, 8.2, 18, 8.2)       # trou bord à y=8.5, piste à 8.2 w0.2 -> gap 0.2? 8.5-(8.2+0.1)=0.2 ok
    assert not [v for v in drc(st) if v.rule == "npth_clearance"], rules_of(drc(st))

def test_P1_npth_clearance_violation():
    st = base_state()
    add_npth(st, 10, 10, d=3.0)
    add_seg(st, "A", 2, 8.4, 18, 8.4)       # 8.5-(8.4+0.1)=0.0 < 0.2 -> violation
    assert [v for v in drc(st) if v.rule == "npth_clearance"]

def test_P1_cutout_clearance():
    st = base_state()
    add_cutout(st, [[8, 8], [12, 8], [12, 12], [8, 12]])
    add_seg(st, "A", 2, 7.7, 18, 7.7)       # cutout bord y=8, piste 7.7+0.1=7.8 -> gap 0.2 ok
    assert not [v for v in drc(st) if v.rule == "cutout_clearance"], rules_of(drc(st))

def test_P1_cutout_clearance_violation():
    st = base_state()
    add_cutout(st, [[8, 8], [12, 8], [12, 12], [8, 12]])
    add_seg(st, "A", 2, 7.9, 18, 7.9)       # gap = 8-8.0 = 0 < 0.2
    assert [v for v in drc(st) if v.rule == "cutout_clearance"]

def test_P1_routing_keepout():
    st = base_state()
    add_keepout(st, 8, 8, 12, 12)
    add_seg(st, "A", 2, 10, 18, 10)         # traverse le keepout
    assert [v for v in drc(st) if v.rule == "routing_keep_out"], rules_of(drc(st))

def test_P1_routing_keepout_ok():
    st = base_state()
    add_keepout(st, 8, 8, 12, 12)
    add_seg(st, "A", 2, 5, 18, 5)           # loin du keepout
    assert not [v for v in drc(st) if v.rule == "routing_keep_out"]

def test_P1_trace_width_ok():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5, w=0.2)
    assert not [v for v in drc(st) if v.rule == "min_trace_width"]

def test_P1_trace_width_violation():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5, w=0.1)
    assert [v for v in drc(st) if v.rule == "min_trace_width"]

def test_P1_component_clearance_violation():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=2.0, h=2.0)
    add_pad(st, "R2", 11.5, 10, "B", w=2.0, h=2.0)  # boîtiers 2mm : gap 11.5-1-1=... chevauchement
    errs = drc(st)
    assert any(v.rule == "component_clearance" for v in errs), rules_of(errs)

def test_P1_component_clearance_ok():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=2.0, h=2.0)
    add_pad(st, "R2", 13, 10, "B", w=2.0, h=2.0)   # gap 1mm > 0.2
    assert not [v for v in drc(st) if v.rule == "component_clearance"], rules_of(drc(st))

def test_P1_unconnected_net():
    st = base_state()
    add_pad(st, "R1", 5, 10, "A")
    add_pad(st, "R2", 15, 10, "A")          # même net, rien de routé
    errs = drc(st)
    assert any(v.rule in ("net_connectivity", "unconnected") for v in errs), rules_of(errs)

def test_P1_connected_net_ok():
    st = base_state()
    add_pad(st, "R1", 5, 10, "A")
    add_pad(st, "R2", 15, 10, "A")
    add_seg(st, "A", 5, 10, 15, 10)
    errs = drc(st)
    assert not [v for v in errs if v.rule in ("net_connectivity", "unconnected")], rules_of(errs)

def test_P1_same_net_touch_ok():
    st = base_state()
    add_seg(st, "A", 2, 5, 10, 5)
    add_seg(st, "A", 10, 5, 18, 5)          # même net qui se touche = OK
    assert not [v for v in drc(st) if v.rule in ("short", "net_clearance")]

def test_P1_crossing_nets_violation():
    st = base_state()
    add_seg(st, "A", 2, 10, 18, 10)
    add_seg(st, "B", 10, 2, 10, 18)         # croise A
    errs = drc(st)
    assert any(v.rule in ("net_clearance", "short") for v in errs), rules_of(errs)

def test_P1_pad_drill_too_small():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=0.5, h=0.5, drill=0.4)  # annular = 0.05 < min -> violation
    errs = drc(st)
    assert any(v.rule in ("annular_ring", "min_via_drill", "hole_size") for v in errs), rules_of(errs)

def test_P1_annular_ring_ok():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=1.0, h=1.0, drill=0.4)  # annular = (1-0.4)/2 = 0.3
    assert not drc(st), [str(v) for v in drc(st)]

def test_P1_two_vias_same_spot_different_nets():
    st = base_state()
    add_via(st, "A", 10, 10)
    add_via(st, "B", 10, 10)               # même position, nets différents
    errs = drc(st)
    assert errs

def test_P1_seg_to_pad_same_net_ok():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=1.0, h=1.0)
    add_seg(st, "A", 2, 10, 10, 10)          # même net -> OK
    assert not [v for v in drc(st) if v.rule in ("net_clearance", "short")]


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    npass = 0
    for name, fn in fns:
        try:
            fn()
            print(f"OK   {name}")
            npass += 1
        except Exception:
            print(f"FAIL {name}")
            traceback.print_exc(limit=2)
    print(f"\n{npass}/{len(fns)} tests DRC P1 passent")
