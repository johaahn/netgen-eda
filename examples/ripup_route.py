"""Rip-up & retry : route les nets routables restants en enlevant (rip-up) les
nets déjà routés qui bloquent le passage (le « mur »), puis on les re-route
dans les passes suivantes. Sauvegarde incrémentale après chaque net.

Ne relance jamais tout le board : on repart toujours du dernier state sauvé.

Usage : PYTHONPATH=.. python ripup_route.py <state.json> [--passes N]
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
from pcbc.board.state import BoardState
from pcbc.board.router import connect_net, profile_failed_nets
from pcbc.board.router_rust import reset_rust_routed
from pcbc.board.drc import _pad_positions
from pcbc.core.schematic import NC


def main():
    state_path = sys.argv[1]
    passes = 8
    if "--passes" in sys.argv:
        passes = int(sys.argv[sys.argv.index("--passes") + 1])

    st = BoardState()
    st.data = json.load(open(state_path, encoding="utf-8"))
    st.data["rules"]["allow_plane_passage"] = True
    hs.apply_reference_min_widths_from_state(st)
    hs.detect_and_apply_length_groups_from_state(st)
    plane_nets = {p["net"] for p in st.data.get("planes", {}).values()}

    pad_count = Counter(p.get("net")
                        for ref, e in st.data["placement"].items()
                        for p in _pad_positions(ref, e) if p.get("net"))

    def unrouted():
        nets = st.data["routing"]["nets"]
        out = set()
        for ref, e in st.data["placement"].items():
            for p in _pad_positions(ref, e):
                n = p.get("net")
                if n and n != NC and n not in plane_nets and not nets.get(n, {}).get("segments"):
                    out.add(n)
        return sorted(n for n in out if n != NC and pad_count[n] >= 2)  # NC/monopad = non routable

    for p in range(passes):
        todo = unrouted()
        if not todo:
            print("100% routé", flush=True)
            break
        print(f"passe {p+1}: {len(todo)} nets routables restants", flush=True)
        progress = 0
        for i, net in enumerate(todo):
            t0 = time.perf_counter()
            ok = connect_net(st, net, grid_mm=0.1, time_budget_ms=30000, max_attempts=3)
            rip = []
            if not ok:
                # rip-up des nets bloquants identifiés par le profiling, puis retry
                rep = profile_failed_nets(st, [net])
                blockers = Counter()
                for r in rep:
                    for pd in r.get("detail_pads", []):
                        nb = pd.get("nearest")
                        if nb and nb[2] and nb[2] != net and nb[2] not in plane_nets \
                                and st.data["routing"]["nets"].get(nb[2], {}).get("segments"):
                            blockers[nb[2]] += 1
                for bn, _ in blockers.most_common(3):
                    st.route_net(bn, segments=[], vias=[])
                    rip.append(bn)
                if rip:
                    reset_rust_routed(st)  # la grille ROUTED est vidée et resendée complète
                    ok = connect_net(st, net, grid_mm=0.1, time_budget_ms=60000, max_attempts=3)
            if ok:
                progress += 1
            json.dump(st.data, open(state_path, "w", encoding="utf-8"))
            if (i + 1) % 10 == 0 or not ok:
                print(f"  [{i+1}/{len(todo)}] {net[:44]:44s} {'OK' if ok else 'KO'} "
                      f"(rip: {','.join(r[:18] for r in rip) or '-'}) "
                      f"({time.perf_counter()-t0:.1f}s)", flush=True)
        if progress == 0:
            print("plus de progrès sur cette passe", flush=True)
            break

    done = unrouted()
    total = sum(1 for n, c in pad_count.items() if c >= 2 and n != NC and n not in plane_nets)
    routed = total - len(done)
    print(f"FIN: {routed}/{total} nets routables routés, restants: {len(done)}", flush=True)
    json.dump(done, open(os.path.join(os.path.dirname(state_path),
                                       "remaining_nets.json"), "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
