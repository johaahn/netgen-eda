"""Compare pns vs kicad sur UN net en individuel depuis S1.

Usage : PYTHONPATH=..:. python3 compare_net.py <net> [grid_mm]
  - construit S1 (placement + routage amont), unroute le net,
  - route avec engine=pns, sauvegarde les segments (nm entiers)
  - restaure S1, unroute, route avec engine=kicad, compare EXACTEMENT.
Affiche la première divergence.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import hackrf_scenarios as hs
from tests._rust_api import route as rust_route, unroute as rust_unroute

ROUTE_GRID = 0.1


def build_s1():
    ng = hs.build_project(os.path.join(HERE, "out", "hackrf_scenarios", "compare_net_s1.json"))
    hs.place_kicad(ng)
    hs.import_kicad_routing(ng)
    hs.apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    hs.detect_and_apply_length_groups(ng)
    hs.apply_routing_methodology(ng)
    return ng


def canon_net(state, net):
    e = state["routing"]["nets"].get(net, {})
    segs = sorted((round(s["from"][0] * 1e6), round(s["from"][1] * 1e6),
                   round(s["to"][0] * 1e6), round(s["to"][1] * 1e6), s["layer"])
                  for s in e.get("segments", []))
    vias = sorted((round(v["x"] * 1e6), round(v["y"] * 1e6), v.get("layer", 0))
                  for v in e.get("vias", []))
    return segs, vias


def route_one(ng, orig_routing, net, engine, grid):
    ng.state.data["routing"] = copy.deepcopy(orig_routing)
    rust_unroute(ng.state.data, [net])
    r = rust_route(ng.state.data, [net], grid_mm=grid, engine=engine)
    segs, vias = canon_net(ng.state.data, net)
    return r.get(net, {}), segs, vias


def main():
    net = sys.argv[1]
    grid = float(sys.argv[2]) if len(sys.argv) > 2 else ROUTE_GRID
    ng = build_s1()
    plane_nets = {p["net"] for p in ng.state.data["planes"].values()}
    assert net not in plane_nets, "net servi par un plan"
    orig = copy.deepcopy(ng.state.data["routing"])
    rp, sp, vp = route_one(ng, orig, net, "pns", grid)
    rk, sk, vk = route_one(ng, orig, net, "kicad", grid)
    print(f"net={net} grid={grid}")
    print(f"pns   : ok={rp.get('ok')} segs={len(sp)} vias={len(vp)}")
    print(f"kicad : ok={rk.get('ok')} segs={len(sk)} vias={len(vk)}")
    if sp == sk and vp == vk:
        print("BIT-EXACT OK")
        return
    print("--- DIFF ---")
    for i, (a, b) in enumerate(zip(sp, sk)):
        if a != b:
            print(f"premier écart seg #{i}: pns={a} kicad={b}")
            break
    else:
        print(f"longueurs différentes: pns={len(sp)} kicad={len(sk)}")
    print("pns   segs:", json.dumps(sp))
    print("kicad segs:", json.dumps(sk))
    print("pns   vias:", json.dumps(vp))
    print("kicad vias:", json.dumps(vk))


if __name__ == "__main__":
    main()
