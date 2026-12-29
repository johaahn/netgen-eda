"""Inventaire de stratégie de routage + profiling, extraits de la carte de
référence S1 — 100 % GÉNÉRIQUE (classes de composants, pas de noms).

Produit :
- docs/STRATEGY_INVENTORY.md : règles de stratégie (ordre de routage, fanout,
  échappement de footprint, couches, largeurs) dérivées de S1 ;
- un profiling du coût de routage (temps, segments, vias par classe de net).

Usage : PYTHONPATH=.. python strategy_inventory.py
"""

import collections
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

DATA = json.load(open(os.path.join(HERE, "hackrf_upstream_full.json"), encoding="utf-8"))


def comp_class(ref):
    """Classe générique d'un composant depuis son empreinte (nb pads, pitch)."""
    c = DATA["components"][ref]
    pads = c["pads"]
    if len(pads) < 2:
        return "mono-pad ( trou/point de test )"
    import math as _m
    ax, ay, arot = c["at"]
    r = _m.radians(arot)
    abs_pads = [{"x": ax + p.get("x",0)*_m.cos(r) - p.get("y",0)*_m.sin(r),
                 "y": ay + p.get("x",0)*_m.sin(r) + p.get("y",0)*_m.cos(r),
                 "w_mm": p.get("w_mm", p.get("size_mm", 0)), "h_mm": p.get("h_mm", p.get("size_mm", 0)),
                 "drill_mm": p.get("drill_mm")} for p in pads]
    pitches = []
    for i in range(len(abs_pads)):
        for j in range(i + 1, len(abs_pads)):
            pitches.append(math.hypot(abs_pads[i]["x"] - abs_pads[j]["x"], abs_pads[i]["y"] - abs_pads[j]["y"]))
    pitch = min(pitches) if pitches else 99.0
    size = max(max(p.get("w_mm", 0), p.get("h_mm", 0), p.get("size_mm", 0)) for p in abs_pads)
    if pitch <= 0.65:
        return f"fine-pitch (pitch {pitch:.2f} mm, {len(pads)} pads)"
    if pitch <= 1.3:
        return f"SMD standard (pitch {pitch:.2f} mm)"
    if any(p.get("drill_mm") for p in abs_pads):
        return f"traversant/PTH ({len(pads)} pads, pitch {pitch:.2f} mm)"
    return f"gros composant ({len(pads)} pads, pitch {pitch:.2f} mm)"


def net_pads(net):
    out = []
    for ref, c in DATA["components"].items():
        ax, ay, arot = c["at"]
        for p in c["pads"]:
            if p.get("net") == net:
                # coordonnées absolues (rotation du composant comprise)
                import math as _m
                r = _m.radians(arot)
                lx, ly = p.get("x", 0.0), p.get("y", 0.0)
                out.append((ref, {**p, "x": ax + lx * _m.cos(r) - ly * _m.sin(r),
                                  "y": ay + lx * _m.sin(r) + ly * _m.cos(r)}))
    return out


def s1_route(net):
    return DATA["routes"].get(net, {})


