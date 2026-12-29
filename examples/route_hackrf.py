"""Route le HackRF One COMPLET avec une aide de routage MINIMALISTE :

- placement = layout exact du .kicad_pcb amont (seule "aide" : on ne
  re-place pas) ;
- plans cuivre amont importés (GND/VCC/VAA/USB_SHIELD servis par les plans,
  ces nets ne sont PAS routés en traces) ;
- AUCUN segment/via amont importé : tout le routage est fait par pcbc
  (A* Rust, route_all) ;
- sorties : state JSON, Gerbers, .kicad_pcb, log DRC, PNG (vue fusionnee,
  par couche, ratsnest, violations DRC).

Run from examples/ :  PYTHONPATH=.. python route_hackrf.py
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import hackrf_scenarios as hs
from pcbc.board import run_drc, write_gerber, write_kicad_pcb
from pcbc.board.render import render_png
from pcbc.board.router import ROUTE_STATS

OUT = os.path.join(HERE, "out", "hackrf_route")
os.makedirs(OUT, exist_ok=True)


def drc_log_lines(violations):
    lines = [f"DRC pcbc — {len(violations)} violation(s)"]
    for v in sorted(violations, key=lambda v: (v.severity != "error", v.rule)):
        loc = ""
        if getattr(v, "x", None) is not None and getattr(v, "y", None) is not None:
            loc = f" @ ({v.x:.3f}, {v.y:.3f})"
        net = f" net={v.net}" if getattr(v, "net", None) else ""
        lines.append(f"[{v.severity}] {v.rule}{net}{loc}: {v.message}")
    return lines


def main():
    t0 = time.perf_counter()
    ng = hs.build_project(os.path.join(OUT, "hackrf_routed.json"))
    hs.place_kicad(ng)
    n_comp = len(ng.state.data["placement"])
    n_nets = len(ng.expected_nets)
    n_planes = len(ng.state.data.get("planes", {}))
    print(f"placement amont: {n_comp} composants, {n_nets} nets, {n_planes} plans", flush=True)

    # méthodologie : largeur min par groupe (depuis S1), nets fine-pitch
    # d'abord, passage sur plans si blocage (plans remplis à la fin,
    # antipads auto au export gerber)
    wg = hs.apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    lg = hs.detect_and_apply_length_groups(ng)
    fine_nets = hs.apply_routing_methodology(ng)
    print(f"groupes length-matching: {[g['name'] for g in lg]}", flush=True)

    # stratégie S1 appliquée : via d'échappement sur CHAQUE pad fine-pitch
    # AVANT le batch (le couloir entre pads est négatif, la piste droite est
    # impossible) ; via_in_pad pour les PTH. Best-effort (non bloquant).
    try:
        made = ng.escape_fanout(grid_mm=0.05, fine_pitch_mm=0.65, max_dist_mm=4.0,
                                via_in_pad=True, nets=fine_nets)
        print(f"escape fanout: {made} pads équipés d'un via d'échappement", flush=True)
    except RuntimeError as e:
        print(f"escape fanout partiel: {str(e)[:120]}", flush=True)
    print(f"fine-pitch nets en priorité: {len(fine_nets)}, groupes de largeur: {wg}", flush=True)

    # --- routage 100% pcbc (aucune piste amont) ---
    t1 = time.perf_counter()
    res = ng.route_all(grid_mm=0.05, skip_plane_nets=True, strict=False,
                       total_budget_ms=900_000, retry_max_total_ms=300_000,
                       rescue_max_total_ms=300_000, time_budget_ms=15000)
    dt_route = time.perf_counter() - t1
    state = ng.state
    nets = state.data["routing"]["nets"]
    routed = [n for n in ng.expected_nets if nets.get(n, {}).get("segments")]
    failed = res.get("_failed_nets", [])
    n_seg = sum(len(e.get("segments", [])) for e in nets.values())
    n_via = sum(len(e.get("vias", [])) for e in nets.values())
    print(f"route_all: {dt_route:.1f}s — {len(routed)}/{n_nets} nets routés, "
          f"{n_seg} segments, {n_via} vias, {len(failed)} échecs", flush=True)
    print(f"ROUTE_STATS: {ROUTE_STATS}", flush=True)

    # --- DRC + log ---
    t2 = time.perf_counter()
    violations = run_drc(state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    log = drc_log_lines(violations)
    with open(os.path.join(OUT, "drc.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(log) + "\n")
    print(f"DRC: {dt_route and ''}{len(errors)} erreurs / {len(violations)} violations "
          f"({time.perf_counter() - t2:.1f}s) -> drc.log", flush=True)

    # --- exports ---
    state_path = os.path.join(OUT, "hackrf_routed.json")
    ng.save(state_path)
    gerber_dir = os.path.join(OUT, "gerber")
    write_gerber(state, gerber_dir, check=False)
    pcb_path = os.path.join(OUT, "hackrf_routed.kicad_pcb")
    write_kicad_pcb(state, pcb_path)

    # --- PNG ---
    render_png(state, os.path.join(OUT, "hackrf_all_layers.png"), scale=8.0)
    render_png(state, os.path.join(OUT, "hackrf_top.png"), scale=8.0, layers=["top"])
    render_png(state, os.path.join(OUT, "hackrf_bottom.png"), scale=8.0, layers=["bottom"])
    render_png(state, os.path.join(OUT, "hackrf_inner.png"), scale=8.0, layers=["L2", "L3"])
    render_png(state, os.path.join(OUT, "hackrf_ratsnest.png"), scale=8.0, ratsnest=True)
    render_png(state, os.path.join(OUT, "hackrf_drc.png"), scale=8.0, show_violations=True,
               highlight_nets=failed)

    # --- profiling des nets non routés : pourquoi ils sont bloqués ---
    from pcbc.board.router import profile_failed_nets
    prof = profile_failed_nets(state, nets=[n for n in ng.expected_nets
                                            if not nets.get(n, {}).get("segments")])
    with open(os.path.join(OUT, "failed_nets_profile.json"), "w", encoding="utf-8") as f:
        json.dump(prof, f, indent=1, ensure_ascii=False, default=str)
    from collections import Counter
    print("causes dominantes:", Counter(r["cause_dominante"] for r in prof).most_common(5),
          flush=True)

    summary = {
        "components": n_comp, "nets": n_nets, "planes": n_planes,
        "nets_routed": len(routed), "failed_nets": failed,
        "segments": n_seg, "vias": n_via,
        "drc_errors": len(errors), "drc_violations": len(violations),
        "route_seconds": round(dt_route, 1),
        "route_stats": {"calls": ROUTE_STATS["calls"], "timeouts": ROUTE_STATS["timeouts"],
                        "ms_total": round(ROUTE_STATS["ms_total"], 1),
                        "expansions": ROUTE_STATS["expansions"]},
        "total_seconds": round(time.perf_counter() - t0, 1),
        "outputs": sorted(os.listdir(OUT)),
    }
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k != "outputs"}, indent=2), flush=True)


if __name__ == "__main__":
    main()
