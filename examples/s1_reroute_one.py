"""Exercice S1 différentiel : boucle sur chaque net routable — on supprime
SA route du routage S1 (humain) et on la refait avec l'A* DANS le contexte
S1 (tous les autres nets restent posés). Si l'A* échoue alors que S1 prouve
que le chemin existe, c'est un bug du routeur (pas de la stratégie).

Le state est checkpointe apres chaque net : on peut interrompre/reprendre.

Usage : PYTHONPATH=.. python s1_reroute_one.py [max_nets] [--from N]
"""

import json
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import hackrf_scenarios as hs
from pcbc.board.router import connect_net
from pcbc.board.router_rust import reset_rust_routed
from pcbc.board.drc import _pad_positions
from pcbc.core.schematic import NC

OUT = os.path.join(HERE, "out", "hackrf_s1_reroute")
os.makedirs(OUT, exist_ok=True)
STATE = os.path.join(OUT, "s1_reroute_state.json")
RESULTS = os.path.join(OUT, "s1_reroute_results.json")


def main():
    max_nets = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    start = 0
    if "--from" in sys.argv:
        start = int(sys.argv[sys.argv.index("--from") + 1])

    if os.path.exists(STATE) and os.path.exists(RESULTS):
        st_data = json.load(open(STATE, encoding="utf-8"))
        results = json.load(open(RESULTS, encoding="utf-8"))
        from pcbc.board.state import BoardState
        st = BoardState()
        st.data = st_data
    else:
        ng = hs.build_project(STATE)
        hs.place_kicad(ng)
        hs.import_kicad_routing(ng)
        st = ng.state
        hs.apply_reference_min_widths_from_state(st)
        st.data["rules"]["allow_plane_passage"] = True
        results = []

    plane_nets = {p["net"] for p in st.data.get("planes", {}).values()}
    pc = Counter(p.get("net")
                 for ref, e in st.data["placement"].items()
                 for p in _pad_positions(ref, e) if p.get("net"))
    routable = sorted(n for n in pc
                      if pc[n] >= 2 and n != NC and n not in plane_nets)
    todo = routable[start:]
    if max_nets:
        todo = todo[:max_nets]
    print(f"{len(todo)} nets à re-router un par un dans le contexte S1", flush=True)

    for i, net in enumerate(todo):
        old = st.data["routing"]["nets"].get(net) or {"segments": [], "vias": []}
        t0 = time.perf_counter()
        st.route_net(net, segments=[], vias=[])          # rip de la route S1
        reset_rust_routed(st)                          # grille ROUTED resend sans ce net
        ok = connect_net(st, net, grid_mm=0.1, time_budget_ms=30000, max_attempts=50)
        if not ok:
            # repli sur grille plus fine (marge de rastérisation plus faible)
            st.route_net(net, segments=[], vias=[])
            reset_rust_routed(st)
            ok = connect_net(st, net, grid_mm=0.05, time_budget_ms=30000, max_attempts=50)
        dt = time.perf_counter() - t0
        if not ok:
            # echec = bug routeur (S1 prouve le chemin) : on restaure la route S1
            st.route_net(net, segments=old.get("segments", []), vias=old.get("vias", []),
                         width_mm=old.get("width_mm"))
            reset_rust_routed(st)
        entry = st.data["routing"]["nets"].get(net, {})
        results.append({"net": net, "ok": bool(ok), "secs": round(dt, 1),
                        "segs": len(entry.get("segments", [])),
                        "vias": len(entry.get("vias", []))})
        json.dump(st.data, open(STATE, "w", encoding="utf-8"))
        json.dump(results, open(RESULTS, "w", encoding="utf-8"), indent=1)
        if (i + 1) % 10 == 0 or not ok:
            print(f"[{i+1}/{len(todo)}] {net[:44]:44s} {'OK' if ok else 'KO (bug?)'} "
                  f"({dt:.1f}s, {len(entry.get('segments', []))} segs)", flush=True)

    n_ok = sum(1 for r in results if r["ok"])
    print(f"FIN: {n_ok}/{len(results)} nets re-routés par l'A* dans le contexte S1, "
          f"{len(results)-n_ok} échecs (= bugs routeur)", flush=True)


if __name__ == "__main__":
    main()
