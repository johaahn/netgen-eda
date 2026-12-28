"""Analyse par net des échecs S2 : pour chaque net non routé après S2,
on le re-route DANS le contexte S2 (state partiellement routé, obstacle réel)
et on compare avec la route S1 de ce net (couches, vias, longueur, largeur).

Objectif : comprendre pourquoi ça passe dans S1 et pas dans S2.
Générique : aucun nom en dur, la liste des ratés vient du state.

Usage : PYTHONPATH=.. python analyze_failed_nets.py <state_s2.json> [max_nets]
"""

import json
import math
import sys
import os
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

from pcbc.board.state import BoardState
from pcbc.board.router import connect_net
from pcbc.board.drc import _pad_positions

DATA = json.load(open(os.path.join(HERE, "hackrf_upstream_full.json"), encoding="utf-8"))


def s1_stats(net):
    r = DATA["routes"].get(net, {})
    segs = r.get("segments", [])
    lens = [math.hypot(s["to"][0] - s["from"][0], s["to"][1] - s["from"][1]) for s in segs]
    widths = sorted({round(s.get("width_mm", 0), 4) for s in segs})
    dirs = collections.Counter()
    for s in segs:
        dx, dy = abs(s["to"][0] - s["from"][0]), abs(s["to"][1] - s["from"][1])
        if dx < 1e-9 or dy < 1e-9:
            dirs["ortho"] += 1
        elif abs(dx - dy) < 1e-9:
            dirs["45°"] += 1
        else:
            dirs["autre"] += 1
    return {
        "segs": len(segs), "vias": len(r.get("vias", [])),
        "layers": sorted({s["layer"] for s in segs}),
        "longueur_mm": round(sum(lens), 2), "widths": widths, "dirs": dict(dirs),
    }


def main():
    state_path = sys.argv[1]
    max_nets = int(sys.argv[2]) if len(sys.argv) > 2 else 25
    base = BoardState()
    base.data = json.load(open(state_path, encoding="utf-8"))
    nets = base.data["routing"]["nets"]
    failed = [n for n in nets if not nets[n].get("segments")]
    # exclure les nets servis par un plan
    plane_nets = {p["net"] for p in base.data.get("planes", {}).values()}
    failed = [n for n in failed if n not in plane_nets]
    # trier par nb de pads décroissant (les gros nets d'abord)
    cnt = {n: sum(1 for ref, e in base.data["placement"].items()
                  for p in _pad_positions(ref, e) if p.get("net") == n) for n in failed}
    failed = sorted(failed, key=lambda n: -cnt[n])[:max_nets]
    print(f"{len(failed)} nets ratés analysés (contexte S2)", flush=True)

    out = []
    for i, net in enumerate(failed):
        # re-route de ce net DANS le contexte S2 (copie du state)
        st = BoardState()
        st.data = json.loads(json.dumps(base.data))
        st.data["rules"]["allow_plane_passage"] = True
        ok = connect_net(st, net, grid_mm=0.1, time_budget_ms=8000, max_attempts=2)
        e = st.data["routing"]["nets"].get(net, {})
        s2_try = {
            "ok": bool(ok), "segs": len(e.get("segments", [])), "vias": len(e.get("vias", [])),
            "layers": sorted({s["layer"] for s in e.get("segments", [])}),
        }
        s1 = s1_stats(net)
        # écart S1 vs S2-contexte
        if s1["segs"] == 0:
            diff = "pas de route S1 non plus (net mono-pad ou non connecté)"
        elif s2_try["ok"]:
            diff = "ROUTE en re-essayant dans le contexte (échec S2 = ordre/budget, pas blocage)"
        else:
            diff = (f"S1: {s1['layers']} {s1['segs']}segs/{s1['vias']}vias L={s1['longueur_mm']}mm "
                    f"dirs={s1['dirs']} | S2 retry: échoue ({s2_try['segs']} segs partiels)")
        out.append({"net": net, "pads": cnt[net], "s1": s1, "s2_retry": s2_try, "analyse": diff})
        print(f"[{i+1}/{len(failed)}] {net[:48]:48s} S1={s1['layers']}/{s1['vias']}v "
              f"S2retry={'OK' if s2_try['ok'] else 'KO'}", flush=True)

    path = os.path.join(os.path.dirname(state_path), "failed_nets_analysis.json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=str)
    print("écrit:", path, flush=True)
    ko = [o for o in out if not o["s2_retry"]["ok"] and o["s1"]["segs"] > 0]
    print(f"résumé: {len(out)} analysés, {len(ko)} bloqués même en retry dans le contexte S2 "
          f"alors que S1 les route", flush=True)


if __name__ == "__main__":
    main()
