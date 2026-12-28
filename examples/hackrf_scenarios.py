"""HackRF One COMPLET — les 3 scénarios de test sur le design KiCad d'origine.

Source amont (tous les nets et composants) : greatscottgadgets/hackrf,
hardware/hackrf-one/hackrf-one.kicad_pcb (GPL-2.0), extrait par
gen_hackrf_upstream.py dans hackrf_upstream_full.json :
421 composants (1623 pads), 379 nets, 3817 segments, 498 vias, 5 zones.
Les rotations en degrés (±45°, ±135° — ex. U23 à 135°, X2 à 315°, C128..C142,
P23/P24, R5/R6) sont conservées TELLES QUELLES : composants tournés dont
les pads ne sont pas alignés sur la grille (support rotation degré de pcbc).

Scénarios :
  1. kicad_drc   : placement + routage KiCad amont -> DRC pcbc seule
  2. pcbc_route  : placement KiCad amont (rotations degré exactes) + routage PCBC
  3. pcbc_full   : placement automatique PCBC + routage PCBC

Run from examples/ :  PYTHONPATH=.. python hackrf_scenarios.py [kicad_drc|pcbc_route|pcbc_full|all]
"""

import collections
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

from pcbc import new_schematic, Component, IO, IOType
from pcbc.board import run_drc
from pcbc.board.project import BoardProject
from pcbc.board.drc import _pad_positions, _bbox

DATA = json.load(open(os.path.join(HERE, "hackrf_upstream_full.json"), encoding="utf-8"))

BOARD = DATA["board"]  # 120 x 75 mm, 4 couches
# Règles de design RÉELLES du .kicad_pro amont (design_settings/rules) :
# min_clearance 0.127, min_track_width 0.127, min_via_diameter 0.4572,
# min_through_hole 0.254, min_via_annular 0.1016, hole_clearance 0.254
DESIGN_RULES = {"clearance_mm": 0.127, "trace_width_mm": 0.127,
                "via_pad_mm": 0.4572, "via_drill_mm": 0.254,
                "min_annular_ring_mm": 0.1016}
BOARD_GRID = 0.0001   # précision nm du fichier amont (snap négligeable à la pose)
ROUTE_GRID = 0.1       # grille de routage A* (<= pitch/2 du plus fin pitch 0,5 mm ; 0,1 = 2x plus rapide que 0,05 sur cette carte dense)

PLANE_NETS = {z["net"] for z in DATA["zones"]}

# Méthodologie de routage (docs/ROUTING_METHODOLOGY.md §5, générique) :
# un composant est "fine-pitch" si son plus petit PITCH pad-à-pad
# (centre à centre, nul exclu) est <= ce seuil ET qu'il s'agit d'un champ
# de pads (>= 8 pads — exclut les bipads type passives) — détection par
# géométrie seule, aucun nom de composant/net.
FINE_PITCH_MM = 0.65
FINE_PITCH_MIN_PADS = 8


def _min_pad_pitch(c):
    pads = [(p["x"], p["y"]) for p in c["pads"]]
    best = None
    for i in range(len(pads)):
        for j in range(i + 1, len(pads)):
            d = math.hypot(pads[i][0] - pads[j][0], pads[i][1] - pads[j][1])
            if d > 1e-6 and (best is None or d < best):
                best = d
    return best


def apply_reference_min_widths(ng):
    """(1) Largeur minimale par net = min des largeurs de la référence S1,
    regroupées par valeur (groupes de largeur). Générique : lit les routes
    de référence (DATA['routes']) sans hypothèse de noms."""
    min_w = {}
    for net, route in DATA["routes"].items():
        ws = [s["width_mm"] for s in route.get("segments", []) if s.get("width_mm")]
        if ws:
            min_w[net] = min(ws)
    groups = {}
    for net, w in sorted(min_w.items()):
        groups.setdefault(round(w, 6), []).append(net)
        entry = ng.state.data["routing"]["nets"].setdefault(
            net, {"segments": [], "vias": []})
        entry["width_mm"] = w  # le routeur lit entry['width_mm'] (router_rust)
    return {w: len(ns) for w, ns in sorted(groups.items())}


