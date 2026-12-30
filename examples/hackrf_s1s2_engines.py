"""HackRF S1/S2 avec les moteurs pns et kicad (bit-exact).

S1 = kicad_drc : placement + routage amont KiCad -> DRC pcbc (indépendant du moteur).
S2 = pcbc_route : placement amont + routage par l'API unique (tests/_rust_api.route)
   avec engine="pns" puis engine="kicad", nets non-plan routés individuellement,
   puis DRC + comparaison bit-exact des segments (entiers nm).

Run from examples/ :  PYTHONPATH=..:. python hackrf_s1s2_engines.py [s1|s2|s2ripup|all]
  s2      = routage depuis état vierge
  s2ripup = boucle par net depuis S1 : unroute(net) puis route(net)
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from hackrf_scenarios import (
    DATA, ROUTE_GRID, build_project, place_kicad, import_kicad_routing,
    apply_reference_min_widths, detect_and_apply_length_groups,
    apply_routing_methodology, scenario_kicad_drc, _drc_summary,
)
from pcbc.board.drc import run_drc
from tests._rust_api import route as rust_route, unroute as rust_unroute


def _plane_nets(ng):
    return {p["net"] for p in ng.state.data["planes"].values()}


def scenario_s2_engine(engine):
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", f"pcbc_route_{engine}.json"))
    place_kicad(ng)
    apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    detect_and_apply_length_groups(ng)
    apply_routing_methodology(ng)
    plane_nets = _plane_nets(ng)
    nets = [n for n in ng.expected_nets if n not in plane_nets]
    t0 = time.perf_counter()
    results = rust_route(ng.state.data, nets, grid_mm=ROUTE_GRID, engine=engine)
    dt = time.perf_counter() - t0
    routed = [n for n, r in results.items() if r.get("ok")]
    failed = [n for n, r in results.items() if not r.get("ok")]
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    _STATES[engine] = _canon(ng.state)
    return {
        "scenario": f"pcbc_route[{engine}]",
        "nets": len(nets), "nets_routed": len(routed), "failed_nets": len(failed),
        "failed": failed[:20],
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "route_seconds": round(dt, 1),
        "segments": sum(len(ng.state.data["routing"]["nets"].get(n, {}).get("segments", [])) for n in routed),
    }


def scenario_s2_ripup_engine(engine):
    """S2 variante rip-up : part de S1 (routage amont), unroute chaque net
    un par un, puis reroute un par un avec le moteur demandé."""
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", f"s1_ripup_{engine}.json"))
    place_kicad(ng)
    import_kicad_routing(ng)
    apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    detect_and_apply_length_groups(ng)
    apply_routing_methodology(ng)
    plane_nets = _plane_nets(ng)
    nets = [n for n in ng.expected_nets if n not in plane_nets]
    # boucle par net : unroute(net) puis route(net)
    t0 = time.perf_counter()
    routed, failed, left = 0, [], 0
    for n in nets:
        rust_unroute(ng.state.data, [n])
        left += len(ng.state.data["routing"]["nets"].get(n, {}).get("segments", []))
        r = rust_route(ng.state.data, [n], grid_mm=ROUTE_GRID, engine=engine)
        if r.get(n, {}).get("ok"):
            routed += 1
        else:
            failed.append(n)
    dt = time.perf_counter() - t0
    _STATES[engine] = _canon(ng.state)
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    return {
        "scenario": f"s2_ripup[{engine}]",
        "nets": len(nets), "segments_restants_par_net_apres_unroute": left,
        "nets_routed": routed, "failed_nets": len(failed), "failed": failed[:20],
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "route_seconds": round(dt, 1),
        "segments": sum(len(ng.state.data["routing"]["nets"].get(n, {}).get("segments", [])) for n in nets),
    }


def _canon(state):
    out = {}
    for net, e in state.data["routing"]["nets"].items():
        segs = sorted(
            (round(s["from"][0] * 1e6), round(s["from"][1] * 1e6),
             round(s["to"][0] * 1e6), round(s["to"][1] * 1e6), s["layer"])
            for s in e.get("segments", []))
        if segs:
            out[net] = segs
    return out


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else "all"
    report = {}
    if only in ("all", "s1"):
        t0 = time.perf_counter()
        s1 = scenario_kicad_drc()
        s1["wall_seconds"] = round(time.perf_counter() - t0, 1)
        report["S1_kicad_drc"] = s1
    if only in ("all", "s2", "s2ripup"):
        s2 = {}
        states = {}
        fn = scenario_s2_ripup_engine if only == "s2ripup" else scenario_s2_engine
        for engine in ("pns", "kicad"):
            r = fn(engine)
            s2[engine] = r
            states[engine] = _STATES[engine]
        if "pns" in states and "kicad" in states:
            cp, ck = states["pns"], states["kicad"]
            common = set(cp) & set(ck)
            diff = [n for n in common if cp[n] != ck[n]]
            s2["bitexact"] = {
                "nets_pns": len(cp), "nets_kicad": len(ck),
                "nets_communs": len(common), "nets_identiques": len(common) - len(diff),
                "nets_differents": diff[:20],
                "bit_exact": len(diff) == 0,
            }
        report["S2_pcbc_route_engines"] = s2
    print(json.dumps(report, indent=2, default=str))


_STATES = {}


if __name__ == "__main__":
    main()
