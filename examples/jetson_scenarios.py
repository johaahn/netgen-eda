"""Jetson Nano baseboard — les 3 scénarios de test, MÊME méthodologie que
hackrf_scenarios.py (antmicro/jetson-nano-baseboard rev 1.6.3, Apache-2.0) :

  1. upstream_drc  : placement exact du .kicad_pcb amont (UPSTREAM_POS,
                     rotations en degrés conservées, empreintes réelles
                     UPSTREAM_FPS) -> DRC pcbc du placement. Garde-fou :
                     0 erreur de placement avant de lancer le routage.
                     (Pas de routage KiCad amont extrait dans ce dépôt pour
                     jetson — contrairement à hackrf_upstream_full.json — donc
                     le scénario 1 valide placement + plans, pas le routage.)
  2. pcbc_route    : placement amont exact + routage PCBC (A* Rust), plans
                     amont servis par cuivre non routés en traces.
  3. pcbc_full     : placement automatique PCBC (connecteurs de bord en
                     preplace_edge + auto_place) + routage PCBC.

Le schematic complet (122 nets, composants reels) vient du design Python
jetson_nano_baseboard.py importé en mode design-seul (JETSON_DESIGN_ONLY=1).

Run from examples/ :  PYTHONPATH=.. python jetson_scenarios.py [upstream_drc|pcbc_route|pcbc_full|all]
"""

import collections
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

from pcbc.board import run_drc
from pcbc.board.project import BoardProject
from pcbc.board.drc import _bbox

from jetson_upstream_layout import UPSTREAM_FPS, UPSTREAM_POS

BOARD_W, BOARD_H, BOARD_LAYERS = 100.226, 55.0, 8
# règles de design réelles du .kicad_pcb amont
DESIGN_RULES = {"clearance_mm": 0.125, "trace_width_mm": 0.125,
                "via_drill_mm": 0.15, "via_pad_mm": 0.5, "max_aspect_ratio": 11.0}
BOARD_GRID = 0.0001   # précision mm du fichier amont
ROUTE_GRID = 0.25     # grille de routage A*

# connecteurs de bord (preplace_edge) pour le scénario pcbc_full
EDGE = {"J15": (50, 6), "J1": (99, 45), "J2": (99, 30), "J3": (99, 18),
        "J6": (30, 2), "J7": (60, 2), "J8": (50, 52), "J5": (14, 54),
        "J9": (26, 54), "J11": (38, 54), "J13": (10, 30), "J14": (10, 20)}


def build_design():
    """Charge le design Python en mode design-seul et retourne le module
    (sch + composants + nets en globals)."""
    import importlib.util
    os.environ["JETSON_DESIGN_ONLY"] = "1"
    try:
        spec = importlib.util.spec_from_file_location(
            "jetson_nano_baseboard", os.path.join(HERE, "jetson_nano_baseboard.py"))
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except SystemExit:
            pass   # JETSON_DESIGN_ONLY : arrêt après le schematic, c'est voulu
    finally:
        os.environ.pop("JETSON_DESIGN_ONLY", None)
    return mod


def build_project(path):
    mod = build_design()
    ng = BoardProject(mod.sch, path, width_mm=BOARD_W, height_mm=BOARD_H,
                      layers=BOARD_LAYERS, ipc_class="2", grid_mm=BOARD_GRID,
                      design_rules=DESIGN_RULES, auto_planes_from_schematic=False)
    ng.plane_strategy("8L")
    ng.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
    ng.net_options(mod.gnd, plane="GND", layer="bottom")
    for x, y in ((4, 4), (96, 4), (4, 51), (96, 51)):
        ng.add_npth(x, y, diameter_mm=3.7)   # entretoises SP7
    return ng, mod


