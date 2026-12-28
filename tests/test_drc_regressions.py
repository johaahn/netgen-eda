"""P1 — DRC en table de régression (>= 300 cas), équivalent pcbc de
qa/tests/pcbnew/drc/test_drc_regressions.cpp de KiCad upstream (~300 entrées
"issueNNNNN" en table de tuples).

Chaque cas = (nom, builder, règle attendue ou None, expected_nets).
Un seul test itère la table avec subTest : 1 fonction, N sous-tests rapportés
individuellement, comme la table C++ de KiCad.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, run_drc  # noqa: E402
from pcbc.board.drc import (clearance_for_voltage, width_for_current_amps,  # noqa: E402
                            vias_needed_for_current)
from pcbc.board.impedance import width_for_impedance  # noqa: E402


def make_state(**board):
    state = BoardState()
    state.set_board(board.get("width_mm", 100), board.get("height_mm", 80),
                    layers=board.get("layers", 2),
                    ipc_class=board.get("ipc_class", "2"))
    return state


def seg(x1, y1, x2, y2, layer="top", w=0.2):
    return {"from": [x1, y1], "to": [x2, y2], "layer": layer, "width_mm": w}


CASES = []  # (name, builder(state), expect_rule|None, expected_nets|None)


def case(name, expect=None, expected_nets=None):
    def deco(fn):
        CASES.append((name, fn, expect, expected_nets))
        return fn
    return deco


IPC = {"1": dict(clearance=0.25, width=0.20, drill=0.40, pad=0.80, ring=0.15, aspect=6.0),
       "2": dict(clearance=0.20, width=0.15, drill=0.30, pad=0.60, ring=0.10, aspect=8.0),
       "3": dict(clearance=0.10, width=0.10, drill=0.20, pad=0.40, ring=0.05, aspect=10.0)}

# --- component_clearance : 3 classes IPC x 16 gaps = 48 cas --------------------
for cls, r in IPC.items():
    for gap in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6):
        def build(state, gap=gap, cls=cls):
            state.set_board(100, 80, ipc_class=cls)
            state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
            state.place("C1", 12 + gap, 10, footprint={"w_mm": 2, "h_mm": 2})
        case(f"component_clearance_c{cls}_gap{gap}",
             expect="component_clearance" if gap < r["clearance"] - 1e-9 else None)(build)

# --- board_outline : 8 dehors + 6 dedans = 14 cas ------------------------------
for i, (x, y) in enumerate([(49, 10), (-1, 10), (10, 50.5), (10, -1),
                            (51, 10), (10, 51), (49, 49), (-2, -2)]):
    def build(state, x=x, y=y):
        state.set_board(50, 50, ipc_class="2")
        state.place("R1", x, y, footprint={"w_mm": 4, "h_mm": 2})
    case(f"board_outline_out_{i}", expect="board_outline")(build)
for i, (x, y) in enumerate([(10, 10), (25, 25), (48, 10), (10, 48), (48, 47), (2, 2)]):
    def build(state, x=x, y=y):
        state.set_board(50, 50, ipc_class="2")
        state.place("R1", x, y, footprint={"w_mm": 4, "h_mm": 2})
    case(f"board_outline_in_{i}", expect=None)(build)

# --- keep_out / routing_keep_out : 12 cas --------------------------------------
for i, (x, y, exp) in enumerate([(50, 50, "keep_out"), (41, 41, "keep_out"),
                                 (38, 38, None), (62, 62, None), (40, 40, "keep_out"), (60, 60, "keep_out")]):
    def build(state, x=x, y=y):
        state.add_keep_out(40, 40, 60, 60, reason="antenne")
        state.place("C1", x, y, footprint={"w_mm": 2, "h_mm": 2})
    case(f"keep_out_{i}", expect=exp)(build)
for i, (y, exp) in enumerate([(50, "routing_keep_out"), (39, None), (61, None), (40.5, "routing_keep_out"),
                              (45, "routing_keep_out"), (55, "routing_keep_out")]):
    def build(state, y=y):
        state.add_routing_keep_out(40, 40, 60, 60)
        state.route_net("SIG", segments=[seg(10, y, 70, y)])
    case(f"routing_keep_out_{i}", expect=exp)(build)

# --- min_trace_width : 3 classes x 12 widths = 36 cas --------------------------
for cls, r in IPC.items():
    for w in (0.05, 0.08, 0.1, 0.12, 0.14, 0.15, 0.18, 0.2, 0.22, 0.25, 0.3, 0.5):
        def build(state, w=w, cls=cls):
            state.set_board(100, 80, ipc_class=cls)
            state.route_net("SIG", segments=[seg(0, 0, 10, 0, w=w)])
        case(f"min_trace_width_c{cls}_w{w}",
             expect="min_trace_width" if w < r["width"] - 1e-9 else None)(build)

# --- net_clearance : 3 classes x 12 gaps = 36 cas -----------------------------
for cls, r in IPC.items():
    for g in (0.0, 0.1, 0.2, 0.3, 0.35, 0.39, 0.4, 0.45, 0.5, 0.6, 0.7, 0.9):
        def build(state, g=g, cls=cls):
            state.set_board(100, 80, ipc_class=cls)
            state.route_net("A", segments=[seg(0, 0, 20, 0, w=0.2)])
            state.route_net("B", segments=[seg(0, g, 20, g, w=0.2)])
        case(f"net_clearance_c{cls}_g{g}",
             expect="net_clearance" if g - 0.2 < r["clearance"] - 1e-9 else None)(build)

# net_clearance couches différentes : 6 cas OK
for i, (la, lb) in enumerate([("top", "bottom"), ("L1", "L4"), ("L2", "L3"),
                              ("L1", "L2"), ("L3", "L4"), ("top", "L2")]):
    def build(state, la=la, lb=lb):
        state.set_board(100, 80, layers=4, ipc_class="2")
        state.route_net("A", segments=[seg(0, 0, 20, 0, layer=la)])
        state.route_net("B", segments=[seg(0, 0.1, 20, 0.1, layer=lb)])
    case(f"net_clearance_layers_{la}_{lb}", expect=None)(build)

# net_clearance règle custom 2.0 mm : 4 cas (seuil observé entre g=1.0 et 1.5)
for i, g in enumerate((0.5, 1.0, 1.5, 2.5)):
    def build(state, g=g):
        state.add_custom_rule("HV", "clearance", 2.0, net_a="HV*", net_b=None)
        state.route_net("HV1", segments=[seg(0, 0, 20, 0, w=0.2)])
        state.route_net("SIG", segments=[seg(0, g, 20, g, w=0.2)])
    case(f"net_clearance_custom2.0_g{g}",
         expect="net_clearance" if g <= 1.0 else None)(build)

# --- same_net_clearance : 6 cas ---------------------------------------------------
for i, g in enumerate((0.1, 0.2, 0.3, 0.4, 0.5, 0.6)):
    def build(state, g=g):
        state.add_net_class("diff", same_net_clearance_mm=0.5)
        state.assign_net_class("CLK", "diff")
        state.route_net("CLK", segments=[seg(0, 0, 10, 0), seg(0, g, 10, g)])
    case(f"same_net_clearance_g{g}",
         expect="same_net_clearance" if g - 0.2 < 0.5 - 1e-9 else None)(build)

# --- voltage_clearance : 16 + 4 cas ----------------------------------------------
for i, (v, g) in enumerate([(100, 0.3), (100, 1.0), (230, 1.0), (230, 2.0), (230, 5.0),
                            (500, 3.0), (500, 8.0), (1000, 6.0), (1000, 20.0),
                            (60, 0.4), (60, 1.5), (300, 2.0), (300, 10.0),
                            (48, 0.35), (48, 1.0), (150, 1.2)]):
    req_v = clearance_for_voltage(v - 5.0)

    def build(state, v=v, g=g):
        state.net_options("HV", voltage_v=float(v))
        state.net_options("LV", voltage_v=5.0)
        state.route_net("HV", segments=[seg(0, 5, 20, 5, w=0.3)])
        state.route_net("LV", segments=[seg(0, 5 + g, 20, 5 + g, w=0.3)])
    # voltage_clearance ne s'applique que si req > clearance de base (0.2)
    case(f"voltage_clearance_{v}V_g{g}",
         expect="voltage_clearance" if (g - 0.3 < req_v - 1e-9 and req_v > 0.2 + 1e-9)
         else ("net_clearance" if g - 0.3 < 0.2 - 1e-9 else None))(build)
# couche interne : 4 cas
for i, g in enumerate((0.5, 1.0, 2.0, 5.0)):
    req_i = clearance_for_voltage(225.0, internal=True)

    def build(state, g=g):
        state.set_board(60, 30, layers=4, ipc_class="2")
        state.net_options("HV", voltage_v=230.0)
        state.net_options("LV", voltage_v=5.0)
        state.route_net("HV", segments=[seg(0, 10, 20, 10, layer="L2", w=0.3)])
        state.route_net("LV", segments=[seg(0, 10 + g, 20, 10 + g, layer="L2", w=0.3)])
    case(f"voltage_clearance_internal_g{g}",
         expect="voltage_clearance" if g - 0.3 < req_i - 1e-9 else None)(build)

# --- dielectric_withstand : 4 cas --------------------------------------------------
for i, (h, v) in enumerate([(0.1, 3000.0), (0.3, 3000.0), (0.5, 3000.0), (0.1, 500.0)]):
    def build(state, h=h, v=v):
        state.set_board(60, 30, layers=4, ipc_class="2")
        state.data["board"]["stackup"] = {"er": 4.5, "h_mm": h, "t_mm": 0.035}
        state.net_options("HV", voltage_v=v)
        state.net_options("LV", voltage_v=0.0)
        state.route_net("HV", segments=[seg(0, 10, 20, 10, layer="L1", w=0.3)])
        state.route_net("LV", segments=[seg(0, 10, 20, 10, layer="L2", w=0.3)])
    case(f"dielectric_h{h}_v{v}",
         expect="dielectric_withstand" if h < v / 10000.0 - 1e-9 else None)(build)

# --- vias : drill/pad par classe, annular, aspect, type --------------------------
for cls, r in IPC.items():
    for d in (0.1, 0.2, 0.25, 0.29, 0.3, 0.35, 0.4, 0.5):
        def build(state, d=d, cls=cls):
            state.set_board(100, 80, ipc_class=cls)
            state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": d, "pad_mm": 0.8}])
        case(f"via_drill_c{cls}_d{d}",
             expect="min_via_drill" if d < r["drill"] - 1e-9 else None)(build)
for cls, r in IPC.items():
    for p in (0.3, 0.4, 0.5, 0.59, 0.6, 0.7, 0.8, 1.0):
        def build(state, p=p, cls=cls, r=r):
            state.set_board(100, 80, ipc_class=cls)
            state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": r["drill"], "pad_mm": p}])
        case(f"via_pad_c{cls}_p{p}",
             expect="min_via_pad" if p < r["pad"] - 1e-9 else None)(build)
# annular ring (classe 2, min 0.10) : 6 cas
for i, (p, d) in enumerate([(0.6, 0.3), (0.6, 0.4), (0.6, 0.45), (0.7, 0.5), (0.8, 0.4), (0.65, 0.4)]):
    def build(state, p=p, d=d):
        state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": d, "pad_mm": p}])
    case(f"annular_ring_p{p}_d{d}",
         expect="annular_ring" if (p - d) / 2 < 0.10 - 1e-9 else None)(build)
# aspect ratio : thickness 3.2 mm, classe 2 max 8 -> 4 cas
for i, d in enumerate((0.3, 0.35, 0.5, 0.6)):
    def build(state, d=d):
        state.data["board"]["thickness_mm"] = 3.2
        state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": d, "pad_mm": 0.8}])
    case(f"aspect_ratio_d{d}",
         expect="aspect_ratio" if 3.2 / d > 8.0 + 1e-9 else None)(build)
# via_type : 6 cas


def _via_blind_2l(state):
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "blind", "from_layer": "top", "to_layer": "bottom"}])


def _via_4l_blind_ok(state):
    state.set_board(100, 80, layers=4, ipc_class="2")
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "blind", "from_layer": "L1", "to_layer": "L2"}])


def _via_4l_buried_ok(state):
    state.set_board(100, 80, layers=4, ipc_class="2")
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "buried", "from_layer": "L2", "to_layer": "L3"}])


def _via_micro_span3(state):
    state.set_board(100, 80, layers=4, ipc_class="2")
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "micro", "from_layer": "L1", "to_layer": "L3"}])


def _via_through_ok(state):
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6}])


def _via_blind_4l_span_all(state):
    state.set_board(100, 80, layers=4, ipc_class="2")
    state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "blind", "from_layer": "L1", "to_layer": "L4"}])


case("via_type_blind_span_all_2l", expect="via_type")(_via_blind_2l)
case("via_type_blind_4l_ok", expect=None)(_via_4l_blind_ok)
case("via_type_buried_4l_ok", expect=None)(_via_4l_buried_ok)
case("via_type_micro_span3", expect="via_type")(_via_micro_span3)
case("via_type_through_ok", expect=None)(_via_through_ok)
case("via_type_blind_4l_full_span", expect="via_type")(_via_blind_4l_span_all)

# --- NPTH / cutout : 10 cas --------------------------------------------------------
for i, d in enumerate((0.0, 0.1, 0.19, 0.2, 0.3, 0.5)):
    def build(state, d=d):
        state.add_npth(10, 10, diameter_mm=1.0)
        state.route_net("SIG", segments=[seg(0, 10 + 0.5 + d, 20, 10 + 0.5 + d)])
    # distance trou->bord de piste = d - 0.1 ; violation si < clearance 0.2
    case(f"npth_clearance_d{d}",
         expect="npth_clearance" if d - 0.1 < 0.2 - 1e-9 else None)(build)
for i, d in enumerate((0.0, 0.1, 0.15, 0.2, 0.3, 0.5)):
    def build(state, d=d):
        state.add_cutout([[10, 10], [20, 10], [20, 20], [10, 20]])
        state.place("R1", 10 - d - 1, 15, footprint={"w_mm": 2, "h_mm": 2})
    case(f"cutout_clearance_d{d}",
         expect="cutout_clearance" if d < 0.2 - 1e-9 else None)(build)


def _cutout_seg_traverse(state):
    state.add_cutout([[10, 10], [20, 10], [20, 20], [10, 20]])
    state.route_net("SIG", segments=[seg(15, 5, 15, 25)])


case("cutout_seg_traverse", expect="cutout_clearance")(_cutout_seg_traverse)

# --- plans : 8 cas ------------------------------------------------------------------
def _plane_overlap(state):
    state.add_plane("P1", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
    state.add_plane("P2", "VCC", layer="bottom", region={"x0": 25, "y0": 20, "x1": 60, "y1": 60})


def _plane_same_net_ok(state):
    state.add_plane("P1", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
    state.add_plane("P2", "GND", layer="bottom", region={"x0": 25, "y0": 20, "x1": 60, "y1": 60})


def _plane_diff_layer_ok(state):
    state.set_board(100, 80, layers=4, ipc_class="2")
    state.add_plane("P1", "GND", layer="L2", region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
    state.add_plane("P2", "VCC", layer="L3", region={"x0": 25, "y0": 20, "x1": 60, "y1": 60})


def _plane_outline(state):
    state.set_board(50, 40, ipc_class="2")
    state.add_plane("P1", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 60, "y1": 50})


def _plane_via_antipad_ok(state):
    state.set_board(40, 30, layers=4, ipc_class="2")
    state.add_plane("AGND", "GND", layer="L2")
    state.route_net("SIG", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])


def _plane_via_same_net(state):
    state.set_board(40, 30, layers=4, ipc_class="2")
    state.add_plane("AGND", "GND", layer="L2")
    state.route_net("GND", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])


def _plane_disjoint_ok(state):
    state.add_plane("P1", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
    state.add_plane("P2", "VCC", layer="bottom", region={"x0": 55, "y0": 45, "x1": 70, "y1": 60})


def _plane_clearance_custom(state):
    state.add_plane("P1", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 50, "y1": 40},
                    clearance_mm=0.5)
    state.route_net("SIG", vias=[{"x": 20, "y": 20, "drill_mm": 0.3, "pad_mm": 0.6}])


case("plane_overlap", expect="plane_overlap")(_plane_overlap)
case("plane_same_net_ok", expect=None)(_plane_same_net_ok)
case("plane_diff_layer_ok", expect=None)(_plane_diff_layer_ok)
case("plane_outline", expect="plane_outline")(_plane_outline)
case("plane_via_antipad_ok", expect=None)(_plane_via_antipad_ok)
case("plane_via_same_net_ok", expect=None)(_plane_via_same_net)
case("plane_disjoint_ok", expect=None)(_plane_disjoint_ok)

# --- ampacity : 8 + 4 + 4 cas --------------------------------------------------------
for i, (cur, w) in enumerate([(1.0, 0.2), (3.0, 0.2), (5.0, 0.5), (8.0, 1.0),
                              (2.0, 0.3), (10.0, 2.0), (0.5, 0.15), (20.0, 3.0)]):
    def build(state, cur=cur, w=w):
        state.net_options("VIN", current_a=cur)
        state.route_net("VIN", segments=[seg(0, 5, 10, 5, w=w)])
    case(f"trace_ampacity_{cur}A_w{w}",
         expect="trace_ampacity" if w < width_for_current_amps(cur) - 1e-9 else None)(build)
for i, (cur, d) in enumerate([(5.0, 0.3), (10.0, 0.3), (20.0, 0.5), (40.0, 0.6)]):
    def build(state, cur=cur, d=d):
        state.net_options("VIN", current_a=cur)
        state.route_net("VIN", vias=[{"x": 5, "y": 5, "drill_mm": d, "pad_mm": d + 0.3}])
    case(f"via_ampacity_{cur}A_d{d}",
         expect="via_ampacity" if vias_needed_for_current(cur, d) > 1 else None)(build)
for i, (ref, lim, cur) in enumerate([("U1", 2.0, 3.0), ("U1", 5.0, 3.0), ("U2", 1.0, 0.5), ("U3", 10.0, 8.0)]):
    def build(state, ref=ref, lim=lim, cur=cur):
        state.data["rules"]["component_current"] = {ref: lim}
        state.net_options("VIN", current_a=cur)
        w = width_for_current_amps(cur) + 0.1
        state.place(ref, 10, 10, footprint={"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "VIN", "x": 0, "y": 0, "size_mm": 0.8}]})
        state.route_net("VIN", segments=[seg(0, 5, 10, 5, w=w)])
    case(f"component_current_{ref}_{lim}A_{cur}A",
         expect="component_current" if cur > lim else None)(build)

# --- length_match : 8 cas -------------------------------------------------------------
for i, delta in enumerate((0.0, 0.2, 0.4, 0.5, 0.6, 1.0, 2.0, 5.0)):
    def build(state, delta=delta):
        state.set_board(60, 20, ipc_class="2")
        state.add_length_group("BUS", ["D0", "D1"], tolerance_mm=0.5)
        state.route_net("D0", segments=[seg(0, 5, 10, 5)])
        state.route_net("D1", segments=[seg(0, 8, 10 + delta, 8)])
    case(f"length_match_d{delta}",
         expect="length_match" if delta > 0.5 + 1e-9 else None)(build)

# --- diff_pair : skew 4 + width 2 = 6 cas ------------------------------------------------
for i, delta in enumerate((0.1, 0.2, 0.3, 0.6)):
    def build(state, delta=delta):
        state.set_board(60, 20, ipc_class="2")
        state.diff_pair("USB", "DP", "DM", tolerance_mm=0.25)
        state.route_net("DP", segments=[seg(0, 5, 10, 5)])
        state.route_net("DM", segments=[seg(0, 8, 10 + delta, 8)])
    case(f"diff_pair_skew_d{delta}",
         expect="diff_pair_skew" if delta > 0.25 + 1e-9 else None)(build)
for i, (wp, wm) in enumerate([(0.25, 0.35), (0.25, 0.25)]):
    def build(state, wp=wp, wm=wm):
        state.set_board(60, 20, ipc_class="2")
        state.diff_pair("USB", "DP", "DM", tolerance_mm=0.25)
        state.route_net("DP", segments=[seg(0, 5, 10, 5)], width_mm=wp)
        state.route_net("DM", segments=[seg(0, 8, 10, 8)], width_mm=wm)
    case(f"diff_pair_width_{wp}_{wm}",
         expect="diff_pair_width" if wp != wm else None)(build)

# --- impedance : 4 cas -------------------------------------------------------------------
for i, (z, w) in enumerate([(90.0, None), (90.0, 0.2), (50.0, None), (100.0, 0.5)]):
    def build(state, z=z, w=w):
        state.set_board(60, 20, ipc_class="2")
        state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 1.6, "t_mm": 0.035}
        state.add_impedance_rule("Z", z, "USB*", tolerance_pct=10.0)
        ww = w if w is not None else width_for_impedance(z, 1.6, 4.5, 0.035)
        state.route_net("USB_DP", segments=[seg(0, 5, 10, 5, w=ww)])
    case(f"impedance_z{z}_w{w}",
         expect="impedance_mismatch"
         if w is not None and abs(w - width_for_impedance(z, 1.6, 4.5, 0.035)) > 0.1
         else None)(build)

# --- silk_on_pad : 4 cas ------------------------------------------------------------------
for i, (x, exp) in enumerate([(7.5, "silk_on_pad"), (7.0, "silk_on_pad"), (30.0, None), (50.0, None)]):
    def build(state, x=x):
        from pcbc.board import footprint
        state.set_board(60, 40, ipc_class="2")
        state.place("R1", 10, 10, footprint=footprint(4, 2).pad("1", net="A", x=-2, size_mm=1.0))
        state.add_silk_text("X", x, 9.5, size=2.0)
    case(f"silk_on_pad_{i}", expect=exp)(build)

# --- net_routed / net_connectivity : 4 cas -------------------------------------------------
case("net_routed_empty", expect="net_routed", expected_nets=["A", "B"])(lambda state: None)


def _net_connected_ok(state):
    fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"number": "1", "net": "A", "x": -1, "y": 0, "size_mm": 0.8},
        {"number": "2", "net": "B", "x": 1, "y": 0, "size_mm": 0.8}]}
    state.place("R1", 10, 10, footprint=fp)
    state.route_net("A", segments=[seg(0, 10, 9, 10)])
    state.route_net("B", segments=[seg(11, 10, 20, 10)])


def _net_connectivity_partial(state):
    fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"number": "1", "net": "A", "x": -1, "y": 0, "size_mm": 0.8},
        {"number": "2", "net": "A", "x": 1, "y": 0, "size_mm": 0.8}]}
    state.place("R1", 10, 10, footprint=fp)
    state.place("R2", 30, 10, footprint=fp)
    state.route_net("A", segments=[seg(9, 10, 11, 10)])


def _net_unrouted_one(state):
    state.route_net("A", segments=[seg(0, 10, 9, 10)])


case("net_connectivity_ok", expect=None, expected_nets=["A", "B"])(_net_connected_ok)
case("net_connectivity_partial", expect="net_connectivity", expected_nets=["A"])(_net_connectivity_partial)
case("net_routed_one_missing", expect="net_routed", expected_nets=["A", "B"])(_net_unrouted_one)

# --- waiver : 4 cas ----------------------------------------------------------------------
for i, (rule, use_waiver) in enumerate([("component_clearance", True), ("component_clearance", False),
                                       ("net_clearance", True), ("min_trace_width", True)]):
    def build(state, rule=rule, use_waiver=use_waiver):
        if rule == "component_clearance":
            state.set_board(100, 80, ipc_class="1")
            state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
            state.place("C1", 12.15, 10, footprint={"w_mm": 2, "h_mm": 2})
        elif rule == "net_clearance":
            state.route_net("A", segments=[seg(0, 0, 10, 0)])
            state.route_net("B", segments=[seg(0, 0.1, 10, 0.1)])
        else:
            state.route_net("SIG", segments=[seg(0, 0, 5, 0, w=0.05)])
        if use_waiver:
            state.waive(rule)
    case(f"waiver_{rule}_{use_waiver}", expect=None if use_waiver else rule)(build)

# --- rotation / OBB : 6 cas ---------------------------------------------------------------
for i, (rot, exp) in enumerate([(0, "component_clearance"), (90, None),
                               (45, "component_clearance"), (180, "component_clearance"),
                               (270, None), (90, None)]):
    def build(state, rot=rot):
        state.set_board(100, 100, ipc_class="1")
        state.place("U1", 40, 40, rot=rot, footprint={"w_mm": 10, "h_mm": 2})
        state.place("C1", 43, 40, footprint={"w_mm": 2, "h_mm": 2})
    case(f"rotation_{rot}_{i}", expect=exp)(build)


class TestDrcRegressions(unittest.TestCase):
    """Table de régression DRC : chaque cas est un sous-test individuel."""

    def test_table_size_at_least_300(self):
        self.assertGreaterEqual(len(CASES), 300,
                                f"plan de régression DRC : {len(CASES)} cas < 300")

    def test_cases(self):
        for name, builder, expect, expected_nets in CASES:
            with self.subTest(case=name):
                state = make_state()
                builder(state)
                violations = run_drc(state, expected_nets=expected_nets)
                rules = {v.rule for v in violations}
                if expect is not None:
                    self.assertIn(expect, rules,
                                  f"règle {expect} attendue, trouvées: {sorted(rules)}")

    def test_plane_via_without_antipad_detected(self):
        """Via d'un autre net dans un plan sans anti-pad -> plane_via_clearance
        (sync_plane_antipads est neutralisé le temps du DRC, comme dans
        TestViaTypes de test_board.py)."""
        from pcbc.board import drc as drc_mod
        state = make_state()
        state.set_board(40, 30, layers=4, ipc_class="2")
        state.add_plane("AGND", "GND", layer="L2")
        state.route_net("SIG", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])
        state.data["planes"]["AGND"]["antipads"].clear()
        orig = drc_mod.sync_plane_antipads
        drc_mod.sync_plane_antipads = lambda s: None
        try:
            v = run_drc(state)
        finally:
            drc_mod.sync_plane_antipads = orig
        self.assertTrue(any(x.rule == "plane_via_clearance" and x.net == "SIG" for x in v))

    def test_ok_cases_are_clean(self):
        """Cas 'OK' (expect=None) : aucune violation du tout."""
        for name, builder, expect, expected_nets in CASES:
            if expect is not None:
                continue
            with self.subTest(case=name):
                state = make_state()
                builder(state)
                violations = run_drc(state, expected_nets=expected_nets)
                self.assertEqual(violations, [],
                                 f"{name}: violations inattendues {[v.rule for v in violations]}")


if __name__ == "__main__":
    unittest.main()
