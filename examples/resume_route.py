"""Reprise de routage : charge un state S2 existant et ne route QUE les
nets encore non routés, un par un, DANS le contexte existant (les pistes
déjà posées restent). Sauvegarde incrémentale après chaque net.

Ne relance jamais tout le board : on repart toujours du dernier state sauvé.

Usage : PYTHONPATH=.. python resume_route.py <state.json> [--passes N]
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import hackrf_scenarios as hs
from pcbc.board.state import BoardState
from pcbc.board.router import connect_net
from pcbc.board.drc import _pad_positions
from pcbc.core.schematic import NC


def main():
    state_path = sys.argv[1]
    passes = 3
    if "--passes" in sys.argv:
        passes = int(sys.argv[sys.argv.index("--passes") + 1])

    st = BoardState()
    st.data = json.load(open(state_path, encoding="utf-8"))
    # règles de la stratégie (réappliquées, idempotent)
    st.data["rules"]["allow_plane_passage"] = True
    hs.apply_reference_min_widths_from_state(st)
    lg = hs.detect_and_apply_length_groups_from_state(st)
    fine_nets = hs.fine_pitch_nets_from_data()
    # priorité : nets fine-pitch d'abord (HPWL croissant dans le groupe)
    prio = {n: i for i, n in enumerate(fine_nets)}

    plane_nets = {p["net"] for p in st.data.get("planes", {}).values()}

    def unrouted():
        nets = st.data["routing"]["nets"]
        out = []
        for ref, e in st.data["placement"].items():
            for p in _pad_positions(ref, e):
                n = p.get("net")
                if n and n != NC and n not in plane_nets and not nets.get(n, {}).get("segments"):
                    out.append(n)
        return sorted(set(out), key=lambda n: (prio.get(n, 10**9), n))

    for p in range(passes):
        todo = unrouted()
        if not todo:
            print("100% routé", flush=True)
            break
        print(f"passe {p+1}: {len(todo)} nets restants", flush=True)
        progress = 0
        for i, net in enumerate(todo):
            t0 = time.perf_counter()
            ok = connect_net(st, net, grid_mm=0.05, time_budget_ms=60000, max_attempts=5)
            dt = time.perf_counter() - t0
            if ok:
                progress += 1
            # sauvegarde incrémentale après chaque net : rien n'est jamais perdu
            json.dump(st.data, open(state_path, "w", encoding="utf-8"))
            if (i + 1) % 10 == 0 or not ok:
                print(f"  [{i+1}/{len(todo)}] {net[:44]:44s} {'OK' if ok else 'KO'} "
                      f"({dt:.1f}s) — total routés: {progress} nouveaux", flush=True)
        if progress == 0:
            print("plus de progrès sur cette passe", flush=True)
            break

    done = unrouted()
    total = len({p.get("net") for ref, e in st.data["placement"].items()
                 for p in _pad_positions(ref, e)
                 if p.get("net") and p["net"] != NC and p["net"] not in plane_nets})
    routed = total - len(done)
    print(f"FIN: {routed}/{total} nets routés, restants: {len(done)}", flush=True)
    json.dump(done, open(os.path.join(os.path.dirname(state_path),
                                       "remaining_nets.json"), "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