def declare_diff_pairs(ng, mod):
    """Paires différentielles haut débit (objets), routées en premier."""
    ng.diff_pair(mod.pcie_clk["P"], mod.pcie_clk["N"])
    for d in ("RX", "TX"):
        for i in range(4):
            ng.diff_pair(mod.pcie[f"{d}{i}_P"], mod.pcie[f"{d}{i}_N"])
    for i in range(4):
        ng.diff_pair(mod.ml[f"LANE{i}_P"], mod.ml[f"LANE{i}_N"])
    for i in range(3):
        ng.diff_pair(mod.tmds[f"D{i}_P"], mod.tmds[f"D{i}_N"])
    ng.diff_pair(mod.tmds_clk["P"], mod.tmds_clk["N"])
    for bus in ("a", "b"):
        csi = mod.csi_a if bus == "a" else mod.csi_b
        ng.diff_pair(csi["CLK_P"], csi["CLK_N"])
        for i in range(2):
            ng.diff_pair(csi[f"D{i}_P"], csi[f"D{i}_N"])
    for i in range(4):
        ng.diff_pair(mod.enet[f"TRD{i}_P"], mod.enet[f"TRD{i}_N"])


def place_upstream(ng, mod):
    """Placement EXACT du .kicad_pcb amont (positions/rotations en degrés,
    empreintes réelles UPSTREAM_FPS), comme LAYOUT=upstream du design.
    Les nets des pads amont sont résolus par numéro de pad -> IO du composant
    (les empreintes amont n'ont pas de net nommé)."""
    from pcbc import Component
    for ref, (x, y, rot, layer) in sorted(UPSTREAM_POS.items()):
        comp = getattr(mod, ref, None)
        if not isinstance(comp, Component):
            continue
        fp = {"w_mm": UPSTREAM_FPS[ref]["w_mm"], "h_mm": UPSTREAM_FPS[ref]["h_mm"],
              "pads": [dict(p) for p in UPSTREAM_FPS[ref]["pads"]]}
        by_number = {str(io.number): comp._pinrefs[io.name]
                     for io in comp._ios.values() if io.number is not None}
        for pad in fp["pads"]:
            pinref = by_number.get(str(pad.get("number")))
            pad["net"] = ng.resolve_net(pinref) if (pinref is not None and pinref.net is not None) else None
        ng.state.place(comp.designator, x, y, rot=rot, layer=layer, footprint=fp,
                       on_edge=(ref != "J8"))   # connecteurs de bord (sauf M.2 interne)


def _drc_summary(violations):
    c = collections.Counter((v.rule, v.severity) for v in violations)
    return [[rule, sev, n] for (rule, sev), n in c.most_common(15)]


def scenario_upstream_drc():
    """Scénario 1 (garde-fou) : placement amont exact -> DRC pcbc du placement.
    0 erreur attendue avant de lancer les scénarios de routage."""
    ng, mod = build_project(os.path.join(HERE, "out", "jetson_scenarios", "upstream_drc.json"))
    place_upstream(ng, mod)
    t0 = time.perf_counter()
    bad = ng.check_placement()
    dt = time.perf_counter() - t0
    return {
        "scenario": "upstream_drc",
        "components": len(ng.schematic.components), "nets": len(ng.expected_nets),
        "placement_errors": len(bad), "placement_violations": _drc_summary(bad),
        "seconds": round(dt, 2), "errors_detail": bad[:20],
    }


def scenario_pcbc_route():
    """Scénario 2 : placement amont exact + routage PCBC (A* Rust)."""
    ng, mod = build_project(os.path.join(HERE, "out", "jetson_scenarios", "pcbc_route.json"))
    place_upstream(ng, mod)
    declare_diff_pairs(ng, mod)
    t0 = time.perf_counter()
    res = ng.route_all(grid_mm=ROUTE_GRID, skip_plane_nets=True, strict=False,
                       total_budget_ms=240_000, retry_max_total_ms=90_000,
                       rescue_max_total_ms=90_000, time_budget_ms=3000)
    dt = time.perf_counter() - t0
    from pcbc.board.router import ROUTE_STATS
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    return {
        "scenario": "pcbc_route",
        "components": len(ng.schematic.components), "nets": len(ng.expected_nets),
        "nets_routed": sum(1 for n in ng.expected_nets
                           if ng.state.data["routing"]["nets"].get(n, {}).get("segments")),
        "failed_nets": len(res.get("_failed_nets", [])),
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "route_seconds": round(dt, 1),
        "route_stats": {"calls": ROUTE_STATS["calls"], "timeouts": ROUTE_STATS["timeouts"],
                        "ms_total": round(ROUTE_STATS["ms_total"], 1),
                        "expansions": ROUTE_STATS["expansions"]},
    }