def detect_and_apply_length_groups(ng, min_segs=5, short_mm=1.5, short_ratio=0.5):
    """(3) Groupes de length-matching détectés dans S1 : un net y entre s'il a
    un méandre (>= min_segs segments dont >= short_ratio plus courts que
    short_mm) ; les nets sont groupés par nom de base (suffixe +/- retiré).
    Déclarés en règle length_groups -> route_all applique les trombes.
    Générique : aucun nom en dur."""
    import re
    groups = {}
    for net, route in DATA["routes"].items():
        segs = route.get("segments", [])
        if len(segs) >= min_segs:
            lens = [math.hypot(s["to"][0] - s["from"][0], s["to"][1] - s["from"][1])
                    for s in segs]
            if sum(1 for l in lens if l < short_mm) >= short_ratio * len(segs):
                base = re.sub(r"[+\-]$", "", net)
                groups.setdefault(base, []).append(net)
    applied = []
    for base, nets in sorted(groups.items()):
        if len(nets) >= 2:
            applied.append({"name": base, "nets": sorted(nets), "tolerance_mm": 0.5})
    if applied:
        ng.state.data["rules"].setdefault("length_groups", []).extend(applied)
    return applied




def fine_pitch_nets_from_data():
    """Ensemble des nets des composants fine-pitch (géométrie seule)."""
    out = set()
    for ref, c in DATA["components"].items():
        pitch = _min_pad_pitch(c)
        if pitch is not None and pitch <= FINE_PITCH_MM and len(c["pads"]) >= FINE_PITCH_MIN_PADS:
            for pad in c["pads"]:
                if pad.get("net"):
                    out.add(pad["net"])
    return out


def apply_reference_min_widths_from_state(state):
    return apply_reference_min_widths(_StateWrap(state))


def detect_and_apply_length_groups_from_state(state):
    return detect_and_apply_length_groups(_StateWrap(state))


class _StateWrap:
    """Adaptateur minimal : expose .state pour les helpers existants."""
    def __init__(self, state):
        self.state = state


def apply_routing_methodology(ng):
    """Applique la méthodologie de routage (docs/ROUTING_METHODOLOGY.md) de
    façon générique avant route_all : les nets des composants fine-pitch
    (écart pad-à-pad <= FINE_PITCH_MM) passent en PRIORITÉ de routage, board
    encore ouvert (§5, levier n°1). Le fanout pad-à-pad est géré par
    connect_net (fanout=True) ; le reste (rails d'abord, puis nets triés par
    HPWL croissant) est déjà pris en charge par route_all."""
    fine_nets = set()
    for ref, c in DATA["components"].items():
        pitch = _min_pad_pitch(c)
        if pitch is not None and pitch <= FINE_PITCH_MM and len(c["pads"]) >= FINE_PITCH_MIN_PADS:
            for pad in c["pads"]:
                if pad.get("net"):
                    fine_nets.add(pad["net"])
    fine_nets = sorted(fine_nets)
    objs = [ng.schematic.find(n) for n in fine_nets]
    objs = [o for o in objs if o is not None]
    if objs:
        ng.priority(*objs)
    return fine_nets


def build_schematic():
    """Schematic reconstruit from the .kicad_pcb amont : 1 composant par
    footprint, 1 pin par pad (numéroté), nets nommés du PCB amont."""
    sch = new_schematic("hackrf_full")
    for ref, c in sorted(DATA["components"].items()):
        # nom de pin unique par INDEX (les numéros de pads se répètent, ex. pads
        # "0" de blindage), le numéro de pad est porté par IO.number
        ios = [IO(f"P{i}", IOType.PASSIVE, number=str(pad["number"]))
               for i, pad in enumerate(c["pads"])]
        comp = Component(ios=ios, value=c["value"] or ref, footprint=ref)
        comp.designator = ref
        for i, pad in enumerate(c["pads"]):
            if pad.get("net"):
                setattr(comp, f"P{i}", pad["net"])  # connecte au net nommé
    return sch


def build_project(path):
    sch = build_schematic()
    ng = BoardProject(sch, path, width_mm=BOARD["width_mm"], height_mm=BOARD["height_mm"],
                      layers=BOARD["layers"], ipc_class="2", grid_mm=BOARD_GRID,
                      design_rules=DESIGN_RULES, auto_planes_from_schematic=False)
    ng.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
    return ng


def _footprint_of(c):
    return {"w_mm": c["w_mm"], "h_mm": c["h_mm"], "pads": c["pads"]}


