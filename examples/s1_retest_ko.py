"""Re-test des nets KO de l'exercice S1 avec max_attempts plus haut :
si tous les legs directs passent mais connect_net echoue, c'etait le
nombre de tentatives (chaînage multi-pads), pas le routeur.

Usage : PYTHONPATH=.. python s1_retest_ko.py <results.json> <state.json>
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

from pcbc.board.state import BoardState
from pcbc.board.router import connect_net
from pcbc.board.router_rust import reset_rust_routed


def main():
    results_path, state_path = sys.argv[1], sys.argv[2]
    st = BoardState()
    st.data = json.load(open(state_path, encoding="utf-8"))
    st.data["rules"]["allow_plane_passage"] = True
    res = json.load(open(results_path, encoding="utf-8"))
    ko = [r["net"] for r in res if not r["ok"]]
    print(len(ko), "KO à retester avec max_attempts=50", flush=True)
    n_ok = 0
    for i, net in enumerate(ko):
        old = st.data["routing"]["nets"].get(net) or {"segments": [], "vias": []}
        st.route_net(net, segments=[], vias=[])
        reset_rust_routed(st)
        ok = connect_net(st, net, grid_mm=0.1, time_budget_ms=30000, max_attempts=50)
        if not ok:
            st.route_net(net, segments=old.get("segments", []), vias=old.get("vias", []),
                         width_mm=old.get("width_mm"))
            reset_rust_routed(st)
        else:
            n_ok += 1
        if (i + 1) % 10 == 0 or not ok:
            print(f"[{i+1}/{len(ko)}] {net[:40]:40s} {'OK' if ok else 'KO'}", flush=True)
    print(f"FIN retest: {n_ok}/{len(ko)} OK avec max_attempts=50", flush=True)


if __name__ == "__main__":
    main()