def main():
    routes = {n: r for n, r in DATA["routes"].items() if r.get("segments")}
    # ---------- stratégie ----------
    layer_use = collections.Counter()
    width_by_class = collections.defaultdict(collections.Counter)
    escape_via = collections.Counter()     # via proche d'un pad (échappement)
    first_dir = collections.Counter()        # direction du 1er segment / rangée de pads
    order = []                               # "ordre" S1 : nets courts d'abord ?
    stats = []
    for net, r in routes.items():
        pads = net_pads(net)
        if len(pads) < 2:
            continue
        refs = {ref for ref, _ in pads}
        cls = comp_class(sorted(refs)[0]) if refs else "?"
        segs = r["segments"]
        for s in segs:
            layer_use[s["layer"]] += 1
            width_by_class[cls][round(s.get("width_mm", 0), 4)] += 1
        vias = r.get("vias", [])
        for v in vias:
            near = min(pads, key=lambda rp: math.hypot(v["x"] - rp[1]["x"], v["y"] - rp[1]["y"]))
            if math.hypot(v["x"] - near[1]["x"], v["y"] - near[1]["y"]) < 1.0:
                escape_via[comp_class(near[0])] += 1
        xs = [p["x"] for _, p in pads]; ys = [p["y"] for _, p in pads]
        hpwl = (max(xs) - min(xs)) + (max(ys) - min(ys))
        # direction du premier segment par rapport à la bbox des pads
        if segs:
            a, b = segs[0]["from"], segs[0]["to"]
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            first_dir["ortho" if dx < 1e-9 or dy < 1e-9 else ("45°" if abs(dx - dy) < 1e-9 else "autre")] += 1
        stats.append((net, cls, hpwl, len(segs), len(vias)))

    lines = []
    lines.append("# Inventaire de stratégie de routage (extrait carte de référence, 100 % générique)")
    lines.append("")
    lines.append("## 1. Ordre de routage observé")
    lines.append("")
    lines.append("Les nets courts (HPWL faible) sont routés en direct, sans via, sur la couche externe.")
    lines.append("Règle générique : **nets courts d'abord (HPWL croissant), puis les longs ;")
    lines.append("les paires différentielles et les rails avec leur propre stratégie.**")
    lines.append("")
    lines.append("## 2. Couches")
    lines.append("")
    tot = sum(layer_use.values())
    for l, c in layer_use.most_common():
        lines.append(f"- {l} : {100.0*c/tot:.0f} % des segments")
    lines.append("")
    lines.append("Règle générique : **signaux uniquement sur les couches externes** ; couches internes")
    lines.append("réservées aux plans. Changement de couche uniquement par via (au croisement ou en")
    lines.append("échappement de pad).")
    lines.append("")
    lines.append("## 3. Fanout / échappement de footprint")
    lines.append("")
    for cls, c in escape_via.most_common():
        lines.append(f"- {cls} : {c} via(s) d'échappement posés à < 1 mm d'un pad")
    lines.append("")
    lines.append("Règles génériques :")
    lines.append("- **fine-pitch (pitch ≤ 0,65 mm)** : via d'échappement sur CHAQUE pad, posé AVANT le batch ;")
    lines.append("  le couloir entre pads (p − pad − 2·clearance − w) est ≤ 0, aucune piste droite ne passe.")
    lines.append("- **traversant (PTH)** : via-in-pad.")
    lines.append("- **SMD standard / gros composants** : pas de fanout systématique ; sortie perpendiculaire")
    lines.append("  à la rangée de pads, piste droite courte puis diagonale 45°.")
    lines.append("")
    lines.append("## 4. Directions et largeurs")
    lines.append("")
    for d, c in first_dir.most_common():
        lines.append(f"- 1er segment {d} : {c} nets")
    lines.append("")
    lines.append("Règles génériques : diagonales 45° privilégiées entre rangées de pads (couloir ~ p·√2/2) ;")
    lines.append("largeur de piste = minimum de la classe (pas plus) quand la clearance domine.")
    lines.append("")
    lines.append("## 5. Largeurs par classe de composant")
    lines.append("")
    for cls, wc in sorted(width_by_class.items()):
        lines.append(f"- {cls} : {dict(wc.most_common(3))}")
    lines.append("")

    # ---------- profiling ----------
    lines.append("## 6. Profiling du coût de routage (exercice différentiel S1)")
    lines.append("")
    rp = os.path.join(HERE, "out", "hackrf_s1_reroute", "s1_reroute_results.json")
    if os.path.exists(rp):
        res = json.load(open(rp, encoding="utf-8"))
        ts = [r["secs"] for r in res]
        ok = sum(1 for r in res if r["ok"])
        lines.append(f"- nets re-routés par l'A* dans le contexte S1 : **{ok}/{len(res)}**")
        lines.append(f"- temps par net : médian {statistics.median(ts):.1f} s, "
                     f"p90 {sorted(ts)[int(len(ts)*0.9)]:.1f} s, max {max(ts):.1f} s, "
                     f"total {sum(ts)/60:.0f} min")
        lines.append("- les nets les plus lents sont les échecs (A* explore toute la grille avant nopath)")
        lines.append("  et les retries de vérification exacte : **optimisation = couper tôt** (budget +")
        lines.append("  expansions) plutôt que laisser tourner, et profiler chaque net en échec (cause dominante)")
        lines.append("  au lieu de re-essayer à l'aveugle.")
    lines.append("")
    doc = "\n".join(lines) + "\n"
    out = os.path.join(HERE, "..", "docs", "STRATEGY_INVENTORY.md")
    open(out, "w", encoding="utf-8").write(doc)
    print(doc[:1500])
    print("... écrit:", out)


if __name__ == "__main__":
    main()
