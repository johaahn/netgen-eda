"""HackRF S1/S2 avec les moteurs pns et kicad (bit-exact).

S1 = kicad_drc : placement + routage amont KiCad -> DRC pcbc (indépendant du moteur).
S2 = pcbc_route : placement amont + routage par l'API unique (tests/_rust_api.route)
   avec engine="pns" puis engine="kicad", nets non-plan routés individuellement,
   puis DRC + comparaison bit-exact des segments (entiers nm).

Run from examples/ :  PYTHONPATH=..:. python hackrf_s1s2_engines.py [s1|s2|s2ripup|all]
  s2      = routage depuis état vierge
  s2ripup = boucle par net depuis S1 : unroute(net) puis route(net)
  s2indiv = par net depuis S1 : unroute -> route(engine) -> DRC -> restaure origine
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


def scenario_s2_indiv(engine, per_net_timeout_s=2.0):
    """S2 individuel : depuis S1, pour chaque net : unroute -> route(engine,
    timeout 2s) -> DRC -> restaure le routage d'origine. Vérifie que l'engine
    route chaque net individuellement contre le board amont intact."""
    import copy, signal
    class NetTimeout(Exception):
        pass
    def _handler(signum, frame):
        raise NetTimeout()
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", f"s1_indiv_{engine}.json"))
    place_kicad(ng)
    import_kicad_routing(ng)
    apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    detect_and_apply_length_groups(ng)
    apply_routing_methodology(ng)
    plane_nets = _plane_nets(ng)
    nets = [n for n in ng.expected_nets if n not in plane_nets]
    orig_routing = copy.deepcopy(ng.state.data["routing"])
    t0 = time.perf_counter()
    routed, failed, timeouts, drc_bad = 0, [], [], []
    per_net = {}
    signal.signal(signal.SIGALRM, _handler)
    for n in nets:
        ng.state.data["routing"] = copy.deepcopy(orig_routing)
        rust_unroute(ng.state.data, [n])
        left = len(ng.state.data["routing"]["nets"].get(n, {}).get("segments", []))
        signal.alarm(int(per_net_timeout_s))
        tnet = time.perf_counter()
        try:
            r = rust_route(ng.state.data, [n], grid_mm=ROUTE_GRID, engine=engine)
            ok = bool(r.get(n, {}).get("ok"))
            to = False
        except NetTimeout:
            ok = False
            to = True
            # restaure proprement le net d'origine après timeout
            ng.state.data["routing"] = copy.deepcopy(orig_routing)
        finally:
            signal.alarm(0)
        dt_net = time.perf_counter() - tnet
        segs = len(ng.state.data["routing"]["nets"].get(n, {}).get("segments", []))
        if ok:
            routed += 1
        elif to:
            timeouts.append(n)
        else:
            failed.append(n)
        violations = run_drc(ng.state, expected_nets=ng.expected_nets)
        nerr = sum(1 for v in violations if v.severity == "error" and getattr(v, "net", None) == n)
        if nerr:
            drc_bad.append((n, nerr))
        per_net[n] = {"ok": ok, "timeout": to, "unroute_left": left,
                      "segments": segs, "drc_err_net": nerr, "ms": round(dt_net * 1000, 1)}
    dt = time.perf_counter() - t0
    ng.state.data["routing"] = copy.deepcopy(orig_routing)
    _STATES[engine] = _canon(ng.state)
    out_dir = os.path.join(HERE, "out", "hackrf_scenarios")
    os.makedirs(out_dir, exist_ok=True)
    problem = {
        "engine": engine, "nets_total": len(nets), "routed": routed,
        "failed": failed, "timeouts_2s": timeouts,
        "drc_err_nets": drc_bad, "per_net": per_net,
    }
    with open(os.path.join(out_dir, f"nets_problematiques_{engine}.json"), "w") as f:
        json.dump(problem, f, indent=2)
    return {
        "scenario": f"s2_indiv[{engine}]",
        "nets": len(nets), "nets_routed": routed, "failed_nets": len(failed),
        "timeouts_2s": len(timeouts),
        "taux_routage": round(routed / len(nets), 4) if nets else 0,
        "failed": failed[:30], "timeouts": timeouts[:30],
        "nets_avec_drc_err": len(drc_bad), "drc_bad": drc_bad[:30],
        "liste_nets_problematiques": os.path.join("out", "hackrf_scenarios", f"nets_problematiques_{engine}.json"),
        "seconds": round(dt, 1),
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
    if only in ("all", "s2", "s2ripup", "s2indiv"):
        s2 = {}
        states = {}
        fn = {"s2ripup": scenario_s2_ripup_engine, "s2indiv": scenario_s2_indiv}.get(only, scenario_s2_engine)
        for engine in ("pns", "kicad"):
            r = fn(engine)
            s2[engine] = r
            states[engine] = _STATES[engine]
        if only in ("s2", "s2ripup") and "pns" in states and "kicad" in states:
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