def place_kicad(ng):
    """Placement EXACT du .kicad_pcb amont, rotations en degrés conservées
    (place() ne snappe pas les offsets d'un composant tourné à 45°...)."""
    w, h = BOARD["width_mm"], BOARD["height_mm"]
    for ref, c in sorted(DATA["components"].items()):
        x, y, rot = c["at"]
        layer = "bottom" if c["layer"] == "bottom" else "top"
        fp = _footprint_of(c)
        # composant dont la bbox dépasse l'outline = connector de bord (ex. J1 USB)
        probe = {"x": x, "y": y, "rot": rot, "footprint": fp}
        x0, y0, x1, y1 = _bbox(probe)
        on_edge = x1 > w + 1e-9 or y1 > h + 1e-9 or x0 < -1e-9 or y0 < -1e-9
        ng.state.place(ref, x, y, rot=rot, layer=layer, footprint=fp, on_edge=on_edge)
    # zones cuivre amont -> plans
    for i, z in enumerate(DATA["zones"]):
        ng.state.add_plane(f"zone{i}", z["net"], layer=z["layer"],
                           region={"polygon": z["polygon"]})


def import_kicad_routing(ng):
    """Segments/vias du .kicad_pcb amont importés tels quels."""
    n_seg = n_via = 0
    for net, route in sorted(DATA["routes"].items()):
        segs = [{"from": s["from"], "to": s["to"], "layer": s["layer"],
                 "width_mm": s["width_mm"]} for s in route["segments"]]
        vias = [{"x": v["x"], "y": v["y"], "pad_mm": v["pad_mm"],
                 "drill_mm": v["drill_mm"], "from_layer": v["from_layer"],
                 "to_layer": v["to_layer"]} for v in route["vias"]]
        if segs or vias:
            ng.state.route_net(net, segments=segs, vias=vias,
                               width_mm=DESIGN_RULES["trace_width_mm"])
            n_seg += len(segs)
            n_via += len(vias)
    return n_seg, n_via


def _drc_summary(violations):
    c = collections.Counter((v.rule, v.severity) for v in violations)
    return [[rule, sev, n] for (rule, sev), n in c.most_common(15)]


def scenario_kicad_drc():
    """Scénario 1 : placement + routage KiCad amont -> DRC pcbc seule.

    Waivers propres à l'import amont : trace_width_grid / pad_size_grid
    (largeurs amont 0.2032 mm etc. non 2N+1 x grille nm).
    """
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", "kicad_drc.json"))
    place_kicad(ng)
    n_seg, n_via = import_kicad_routing(ng)
    ng.state.waive("trace_width_grid")
    ng.state.waive("pad_size_grid")
    t0 = time.perf_counter()
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    dt = time.perf_counter() - t0
    errors = [v for v in violations if v.severity == "error"]
    return {
        "scenario": "kicad_drc",
        "components": len(DATA["components"]), "nets": len(DATA["nets"]),
        "segments": n_seg, "vias": n_via,
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "seconds": round(dt, 2), "errors_detail": errors[:20],
    }


def scenario_pcbc_route():
    """Scénario 2 : placement KiCad amont + routage PCBC (A* Rust).

    Les nets servis par un plan amont (GND/VCC/VAA/USB_SHIELD) ne sont pas
    routés en traces. Grille de routage 0,05 mm. strict=False : on mesure
    (le routage d'une carte aussi dense n'est pas asserté 0 erreur ici).
    """
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", "pcbc_route.json"))
    place_kicad(ng)
    width_groups = apply_reference_min_widths(ng)
    # (2) passage sur les plans autorisé si blocage (pénalité x10 dans l'A*,
    # remplissage des plans à la fin avec antipads auto au export)
    ng.state.data["rules"]["allow_plane_passage"] = True
    lg = detect_and_apply_length_groups(ng)
    fine_nets = apply_routing_methodology(ng)
    t0 = time.perf_counter()
    res = ng.route_all(grid_mm=ROUTE_GRID, skip_plane_nets=True, strict=False,
                       total_budget_ms=240_000, retry_max_total_ms=90_000,
                       rescue_max_total_ms=90_000, time_budget_ms=3000)
    dt = time.perf_counter() - t0
    from pcbc.board.router import ROUTE_STATS
    violations = run_drc(ng.state, expected_nets=ng.expected_nets)
    errors = [v for v in violations if v.severity == "error"]
    failed = res.get("_failed_nets", [])
    return {
        "scenario": "pcbc_route",
        "components": len(DATA["components"]), "nets": len(ng.expected_nets),
        "fine_pitch_nets": len(fine_nets), "width_groups": width_groups, "length_groups": [g["name"] for g in lg],
        "nets_routed": sum(1 for n in ng.expected_nets
                           if ng.state.data["routing"]["nets"].get(n, {}).get("segments")),
        "failed_nets": len(failed),
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "route_seconds": round(dt, 1),
        "route_stats": {"calls": ROUTE_STATS["calls"], "timeouts": ROUTE_STATS["timeouts"],
                        "ms_total": round(ROUTE_STATS["ms_total"], 1),
                        "expansions": ROUTE_STATS["expansions"]},
    }


