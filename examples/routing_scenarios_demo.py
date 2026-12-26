"""Validation e2e des scénarios de routage, exécutable par l'utilisateur :
labyrinthe, croix 3x3, croisement de nets, rip-up, keep-out isolé, détour, S 4L.
Lancer depuis examples/ :  PYTHONPATH=.. python routing_scenarios_demo.py
Chaque scénario affiche OK/KO + DRC ; le script échoue si un scénario échoue.
"""
import math
from netgen_eda.board import BoardState, run_drc, connect_net
from netgen_eda.board.drc import _pad_positions, net_length_mm


def make_state(w, h, layers=2):
    st = BoardState()
    st.set_board(w, h, layers=layers, ipc_class="2")
    return st


def two_pads(w=40, h=20, layers=2):
    st = make_state(w, h, layers)
    fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
        {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
    st.place("R1", 5, h / 2, footprint=fp)
    st.place("R2", w - 5, h / 2, footprint=fp)
    return st


def clean(state, expect_errors=False):
    errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
    if expect_errors:
        return errs
    assert not errs, [str(v) for v in errs]
    return errs


def scenario(name, fn):
    try:
        fn()
        print("OK   %s" % name)
    except AssertionError as e:
        print("KO   %s : %s" % (name, str(e)[:200]))
        raise


def s_direct():
    st = two_pads()
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)

def s_perpendicular():
    st = two_pads()
    st.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 12], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)

def s_layer_jump():
    st = two_pads(layers=4)
    st.route_net("BLK", segments=[{"from": [20, 0], "to": [20, 20], "layer": "L1", "width_mm": 0.2},
                                   {"from": [20, 0], "to": [20, 20], "layer": "L4", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    vias = st.data["routing"]["nets"]["SIG"].get("vias", [])
    assert vias, "aucun via posé"
    clean(st)

def s_maze():
    st = two_pads(60, 30)
    segs = []
    for x in (15, 30, 45):
        for (y0, y1) in ((0, 14), (16, 30)):
            segs.append({"from": [x, y0], "to": [x, y1], "layer": "top", "width_mm": 0.2})
    st.route_net("BLK", segments=segs)
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)

def s_cross():
    st = make_state(40, 20)
    fp1 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "A", "x": -1, "y": 0, "size_mm": 1.0},
                                          {"number": "2", "net": "A", "x": 1, "y": 0, "size_mm": 1.0}]}
    fp2 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "B", "x": 0, "y": -1, "size_mm": 1.0},
                                          {"number": "2", "net": "B", "x": 0, "y": 1, "size_mm": 1.0}]}
    st.place("R1", 5, 10, footprint=fp1)
    st.place("R2", 35, 10, footprint=fp1)
    st.place("R3", 20, 4, footprint=fp2)
    st.place("R4", 20, 16, footprint=fp2)
    assert connect_net(st, "A", grid_mm=0.5)
    assert connect_net(st, "B", grid_mm=0.5)
    errs = [v for v in run_drc(st) if v.severity == "error"]
    assert not errs, [str(v) for v in errs]

def s_ripup():
    st = two_pads()
    assert connect_net(st, "SIG", grid_mm=0.5)
    st.data["routing"]["nets"]["SIG"] = {"segments": [], "vias": []}
    st.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 18], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)

def s_keepout_isolated():
    from netgen_eda.board.router import ROUTE_STATS
    st = two_pads()
    st.data["constraints"]["keep_out"].append({"x0": 33, "y0": 8, "x1": 37, "y1": 12})
    ROUTE_STATS["failed_nets"] = []
    assert not connect_net(st, "SIG", grid_mm=0.5, max_attempts=3)
    assert any(n == "SIG" for n, _ in ROUTE_STATS["failed_nets"])

def s_detour():
    st = two_pads(60, 30)
    st.route_net("BLK", segments=[{"from": [10, 0], "to": [10, 20], "layer": "top", "width_mm": 0.2},
                                   {"from": [50, 10], "to": [50, 30], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    pads = [p for ref, e in st.data["placement"].items() for p in _pad_positions(ref, e) if p["net"] == "SIG"]
    straight = math.hypot(pads[0]["x"] - pads[1]["x"], pads[0]["y"] - pads[1]["y"])
    assert net_length_mm(st, "SIG") >= straight - 1e-6

def s_s_board():
    st = make_state(40, 22, layers=4)
    st.set_outline([[2, 2], [38, 2], [38, 20], [2, 20], [2, 14], [28, 14], [28, 8], [2, 8]])
    fp = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                                         {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
    st.place("R1", 6, 5, footprint=fp)
    st.place("R2", 34, 17, footprint=fp)
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)


for name, fn in [("lien direct", s_direct),
                 ("net perpendiculaire entre", s_perpendicular),
                 ("saut de couche 4L", s_layer_jump),
                 ("labyrinthe", s_maze),
                 ("croisement de nets", s_cross),
                 ("rip-up puis re-route", s_ripup),
                 ("pad isolé en keep-out (échec propre)", s_keepout_isolated),
                 ("détour vs ligne droite", s_detour),
                 ("PCB en S 4L", s_s_board)]:
    scenario(name, fn)
print("OK: tous les scénarios e2e passent")
