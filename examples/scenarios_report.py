"""Rapport manuel (HORS CI) : état des 3 scénarios pour chaque carte exemple.

Scénarios (méthodologie commune hackrf_scenarios.py / jetson_scenarios.py) :
  S0 = DRC amont       : placement (+ routage) KiCad amont -> DRC pcbc seule
                         (garde-fou : 0 erreur attendu avant routage)
  S1 = pcbc_route      : placement amont exact + routage PCBC (A*)
  S2 = pcbc_full       : placement automatique PCBC + routage PCBC

Tableau Markdown : lignes = exemples, colonnes = S0/S1/S2,
cellule = "nets routés / total, erreurs DRC".

Usage (manuel, long — rediriger vers un fichier, cf. AGENTS.md §6) :
    PYTHONPATH=.. python examples/scenarios_report.py > /tmp/report.txt 2>&1
    PYTHONPATH=.. python examples/scenarios_report.py --examples hackrf,jetson --scenarios 0,1
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))


def _nets_routed_state(state, expected_nets):
    nets = state.data["routing"]["nets"]
    routed = sum(1 for n in expected_nets if nets.get(n, {}).get("segments"))
    return routed, len(expected_nets)


def _safe(fn):
    try:
        return fn(), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:160]}"


def run_hackrf(which):
    import hackrf_scenarios as hs
    out = {}
    for key, fn in (("S0", hs.scenario_kicad_drc), ("S1", hs.scenario_pcbc_route),
                    ("S2", hs.scenario_pcbc_full)):
        if key not in which:
            continue
        r, err = _safe(fn)
        if err:
            out[key] = {"error": err}
            continue
        if key == "S0":
            out[key] = {"routed": None, "total": r["nets"], "drc_errors": r["drc_errors"]}
        else:
            out[key] = {"routed": r["nets_routed"], "total": r["nets"],
                        "drc_errors": r["drc_errors"], "failed": r.get("failed_nets")}
    return out


def run_jetson(which):
    import jetson_scenarios as js
    out = {}
    for key, fn in (("S0", js.scenario_upstream_drc), ("S1", js.scenario_pcbc_route),
                    ("S2", js.scenario_pcbc_full)):
        if key not in which:
            continue
        r, err = _safe(fn)
        if err:
            out[key] = {"error": err}
            continue
        if key == "S0":
            out[key] = {"routed": None, "total": r["nets"], "drc_errors": r["placement_errors"]}
        else:
            out[key] = {"routed": r["nets_routed"], "total": r["nets"],
                        "drc_errors": r["drc_errors"], "failed": r.get("failed_nets")}
    return out


def run_orangecrab(which):
    import orangecrab as oc
    out = {}
    fns = {"S0": oc.scenario_kicad_drc,
           "S1": oc.scenario_pcbc_route_kicad_placement,
           "S2": oc.scenario_pcbc_place_and_route}
    for key, fn in fns.items():
        if key not in which:
            continue
        ret, err = _safe(fn)
        if err:
            out[key] = {"error": err}
            continue
        state, violations = ret[0], ret[1]   # S0 renvoie aussi (n_seg, n_via)
        errors = [v for v in violations if v.severity == "error"]
        expected = sorted(oc.ORANGE_NETS)
        routed, total = _nets_routed_state(state, expected)
        if key == "S0":
            routed = None   # routage amont importé, pas de "nets routés par pcbc"
        out[key] = {"routed": routed, "total": total, "drc_errors": len(errors)}
    return out


EXAMPLES = {"hackrf": run_hackrf, "jetson": run_jetson, "orangecrab": run_orangecrab}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--examples", default=",".join(EXAMPLES),
                    help="exemples à lancer, ex. hackrf,jetson")
    ap.add_argument("--scenarios", default="S0,S1,S2",
                    help="scénarios à lancer, ex. S0,S1")
    ap.add_argument("--json", default=None, help="chemin de sortie JSON optionnel")
    args = ap.parse_args()
    which = set(args.scenarios.split(","))
    report = {}
    for name in args.examples.split(","):
        name = name.strip()
        print(f"=== {name} : scénarios {sorted(which)} ===", flush=True)
        report[name] = EXAMPLES[name](which)
        print(json.dumps(report[name], default=str, indent=1), flush=True)

    # ----- tableau Markdown : lignes = exemples, colonnes = S0/S1/S2 -----
    cols = [c for c in ("S0", "S1", "S2") if c in which]
    print("\n| Exemple | " + " | ".join(cols) + " |")
    print("|---|" + "---|" * len(cols))
    for name, res in report.items():
        cells = []
        for c in cols:
            r = res.get(c)
            if r is None:
                cells.append("-")
            elif "error" in r:
                cells.append(f"ERR ({r['error']})")
            elif r["routed"] is None:
                cells.append(f"{r['total']} nets, DRC {r['drc_errors']} err")
            else:
                extra = f", {r['failed']} non routés" if r.get("failed") else ""
                cells.append(f"**{r['routed']}/{r['total']}** nets{extra}, DRC {r['drc_errors']} err")
        print(f"| {name} | " + " | ".join(cells) + " |")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1, default=str)
        print(f"\nJSON: {args.json}")


if __name__ == "__main__":
    main()