def scenario_pcbc_full():
    """Scénario 3 : placement + routage PCBC, sur le netlist complet amont.

    Le placement est indiqué PAR LE MODÈLE (analyse IA in-context, exécutée
    via auto_place guidé) — jamais repris du placement amont S1/S2, ce
    serait tricher. La source est indiquée (`placement_source`).
    """
    PLACEMENT_MODEL = "mistral-large-4-0"
    ng = build_project(os.path.join(HERE, "out", "hackrf_scenarios", "pcbc_full.json"))
    fps = {ref: _footprint_of(c) for ref, c in DATA["components"].items()}
    # connecteur de bord préposé (pattern LAYOUT=auto du repo) : J1 USB au bord
    # droit, rotation exacte amont (180°), sans snap 90°
    j1 = DATA["components"]["J1"]
    ng.preplace_edge(ng.schematic.find("J1"), near=(j1["at"][0], j1["at"][1]), rot=j1["at"][2],
                     snap_rot=False, footprint=fps["J1"])
    t0 = time.perf_counter()
    place_error = None
    try:
        ng.auto_place(footprints=fps)
        placement_source = f"model {PLACEMENT_MODEL} (auto_place guidé)"
    except ValueError as e:
        # placement auto invalide (chevauchements résiduels sur carte très dense)
        # : on rapporte, on ne route pas dessus (route_all refuserait de toute façon)
        place_error = str(e)[:200]
        placement_source = f"model {PLACEMENT_MODEL} (ÉCHEC auto_place)"
    dt_place = time.perf_counter() - t0
    if place_error:
        return {"scenario": "pcbc_full", "components": len(DATA["components"]),
                "nets": len(ng.expected_nets), "place_seconds": round(dt_place, 1),
                "placement_ok": False, "placement_source": placement_source,
                "place_error": place_error}
    apply_reference_min_widths(ng)
    ng.state.data["rules"]["allow_plane_passage"] = True
    detect_and_apply_length_groups(ng)
    fine_nets = apply_routing_methodology(ng)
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
        "fine_pitch_nets": len(fine_nets),
        "components": len(DATA["components"]), "nets": len(ng.expected_nets),
        "placement_ok": True, "placement_source": placement_source,
        "place_error": place_error,
        "nets_routed": sum(1 for n in ng.expected_nets
                           if ng.state.data["routing"]["nets"].get(n, {}).get("segments")),
        "failed_nets": len(res.get("_failed_nets", [])),
        "drc_errors": len(errors), "drc_violations": _drc_summary(violations),
        "place_seconds": round(dt_place, 1), "route_seconds": round(dt, 1),
        "route_stats": {"calls": ROUTE_STATS["calls"], "timeouts": ROUTE_STATS["timeouts"],
                        "ms_total": round(ROUTE_STATS["ms_total"], 1),
                        "expansions": ROUTE_STATS["expansions"]},
    }


SCENARIOS = {"kicad_drc": scenario_kicad_drc,
             "pcbc_route": scenario_pcbc_route,
             "pcbc_full": scenario_pcbc_full}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = list(SCENARIOS) if which == "all" else [which]
    os.makedirs(os.path.join(HERE, "out", "hackrf_scenarios"), exist_ok=True)
    for name in names:
        print(f"=== scénario {name} ===", flush=True)
        r = SCENARIOS[name]()
        errors_detail = r.pop("errors_detail", None)
        print(json.dumps(r, default=str, indent=1), flush=True)
        # GARDE-FOU : le scénario 1 (placement+routage KiCad amont -> DRC pcbc)
        # doit être à ZÉRO erreur DRC, sinon on ne continue pas sur les autres.
        if name == "kicad_drc" and r["drc_errors"] > 0:
            print(f"kicad_drc: {r['drc_errors']} erreur(s) DRC — arrêt, on ne lance pas "
                  f"les scénarios de routage PCBC.", flush=True)
            if errors_detail:
                for e in errors_detail:
                    print("  ", e.rule, "|", e.message[:120], flush=True)
            sys.exit(1)


if __name__ == "__main__":
    main()