def scenario_pcbc_full():
    """Scénario 3 : placement automatique PCBC (connecteurs de bord en
    preplace_edge + auto_place) + routage PCBC."""
    ng, mod = build_project(os.path.join(HERE, "out", "jetson_scenarios", "pcbc_full.json"))
    for ref, near in EDGE.items():
        comp = getattr(mod, ref, None)
        if comp is None:
            continue
        # empreinte amont réelle, nets des pads résolus par numéro -> IO
        fp = {"w_mm": UPSTREAM_FPS[ref]["w_mm"], "h_mm": UPSTREAM_FPS[ref]["h_mm"],
              "pads": [dict(p) for p in UPSTREAM_FPS[ref]["pads"]]}
        by_number = {str(io.number): comp._pinrefs[io.name]
                     for io in comp._ios.values() if io.number is not None}
        for pad in fp["pads"]:
            pinref = by_number.get(str(pad.get("number")))
            pad["net"] = ng.resolve_net(pinref) if (pinref is not None and pinref.net is not None) else None
        ng.state.preplace_edge(comp.designator, near=near, footprint=fp)
    declare_diff_pairs(ng, mod)
    t0 = time.perf_counter()
    place_error = None
    try:
        ng.auto_place(footprints=UPSTREAM_FPS)
    except ValueError as e:
        place_error = str(e)[:200]
    dt_place = time.perf_counter() - t0
    if place_error:
        return {"scenario": "pcbc_full", "components": len(ng.schematic.components),
                "nets": len(ng.expected_nets), "place_seconds": round(dt_place, 1),
                "placement_ok": False, "place_error": place_error}
    t0 = time.perf_counter()
    res = ng.route_all(grid_mm=ROUTE_GRID, skip_plane_nets=True, strict=False,
                       total_budget_ms=240_000, retry_max_total_ms=90_000,
                       rescue_max_total_ms=90_000, time_budget_ms=3000)
    dt = time.perf_counter() - t0
    from pcbc.board.router import ROUTE_STATS
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    return {
        "scenario": "pcbc_full",
        "components": len(ng.schematic.components), "nets": len(ng.expected_nets),
        "placement_ok": True,
        "nets_routed": sum(1 for n in ng.expected_nets
                           if ng.state.data["routing"]["nets"].get(n, {}).get("segments")),
        "failed_nets": len(res.get("_failed_nets", [])),
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "place_seconds": round(dt_place, 1), "route_seconds": round(dt, 1),
        "route_stats": {"calls": ROUTE_STATS["calls"], "timeouts": ROUTE_STATS["timeouts"],
                        "ms_total": round(ROUTE_STATS["ms_total"], 1),
                        "expansions": ROUTE_STATS["expansions"]},
    }


SCENARIOS = {"upstream_drc": scenario_upstream_drc,
             "pcbc_route": scenario_pcbc_route,
             "pcbc_full": scenario_pcbc_full}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = list(SCENARIOS) if which == "all" else [which]
    os.makedirs(os.path.join(HERE, "out", "jetson_scenarios"), exist_ok=True)
    for name in names:
        print(f"=== scénario {name} ===", flush=True)
        r = SCENARIOS[name]()
        errors_detail = r.pop("errors_detail", None)
        print(json.dumps(r, default=str, indent=1), flush=True)
        # GARDE-FOU : le scénario 1 (placement amont -> DRC pcbc) doit être à
        # ZÉRO erreur de placement, sinon on ne continue pas sur le routage.
        if name == "upstream_drc" and r["placement_errors"] > 0:
            print(f"upstream_drc: {r['placement_errors']} erreur(s) — arrêt, on ne lance pas "
                  f"les scénarios de routage PCBC.", flush=True)
            if errors_detail:
                for e in errors_detail:
                    print("  ", e.rule, "|", e.message[:120], flush=True)
            sys.exit(1)


if __name__ == "__main__":
    main()
