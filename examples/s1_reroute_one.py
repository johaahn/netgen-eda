"""Exercice S1 différentiel, orchestration fine :
pour chaque net routable, on l'enlève du routage S1 (remove_nets, Rust)
puis on le re-route avec route_nets (Rust) DANS le contexte S1.
Tout échec = bug routeur (S1 prouve que le chemin existe).

Le Python ne fait QUE : charger/sauver le state, appeler le Rust, recopier
les segments résultats dans le state. Aucune logique de routage ici.

Checkpoint après chaque net. --only-ko : ne retente que les échecs.

Usage : PYTHONPATH=.. python s1_reroute_one.py [--only-ko]
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import pcbc_rust  # le seul routeur

OUT = os.path.join(HERE, "out", "hackrf_s1_reroute")
os.makedirs(OUT, exist_ok=True)
STATE = os.path.join(OUT, "s1_reroute_state.json")
RESULTS = os.path.join(OUT, "s1_reroute_results.json")

import hackrf_scenarios as hs
from pcbc.board.state import BoardState

DATA = json.load(open(os.path.join(HERE, "hackrf_upstream_full.json"), encoding="utf-8"))

GRID = 0.05


def main():
    only_ko = "--only-ko" in sys.argv
    if os.path.exists(STATE) and os.path.exists(RESULTS):
        st_data = json.load(open(STATE, encoding="utf-8"))
        results = json.load(open(RESULTS, encoding="utf-8"))
    else:
        ng = hs.build_project(STATE)
        hs.place_kicad(ng)
        hs.import_kicad_routing(ng)
        st = ng.state
        hs.apply_reference_min_widths_from_state(st)
        st.data["rules"]["allow_plane_passage"] = True
        st_data = st.data
        results = []

    from pcbc.board.drc import _pad_positions
    from pcbc.core.schematic import NC
    from collections import Counter
    plane_nets = {p["net"] for p in st_data.get("planes", {}).values()}
    pc = Counter(p.get("net")
                 for ref, e in st_data["placement"].items()
                 for p in _pad_positions(ref, e) if p.get("net"))
    routable = sorted(n for n in pc
                      if pc[n] >= 2 and n != NC and n not in plane_nets)
    if only_ko and results:
        done_ok = {r["net"] for r in results if r["ok"]}
        todo = [n for n in routable if n not in done_ok]
        results = [r for r in results if not r["ok"]]
    else:
        todo = routable
    print(f"{len(todo)} nets à re-router un par un (route_nets, grille {GRID})", flush=True)

    for i, net in enumerate(todo):
        t0 = time.perf_counter()
        # 1) rip du net (Rust)  2) re-route (Rust)  3) recopie dans le state (Python)
        st_data = json.loads(pcbc_rust.remove_nets(json.dumps({"state": st_data, "nets": [net]})))
        out = json.loads(pcbc_rust.route_nets(json.dumps({
            "state": st_data, "nets": [net], "grid": GRID,
            "time_budget_ms": 20000, "max_expansions": 20000000,
            "allow_plane_passage": True, "plane_mult": 50.0,
        })))
        r = out["results"][net]
        ok = bool(r["ok"])
        entry = st_data["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        if ok:
            entry["segments"] = [{"from": s[0:2], "to": s[2:4], "layer": s[4], "width_mm": s[5]}
                                 for s in r["segments"]]
            entry["vias"] = [{"x": v[0], "y": v[1], "from_layer": v[2], "to_layer": v[3]}
                             for v in r["vias"]]
        else:
            # échec : on restaure la route S1 de référence pour ce net
            s1 = DATA["routes"].get(net, {})
            entry["segments"] = [{"from": sg["from"], "to": sg["to"], "layer": sg["layer"],
                                 "width_mm": sg.get("width_mm", 0.2032)}
                                for sg in s1.get("segments", [])]
            entry["vias"] = [{"x": v["x"], "y": v["y"], "from_layer": v.get("from_layer", "L1"),
                              "to_layer": v.get("to_layer", "L4"), "pad_mm": v.get("pad_mm", 0.6)}
                             for v in s1.get("vias", [])]
        dt = time.perf_counter() - t0
        results.append({"net": net, "ok": ok, "secs": round(dt, 2),
                        "segs": len(entry.get("segments", [])),
                        "vias": len(entry.get("vias", []))})
        json.dump(st_data, open(STATE, "w", encoding="utf-8"))
        json.dump(results, open(RESULTS, "w", encoding="utf-8"), indent=1)
        if (i + 1) % 10 == 0 or not ok:
            print(f"[{i+1}/{len(todo)}] {net[:44]:44s} {'OK' if ok else 'KO'} "
                  f"({dt:.1f}s, {len(entry.get('segments', []))} segs)", flush=True)

    n_ok = sum(1 for r in results if r["ok"])
    print(f"FIN: {n_ok}/{len(results)} nets re-routés par le routeur Rust dans le contexte S1, "
          f"{len(results)-n_ok} échecs (= bugs routeur)", flush=True)


if __name__ == "__main__":
    main()
