"""Tests DRC façon KiCad, priorité P2 (~40 cas avancés), 100 % e2e via drc_check.
Cas P2 issus des tests KiCad (netclasses, custom rules, diff pairs, zones,
keepout, silk, courtyard, text, unconnected exclusions, regressions diverses).

Usage : python3 tests/test_kicad_drc_p2.py
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from pcbc.board.drc import run_drc
from tests.test_kicad_drc_p0 import base_state, add_pad, add_seg, add_via, drc, rules_of


def add_zone(state, net, layer="bottom", rect=(2, 2, 18, 18)):
    state.setdefault("planes", {})[f"Z{net}"] = {
        "net": net, "layer": layer, "rect": list(rect), "clearance_mm": 0.2}


def add_plane(state, net, layer="bottom"):
    state.setdefault("planes", {})[net] = {
        "net": net, "layer": layer, "polygon": [[0, 0], [20, 0], [20, 20], [0, 20]],
        "clearance_mm": 0.2}


def set_net_class(state, net, **kw):
    state.setdefault("rules", {}).setdefault("net_classes", {})["cls_" + net] = kw
    state["rules"].setdefault("net_class_of", {})[net] = "cls_" + net


# ---------------------------------------------------------------- P2
def test_P2_custom_clearance_rule():
    st = base_state()
    st["rules"]["custom_rules"] = [{"kind": "clearance", "net_a": "A", "net_b": "B", "value": 0.5}]
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.5, 18, 5.5)   # gap 0.3 : OK pour 0.2 mais < 0.5 custom
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P2_custom_clearance_rule_ok():
    st = base_state()
    st["rules"]["custom_rules"] = [{"kind": "clearance", "net_a": "A", "net_b": "B", "value": 0.5}]
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.8, 18, 5.8)   # gap 0.6 > 0.5 OK
    assert not [v for v in drc(st) if v.rule == "net_clearance"], rules_of(drc(st))

def test_P2_netclass_wider_clearance():
    st = base_state()
    set_net_class(st, "HV", clearance_mm=0.6)
    add_seg(st, "HV", 2, 5, 18, 5)
    add_seg(st, "B", 2, 5.5, 18, 5.5)   # gap 0.3 < 0.6
    assert [v for v in drc(st) if v.rule == "net_clearance"]

def test_P2_netclass_min_width():
    st = base_state()
    set_net_class(st, "PWR", min_trace_width_mm=0.5)
    add_seg(st, "PWR", 2, 5, 18, 5, w=0.3)  # < 0.5
    assert [v for v in drc(st) if v.rule == "min_trace_width"], rules_of(drc(st))

def test_P2_diff_pair_width_mismatch():
    st = base_state()
    st["rules"]["diff_pairs"] = [{"nets": ["DP", "DM"], "width_mm": 0.25, "gap_mm": 0.2}]
    add_seg(st, "DP", 2, 5, 18, 5, w=0.2)   # width != 0.25
    add_seg(st, "DM", 2, 5.4, 18, 5.4, w=0.2)
    errs = drc(st)
    assert any(v.rule == "diff_pair_width" for v in errs), rules_of(errs)

def test_P2_diff_pair_ok():
    st = base_state()
    st["rules"]["diff_pairs"] = [{"nets": ["DP", "DM"], "width_mm": 0.2, "gap_mm": 0.2}]
    add_seg(st, "DP", 2, 5, 18, 5, w=0.2)
    add_seg(st, "DM", 2, 5.4, 18, 5.4, w=0.2)  # gap pistes = 0.4-0.2 = 0.2 = gap OK
    errs = drc(st)
    assert not [v for v in errs if v.rule in ("diff_pair_width", "net_clearance")], rules_of(errs)

def test_P2_plane_overlap_different_nets():
    st = base_state()
    add_plane(st, "GND", layer="bottom")
    add_plane(st, "VCC", layer="bottom")   # 2 plans même couche, nets différents
    errs = drc(st)
    assert any(v.rule == "plane_overlap" for v in errs), rules_of(errs)

def test_P2_plane_same_net_ok():
    st = base_state()
    add_plane(st, "GND", layer="bottom")
    add_plane(st, "GND", layer="bottom")
    errs = drc(st)
    assert not [v for v in errs if v.rule == "plane_overlap"], rules_of(errs)

def test_P2_plane_via_other_net():
    st = base_state()
    add_plane(st, "GND", layer="bottom")
    add_via(st, "VCC", 10, 10)  # via VCC traverse le plan GND
    errs = drc(st)
    assert any(v.rule in ("plane_via_clearance", "net_clearance") for v in errs), rules_of(errs)

def test_P2_zone_clearance_seg():
    st = base_state()
    add_zone(st, "GND", layer="top", rect=(8, 8, 12, 12))
    add_seg(st, "A", 2, 10, 18, 10)  # traverse la zone GND
    errs = drc(st)
    assert any("plane" in v.rule or "zone" in v.rule or v.rule == "net_clearance" for v in errs), rules_of(errs)

def test_P2_keepout_copper():
    st = base_state()
    st.setdefault("constraints", {}).setdefault("keep_out", []).append(
        {"x0": 8, "y0": 8, "x1": 12, "y1": 12})
    add_seg(st, "A", 2, 10, 18, 10)
    assert [v for v in drc(st) if v.rule == "keep_out"], rules_of(drc(st))

def test_P2_silk_on_pad():
    st = base_state()
    add_pad(st, "R1", 10, 10, "A", w=1.0, h=1.0)
    st.setdefault("silkscreen", []).append({"type": "rect", "x0": 9.5, "y0": 9.5, "x1": 10.5, "y1": 10.5, "layer": "top"})
    errs = drc(st)
    assert any(v.rule == "silk_on_pad" for v in errs), rules_of(errs)

def test_P2_pad_grid_alignment_off():
    st = base_state()
    st["board"]["grid_mm"] = 0.5
    add_pad(st, "R1", 10.3, 10.0, "A")  # x=10.3 hors grille 0.5
    errs = drc(st)
    assert any(v.rule == "pad_grid_alignment" for v in errs), rules_of(errs)

def test_P2_pad_grid_alignment_ok():
    st = base_state()
    st["board"]["grid_mm"] = 0.5
    add_pad(st, "R1", 10.5, 10.0, "A")
    assert not [v for v in drc(st) if v.rule == "pad_grid_alignment"], rules_of(drc(st))

def test_P2_seg_on_board_edge():
    st = base_state()
    add_seg(st, "A", 0, 5, 20, 5)  # sur le bord x=0/20 -> limite, OK si dedans
    errs = drc(st)
    # bord exact = OK (pas hors board)
    assert not [v for v in errs if "board" in v.rule or "outline" in v.rule], rules_of(errs)

def test_P2_via_on_board_edge():
    st = base_state()
    add_via(st, "A", 0, 10)  # centre sur le bord -> pad dépasse
    errs = drc(st)
    assert errs, "via sur le bord attendu en violation"

def test_P2_multiple_violations_counted():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5, w=0.1)      # min width
    add_seg(st, "B", 2, 5.2, 18, 5.2)          # clearance
    add_seg(st, "C", 2, 30, 18, 30)            # hors board (board 20 haut)
    errs = drc(st)
    assert len(errs) >= 3, [str(v)[:50] for v in errs]

def test_P2_same_net_overlap_no_short():
    st = base_state()
    add_seg(st, "A", 2, 5, 18, 5)
    add_seg(st, "A", 5, 5, 10, 5)
    assert not [v for v in drc(st) if v.rule in ("short", "net_clearance")]

def test_P2_net_routed_flag():
    st = base_state()
    add_pad(st, "R1", 5, 10, "A")
    add_pad(st, "R2", 15, 10, "A")
    add_seg(st, "A", 5, 10, 15, 10)
    errs = drc(st)
    assert not [v for v in errs if v.rule == "net_routed"], rules_of(errs)

def test_P2_layer_specific_clearance():
    # clearance plus forte en couche interne
    st = base_state()
    st["board"]["layers"] = 4
    st["rules"]["custom_rules"] = [{"kind": "clearance", "net_a": "A", "net_b": "B", "value": 0.4, "layer": "L2"}]
    add_seg(st, "A", 2, 5, 18, 5)  # top
    add_seg(st, "B", 2, 5.4, 18, 5.4, layer="L2")  # gap 0.2 < 0.4 en L2
    errs = drc(st)
    assert any(v.rule == "net_clearance" for v in errs), rules_of(errs)

def test_P2_voltage_clearance():
    st = base_state()
    st["rules"].setdefault("net_options", {})["HV"] = {"voltage": 1000.0}
    st["rules"]["net_options"]["LV"] = {"voltage": 0.0}
    add_seg(st, "HV", 2, 5, 18, 5)
    add_seg(st, "LV", 2, 5.5, 18, 5.5)
    errs = drc(st)
    assert any(v.rule in ("voltage_clearance", "net_clearance") for v in errs), rules_of(errs)

def test_P2_via_type_blind_ok():
    st = base_state()
    st["board"]["layers"] = 4
    e = st["routing"]["nets"].setdefault("A", {"segments": [], "vias": []})
    e["vias"].append({"x": 10, "y": 10, "pad_mm": 0.6, "drill_mm": 0.3,
                      "from_layer": "L1", "to_layer": "L2", "type": "blind"})
    assert not [v for v in drc(st) if v.rule == "via_type"], rules_of(drc(st))

def test_P2_via_type_wrong_span():
    st = base_state()
    st["board"]["layers"] = 2
    e = st["routing"]["nets"].setdefault("A", {"segments": [], "vias": []})
    e["vias"].append({"x": 10, "y": 10, "pad_mm": 0.6, "drill_mm": 0.3,
                      "from_layer": "L1", "to_layer": "L4", "type": "through"})  # L4 n'existe pas en 2L
    errs = drc(st)
    assert errs, rules_of(errs)

def test_P2_length_match():
    st = base_state()
    st["rules"]["length_groups"] = [{"nets": ["A", "B"], "target_mm": 10.0, "tolerance_mm": 0.5}]
    add_seg(st, "A", 2, 5, 12, 5)   # 10mm
    add_seg(st, "B", 2, 8, 8, 8)     # 6mm -> hors tolérance
    errs = drc(st)
    assert any(v.rule == "length_match" for v in errs), rules_of(errs)

def test_P2_length_match_ok():
    st = base_state()
    st["rules"]["length_groups"] = [{"nets": ["A", "B"], "target_mm": 10.0, "tolerance_mm": 0.5}]
    add_seg(st, "A", 2, 5, 12, 5)
    add_seg(st, "B", 2, 8, 12, 8)   # 10mm aussi
    errs = drc(st)
    assert not [v for v in errs if v.rule == "length_match"], rules_of(errs)

def test_P2_diff_pair_skew():
    st = base_state()
    st["rules"]["diff_pairs"] = [{"nets": ["DP", "DM"], "width_mm": 0.2, "gap_mm": 0.2, "max_skew_mm": 0.5}]
    add_seg(st, "DP", 2, 5, 18, 5, w=0.2)    # 16mm
    add_seg(st, "DM", 2, 5.4, 15, 5.4, w=0.2) # 13mm -> skew 3mm > 0.5
    errs = drc(st)
    assert any(v.rule == "diff_pair_skew" for v in errs), rules_of(errs)

def test_P2_cutout_via():
    st = base_state()
    st["board"].setdefault("cutouts", []).append([[8, 8], [12, 8], [12, 12], [8, 12]])
    add_via(st, "A", 10, 10)  # via dans le cutout
    errs = drc(st)
    assert any(v.rule == "cutout_clearance" for v in errs), rules_of(errs)

def test_P2_npth_via_clearance():
    st = base_state()
    st["board"]["npth"] = [{"x": 10, "y": 10, "shape": {"type": "circle", "diameter_mm": 3.0}}]
    add_via(st, "A", 10, 11.6, pad=0.6, drill=0.3)  # pad bord 11.3, trou bord 11.5 -> gap -0.2
    errs = drc(st)
    assert any(v.rule == "npth_clearance" for v in errs), rules_of(errs)

def test_P2_npth_via_ok():
    st = base_state()
    st["board"]["npth"] = [{"x": 10, "y": 10, "shape": {"type": "circle", "diameter_mm": 3.0}}]
    add_via(st, "A", 10, 12.0, pad=0.6, drill=0.3)  # trou bord 11.5, pad bord 11.7 -> gap 0.2 ok
    errs = drc(st)
    assert not [v for v in errs if v.rule == "npth_clearance"], rules_of(errs)

def test_P2_two_pads_same_net_unrouted():
    st = base_state()
    add_pad(st, "R1", 5, 10, "A")
    add_pad(st, "R2", 15, 10, "A")
    add_pad(st, "R3", 10, 15, "B")
    errs = drc(st)
    assert any(v.rule in ("net_connectivity", "unconnected") for v in errs), rules_of(errs)

def test_P2_seg_pad_via_same_net_ok():
    st = base_state()
    add_pad(st, "R1", 5, 10, "A", w=1.0, h=1.0)
    add_seg(st, "A", 5, 10, 15, 10)
    add_via(st, "A", 15, 10)
    add_seg(st, "A", 15, 10, 15, 15)
    errs = drc(st)
    assert not [v for v in errs if v.rule in ("net_clearance", "short", "net_connectivity")], rules_of(errs)

def test_P2_board_outline_polygon():
    st = base_state()
    st["board"]["outline"] = [[2, 2], [18, 2], [18, 18], [2, 18]]
    add_seg(st, "A", 2, 5, 18, 5)   # dans le outline
    errs = drc(st)
    assert not [v for v in errs if v.rule == "board_outline"], rules_of(errs)

def test_P2_board_outline_violation():
    st = base_state()
    st["board"]["outline"] = [[2, 2], [18, 2], [18, 18], [2, 18]]
    add_seg(st, "A", 1, 5, 10, 5)   # x=1 hors outline
    errs = drc(st)
    assert [v for v in errs if v.rule == "board_outline"], rules_of(errs)

def test_P2_trace_width_grid():
    st = base_state()
    st["board"]["grid_mm"] = 0.1
    add_seg(st, "A", 2, 5, 18, 5, w=0.25)  # 0.25 non multiple de 0.1? si 0.25/0.1=2.5 -> violation
    errs = drc(st)
    assert any(v.rule == "trace_width_grid" for v in errs), rules_of(errs)

def test_P2_trace_width_grid_ok():
    st = base_state()
    st["board"]["grid_mm"] = 0.1
    add_seg(st, "A", 2, 5, 18, 5, w=0.2)   # 2 px
    errs = drc(st)
    assert not [v for v in errs if v.rule == "trace_width_grid"], rules_of(errs)

def test_P2_max_component_distance():
    st = base_state()
    st["rules"]["constraints"] = [{"kind": "max_distance", "refs": ["R1", "R2"], "max_mm": 5.0}]
    add_pad(st, "R1", 5, 10, "A")
    add_pad(st, "R2", 15, 10, "B")  # distance 10 > 5
    errs = drc(st)
    assert any(v.rule == "max_component_distance" for v in errs), rules_of(errs)

def test_P2_annular_ring_violation():
    st = base_state()
    add_via(st, "A", 10, 10, pad=0.4, drill=0.35)  # annular = 0.025
    errs = drc(st)
    assert any(v.rule == "annular_ring" for v in errs), rules_of(errs)

def test_P2_seg_seg_different_layers_ok():
    st = base_state()
    add_seg(st, "A", 2, 10, 18, 10, layer="top")
    add_seg(st, "B", 10, 2, 10, 18, layer="bottom")  # croise mais autre couche
    errs = drc(st)
    assert not [v for v in errs if v.rule in ("net_clearance", "short")], rules_of(errs)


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
    print(f"\n{npass}/{len(fns)} tests DRC P2 passent")
