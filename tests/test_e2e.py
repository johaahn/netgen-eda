"""Tests e2e : passent UNIQUEMENT par les mêmes fonctions que les scénarios
complets (pcbc_rust.route_nets / remove_nets, Schematic.check, run_drc).
Aucun hack, aucun mock.

Usage : python3 tests/test_e2e.py   (depuis la racine du repo)
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import pcbc_rust
from pcbc.board.state import BoardState
from pcbc.board import run_drc
from pcbc.core.schematic import new_schematic, NC
from pcbc.core.io import IOType, IO
from pcbc.core.component import Component


def make_state(nets_pads, planes=None):
    """State synthétique : nets_pads = {net: [(ref, x, y, w, h, rot, pth)]}.
    Retourne un dict state complet (structure attendue par route_nets)."""
    placement = {}
    for ref, x, y, w, h, rot, pth, pads in nets_pads.get("_comps", []):
        placement[ref] = {
            "x": x, "y": y, "rot": rot, "layer": "top",
            "footprint": {"w_mm": w, "h_mm": h, "pads": [
                {"number": str(i + 1), "x": p[0], "y": p[1], "net": p[2],
                 "w_mm": p[3], "h_mm": p[4], **({"drill_mm": 0.3} if p[5] else {})}
                for i, p in enumerate(pads)
            ]},
        }
    state = {
        "board": {"width_mm": 30.0, "height_mm": 30.0, "layers": 2, "ipc_class": "2",
                  "grid_mm": 0.05, "design_rules": {"clearance_mm": 0.127, "trace_width_mm": 0.2,
                                                   "via_pad_mm": 0.6, "via_drill_mm": 0.3}},
        "placement": placement,
        "routing": {"nets": {}},
        "planes": planes or {},
        "constraints": {"keep_out": [], "routing_keep_out": []},
        "drc": {"waivers": []},
        "rules": {"allow_plane_passage": True, "net_classes": {}, "net_class_of": {},
          "custom_rules": [], "length_groups": [], "net_options": {}, "net_groups": []},
        "_board_uid": "test-board",
    }
    return state


def comp(ref, x, y, pads):
    """pads: [(lx, ly, net, w, h, pth)] en coordonnées locales."""
    return (ref, x, y, 2.0, 2.0, 0.0, False, pads)


def route(state, nets=None, **kw):
    arg = {"state": state, "nets": nets, "grid": 0.05, "time_budget_ms": 10000,
           "max_expansions": 5000000, "allow_plane_passage": True}
    arg.update(kw)
    return json.loads(pcbc_rust.route_nets(json.dumps(arg)))["results"]


def remove(state, nets):
    return json.loads(pcbc_rust.remove_nets(json.dumps({"state": state, "nets": nets})))


def apply_results(state, results):
    for net, r in results.items():
        e = state["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        e["segments"] = [{"from": s[0:2], "to": s[2:4], "layer": s[4], "width_mm": s[5]}
                         for s in r["segments"]]
        e["vias"] = [{"x": v[0], "y": v[1], "from_layer": v[2], "to_layer": v[3]} for v in r["vias"]]


def drc_errors(state):
    st = BoardState()
    st.data = state
    return [v for v in run_drc(st, expected_nets=None) if v.severity == "error"]


# ---------------------------------------------------------------- tests
def test_design_drc_unconnected_and_outputs():
    sch = new_schematic("t")
    a = Component(ios=[IO("o", IOType.OUTPUT, "1")], value="U"); a.designator = "U1"
    b = Component(ios=[IO("o", IOType.OUTPUT, "1")], value="U"); b.designator = "U2"
    c = Component(ios=[IO("x", IOType.PASSIVE, "1")], value="R"); c.designator = "R1"
    d = Component(ios=[IO("n", IOType.NC, "1")], value="J"); d.designator = "J1"
    sch.connect_pin_name(a.o, "BUS")
    sch.connect_pin_name(b.o, "BUS")   # 2 outputs sur un même net -> erreur
    # c.x non connecté et pas NC -> erreur ; d.n -> OK sur NC
    errs, _ = sch.check()
    assert any("no connected" in e for e in errs), errs
    assert any("conflit of outputs" in e for e in errs), errs
    nc = sch.net(NC)
    assert any(p.component is d for p in nc.pins)
    print("OK design DRC (pin orpheline + 2 outputs + NC)")


def test_route_single_net():
    st = make_state({"_comps": [
        comp("R1", 5, 5, [(-1, 0, "SIG", 0.5, 0.5, False), (1, 0, "SIG", 0.5, 0.5, False)]),
        comp("U1", 20, 20, [(-1, 0, "SIG", 0.5, 0.5, False), (1, 0, "GND", 0.5, 0.5, False)]),
    ]})
    res = route(st, nets=["SIG"])
    assert res["SIG"]["ok"], res
    apply_results(st, res)
    errs = [v for v in drc_errors(st) if v.rule == "net_clearance"]
    assert not errs, errs
    print("OK route 1 net (route_nets single) + DRC clean")


def test_route_many_nets_at_once():
    comps = []
    for i in range(6):
        comps.append(comp(f"R{i}", 4 + i * 4, 5, [
            (-0.8, 0, f"N{i}A", 0.4, 0.4, False), (0.8, 0, f"N{i}B", 0.4, 0.4, False)]))
        comps.append(comp(f"U{i}", 4 + i * 4, 20, [
            (-0.8, 0, f"N{i}A", 0.4, 0.4, False), (0.8, 0, f"N{i}B", 0.4, 0.4, False)]))
    st = make_state({"_comps": comps})
    nets = [f"N{i}A" for i in range(6)] + [f"N{i}B" for i in range(6)]
    res = route(st, nets=nets)
    assert all(r["ok"] for r in res.values()), res
    apply_results(st, res)
    errs = [v for v in drc_errors(st) if v.rule in ("net_clearance", "net_connectivity")]
    assert not errs, errs
    print("OK route 12 nets d'un coup (route_nets batch) + DRC clean")


def test_remove_and_reroute():
    st = make_state({"_comps": [
        comp("R1", 5, 5, [(-1, 0, "A", 0.5, 0.5, False), (1, 0, "A", 0.5, 0.5, False)]),
        comp("R2", 5, 15, [(-1, 0, "A", 0.5, 0.5, False), (1, 0, "B", 0.5, 0.5, False)]),
        comp("U1", 20, 10, [(-1, 0, "A", 0.5, 0.5, False), (1, 0, "B", 0.5, 0.5, False)]),
    ]})
    res = route(st, nets=["A", "B"])
    assert all(r["ok"] for r in res.values())
    apply_results(st, res)
    # rip-up de A puis re-route : remove_nets + route_nets
    st = remove(st, ["A"])
    assert st["routing"]["nets"]["A"]["segments"] == []
    res2 = route(st, nets=["A"])
    assert res2["A"]["ok"], res2
    apply_results(st, res2)
    errs = [v for v in drc_errors(st) if v.rule in ("net_clearance", "net_connectivity")]
    assert not errs, errs
    print("OK remove_nets (rip-up) + re-route + DRC clean")


def test_nc_and_monopad_not_routed():
    st = make_state({"_comps": [
        comp("R1", 5, 5, [(-1, 0, "SIG", 0.5, 0.5, False), (1, 0, "SIG", 0.5, 0.5, False)]),
        comp("J1", 20, 20, [(-1, 0, "NC", 0.5, 0.5, False), (1, 0, "NC", 0.5, 0.5, False)]),
        comp("TP1", 25, 25, [(0, 0, "NC", 0.8, 0.8, True)]),  # monopad
    ]})
    res = route(st, nets=None)  # tous les routables : NC/monopad exclus
    assert set(res.keys()) == {"SIG"}, res.keys()
    print("OK nets=null : NC et monopad exclus du routage")


def test_plane_passage_last_resort():
    # plan GND sur bottom entre deux pads top : sans passage, le net doit
    # passer par via quand même ; avec allow_plane_passage il peut creuser.
    plane = {"zone0": {"net": "GND", "layer": "bottom",
                       "polygon": [[0, 0], [30, 0], [30, 30], [0, 30]]}}
    st = make_state({"_comps": [
        comp("R1", 5, 15, [(-1, 0, "SIG", 0.5, 0.5, False), (1, 0, "SIG", 0.5, 0.5, False)]),
        comp("U1", 25, 15, [(-1, 0, "SIG", 0.5, 0.5, False), (1, 0, "GND", 0.5, 0.5, False)]),
    ]}, planes=plane)
    res = route(st, nets=["SIG"], allow_plane_passage=True, plane_mult=50.0)
    assert res["SIG"]["ok"], res
    apply_results(st, res)
    errs = [v for v in drc_errors(st) if v.rule == "net_clearance"]
    assert not errs, errs
    print("OK passage par plan (dernier recours) + DRC clean")


if __name__ == "__main__":
    test_design_drc_unconnected_and_outputs()
    test_route_single_net()
    test_route_many_nets_at_once()
    test_remove_and_reroute()
    test_nc_and_monopad_not_routed()
    test_plane_passage_last_resort()
    print("\nTOUS LES TESTS E2E PASSENT")
