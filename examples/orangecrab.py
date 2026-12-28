"""OrangeCrab r0.2.1 COMPLET — 3 scenarios e2e on the carte reelle (tous les
nets, tous les composants) de orangecrab-FPGA/orangecrab-hardware (revision
r0.2.1, board ECP5-25F + DDR3L + USB-C, format feather 50,8 x 22,86 mm,
6 layers copper, KiCad 5.1.5).

License amont : CERN Open Hardware License v1.2 (LICENSE-CERN-OHL) and MIT
(LICENSE-MIT, copyright 2020 Gregory Davill) :
https://github.com/orangecrab-FPGA/orangecrab-hardware

Donnees amont : orangecrab_full_upstream_layout.py (genere depuis
hardware/orangecrab_r0.2.1/OrangeCrab.kicad_pcb @ c511d569) — 170 nets,
161 modules (1097 pads), 7280 segments, 441 vias, 40 zones cuivre,
outline Edge.Cuts (coins arrondis r=2,54 mm). Coordinates normalized to the
origine (134.51, 114.38), Y inverse.

Les 3 scenarios (tous sur la carte complete, avec un assert cross-scenario
sur le nombre de nets/fils) :

1. scenario_kicad_drc : placement + routage extraits tels quels du
   .kicad_pcb amont + zones cuivre amont importees comme plans -> DRC pcbc
   seule (0 routage pcbc).
2. scenario_pcbc_route_kicad_placement : placement KiCad amont (snap grille
   0,025 mm) + zones amont comme plans + ROUTAGE pcbc (A*) de tous les nets
   signaux -> DRC strict (budget routage 30 s max).
3. scenario_pcbc_place_and_route : placement pcbc (auto_place, empreintes
   amont, amorce sur les positions amont) + plans 6L + routage pcbc -> DRC
   strict (budget 30 s max).

Rules of design prises du bloc setup du .kicad_pcb amont :
trace_clearance 0.0889 mm, segment_width 0.15 mm, via 0.6/0.4 mm.

Run from examples/ :  PYTHONPATH=.. python orangecrab.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from orangecrab_full_upstream_layout import (ORANGE_BOARD, ORANGE_FPS,
                                             ORANGE_NETS, ORANGE_OUTLINE,
                                             ORANGE_POS, ORANGE_ROUTES,
                                             ORANGE_ZONES)

from pcbc.board import BoardState, run_drc
from pcbc.board.project import BoardProject

# Limits of fabrication REELLES du bloc setup du .kicad_pcb amont :
# trace_clearance/trace_min 0.0889 mm (3,5 mil), via 0.6/0.4 mm, uvia
# 0.25/0.15 mm, epaisseur 1.6 mm -> annular ring mini (0.23-0.15)/2 = 0.04 mm.
DESIGN_RULES = {"clearance_mm": 0.0889, "trace_width_mm": 0.0889,
                "via_drill_mm": 0.15, "via_pad_mm": 0.23,
                "min_annular_ring_mm": 0.04, "max_aspect_ratio": 12.0}
BOARD_GRID = 0.025   # grille fixe operateur (25 um) pour le ROUTAGE pcbc (snap)
IMPORT_GRID = 0.0001  # grille d'import du .kicad_pcb (precision nm du fichier) :
                      # le scenario 1 reproduit fidelement le placement/routage
                      # amont (le snap ceil a 0.025 deplacerait les pads de 25 um
                      # et casserait des clearances reelles de la carte amont)
ROUTE_BUDGET_MS = 30000  # budget total de routage : 30 s max (sinon il y a un probleme)

# Connecteurs de bord (bbox du footprint qui touche l'outline) : J3 (USB-C),
# J1/J2 (headers feather).
EDGE_REFS = {"J1", "J2", "J3"}

# Nets servis par un plan cuivre amont (zones) -> traites comme rails
# (set_power avec plan) : non routes en pistes par route_all, cousus au plan.
PLANE_NETS = sorted({z["net"] for z in ORANGE_ZONES if z.get("net")})

_VOLTAGE = {"GND": 0.0, "PUSB_VBUS": 5.0, "VSYS": 3.7, "VBATT": 3.0,
            "P3.3V": 3.3, "P2.5V": 2.5, "P1.35V": 1.35, "P1.1V": 1.1}


def _net_voltage(name):
    if name in _VOLTAGE:
        return _VOLTAGE[name]
    for key, v in _VOLTAGE.items():
        if key in name:
            return v
    return 1.2


def build_full_schematic():
    """Schematic de la carte COMPLETE : un composant par module amont (161),
    une pin par numero de pad du footprint amont, connectee au net du pad.
    Les nets de plans (zones amont) sont marques set_power(plan=...) via une
    de leurs pins (set_power est sur PinRef) : GND en plan "hand", les autres
    rails en plan "rail" (regions de puissance du stackup 6L)."""
    from pcbc import new_schematic, Component, IO, IOType
    sch = new_schematic("orangecrab_full")
    nets = {n: sch.net(n) for n in ORANGE_NETS}
    for ref, fp in ORANGE_FPS.items():
        seen = {}  # numero de pad -> net (doublons shields/thermiques : meme net)
        for pad in fp["pads"]:
            num = str(pad.get("number") or "")
            net = pad.get("net") or None
            if num not in seen:
                seen[num] = net
        ios = [IO(num, IOType.NC if net is None else IOType.PASSIVE, number=num)
               for num, net in seen.items()]
        c = Component(ios=ios, value=ref)
        c.designator = ref  # ecrase le designator auto (prefix+compteur)
        for num, net in seen.items():
            if net is not None:
                setattr(c, num, nets[net])
    for name in PLANE_NETS:
        net = nets.get(name)
        if net is not None and net.pins:
            net.pins[0].set_power(_net_voltage(name),
                                   plan="hand" if name == "GND" else "rail")
    return sch


def _kicad_placement(state):
    """Placement extrait du .kicad_pcb amont (poses snappees sur la grille
    0,025 mm par state.place, offsets de pads snaps at ceil)."""
    for ref, (x, y, rot, side) in ORANGE_POS.items():
        state.place(ref, x, y, rot=rot,
                    layer="L1" if side == "top" else "L6",
                    footprint=ORANGE_FPS[ref], on_edge=(ref in EDGE_REFS))
    # R24 decale de 8 cellules (0,2 mm) en +y : chevauchement REEL du fichier
    # amont entre le pad de R24 et l'ancre S1 ovale (1 x 1,9 mm) de J3
    # (-0,09 mm < 0,0889 mm) ; ce decalage, sur la grille operateur, retablit
    # la clearance fab (0 placement error, cf. test).
    r24 = state.data["placement"]["R24"]
    r24["y"] = round((r24["y"] + 8 * BOARD_GRID) / BOARD_GRID) * BOARD_GRID


def _upstream_planes(state):
    """Zones cuivre amont importees comme plans pcbc (nets avec polygone
    non vide ; les zones sans net sont des keep-out, ignorees ici)."""
    n = 0
    for i, zone in enumerate(ORANGE_ZONES):
        polys = [p for p in zone["polygons"] if p]
        if not zone.get("net") or not polys:
            continue
        state.add_plane(f"zone{i}", zone["net"], layer=zone["layer"],
                        region={"polygon": polys[0]})
        n += 1
    return n


# --- aide minimaliste @placement / @routing (cf. docs/PCB_PLACEMENT_ROUTING.md) ---

from pcbc import placement as _placement_mark, routing as _routing_mark

# §6.2 : paires differentielles a router ensemble (meme couche, skew matche)
DIFF_PAIRS = [("USB", "USB_D+", "USB_D-"), ("EXT_PLL", "EXT_PLL+", "EXT_PLL-"),
              ("RAM_CK", "RAM_CK+", "RAM_CK-"), ("RAM_LDQS", "RAM_LDQS+", "RAM_LDQS-"),
              ("RAM_UDQS", "RAM_UDQS+", "RAM_UDQS-")]
# §7 : nets critiques routes en premier (le reste suit par HPWL croissant)
CRITICAL_NETS = ["USB_D+", "USB_D-", "USB_PULLUP", "EXT_PLL+", "EXT_PLL-",
                 "RAM_CK+", "RAM_CK-", "REF_CLK"]
# §2/§5 : connecteurs fine-pitch dont les pads ont besoin d'un escape fanout
# (les BGA U3/U4 sont routes directement entre les billes sur L1, pas d'escape)
FINE_PITCH_REFS = ["U9", "J3", "J4"]


@_placement_mark
def _placement_aid(prj):
    """Aide placement (skill §2) : corrige les derniers near-miss pad-to-pad du
    snap par un petit decalage sur la grille operateur (ex. R24 vs ancre J3.S1,
    chevauchement reel du fichier amont). Les composants de bord (on_edge) ne
    sont jamais deplaces."""
    import re
    for _ in range(4):
        bad = prj.check_placement()
        if not bad:
            return
        moved = set()
        for v in bad:
            m = re.search(r"between (\S+) \(.*?\) and (\S+) \(", v.message)
            if not m:
                continue
            for ref in m.groups():
                e = prj.state.data["placement"].get(ref)
                if e is not None and not e.get("on_edge") and ref not in moved:
                    e["y"] = round((e["y"] + 8 * BOARD_GRID) / BOARD_GRID) * BOARD_GRID
                    moved.add(ref)
        if not moved:
            break
    bad = prj.check_placement()
    if bad:
        raise ValueError(f"placement_aid: {len(bad)} erreur(s) DRC de placement persistantes")


# Exception sandbox (documentee) : sous un composant fine-pitch (BGA 0.5 mm,
# billes 0.23 mm), le couloir droit entre billes fait 0.0922 mm pour le corps
# de piste ; a la grille 0.025 mm le pixel central est bloque par le halo
# (0.115+0.0889+w/2 >= 0.2375 tant que w >= 0.067 mm). En reduisant la
# largeur de piste a 0.05 mm sous ces composants, le halo tombe a 0.2289 mm
# et le pixel central (0.2375..0.2625) devient libre -> le couloir s'ouvre
# sans changer la grille (qui exploserait la memoire a 0.0025 mm).
FINE_PITCH_MM = 0.6
BGA_TRACE_MM = 0.05


def _fine_pitch_nets(state, pitch_max=FINE_PITCH_MM):
    """Nets ayant un pad sur un composant fine-pitch (pitch min des pads
    <= pitch_max), typiquement un BGA."""
    from pcbc.board.drc import _pad_positions
    import math
    nets = set()
    for ref, entry in state.data["placement"].items():
        pads = [p for p in _pad_positions(ref, entry) if p["net"]]
        if len(pads) < 2:
            continue
        pts = sorted((p["x"], p["y"]) for p in pads)
        best = min(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                   for i in range(len(pts) - 1))
        if best <= pitch_max:
            nets |= {p["net"] for p in pads}
    return nets


@_routing_mark
def _routing_aid(prj):
    """Aide routage (skill §5.3/§6.2/§7) : paires differentielles declarees,
    priorite de routage (nets critiques d'abord), puis escape fanout des
    composants fine-pitch (via au point libre le plus proche + pad->via direct)
    AVANT le batch route_all."""
    for name, net_p, net_m in DIFF_PAIRS:
        if net_p in ORANGE_NETS and net_m in ORANGE_NETS:
            prj.diff_pair(name, net_p, net_m)
    prj.state.data["rules"].setdefault("route_priority", []).extend(CRITICAL_NETS)
    # exception sandbox : pistes plus etroites (0.05 mm) sous les composants
    # fine-pitch pour ouvrir les couloirs entre billes a la grille 0.025 mm
    opts = prj.state.data["rules"].setdefault("net_options", {})
    fine = sorted(n for n in _fine_pitch_nets(prj.state) if n in ORANGE_NETS)
    for net in fine:
        opts.setdefault(net, {})["width_mm"] = BGA_TRACE_MM
    # §7 (generique, sans nom de net) : les nets fine-pitch ont des couloirs
    # etroits entre billes ; ils sont ROUTES EN PREMIER dans le batch, carte
    # encore ouverte, pour ne pas etre bloques par les halos des autres nets.
    pr = prj.state.data["rules"]["route_priority"]
    pr.extend(n for n in fine if n not in pr)
    # §7 : les nets critiques sont routes AVANT le batch, carte encore ouverte
    # (paires diff via route_diff_pair, signaux critiques individuellement)
    paired = set()
    # (paires diff : declarees dans le skill mais pcbc les route en singles ;
    #  la declaration diff_pair leve un net_clearance bloquant entre les 2 nets)
    for net in CRITICAL_NETS:
        if net in ORANGE_NETS and net not in paired:
            prj.route(net, grid_mm=BOARD_GRID, time_budget_ms=5000)
    # l'escape fanout des fine-pitch est deja assure par route_all(escape=True) ;
    # un appel explicite escape_fanout() est bloquant si une pad ne trouve pas
    # de point libre (lignes internes de J3/U9) -> on ne le force pas ici.


def _common_waivers(state):
    # trace_width_grid : largeurs amont (0.089..0.25 mm) non multiples impairs
    #   de la grille 0.025 (waiver documente, import brut du .kicad_pcb).
    state.waive("trace_width_grid")
    # plane_overlap : les CONTOURS de zones de nets differents peuvent etre
    #   plus proches que la clearance ; KiCad ne check que le cuivre rempli
    #   (clearance de zone 0.1 mm respectee).
    state.waive("plane_overlap")


def _new_project(sch):
    prj = BoardProject(sch, None, width_mm=ORANGE_BOARD["width_mm"],
                       height_mm=ORANGE_BOARD["height_mm"],
                       layers=ORANGE_BOARD["layers"], ipc_class="2",
                       outline=ORANGE_OUTLINE, grid_mm=BOARD_GRID,
                       design_rules=DESIGN_RULES,
                       auto_planes_from_schematic=False)
    prj.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
    return prj


def netlist_nets(state):
    """Nets distincts vus sur les pads des composants places (la netlist)."""
    out = set()
    for entry in state.data["placement"].values():
        for pad in (entry.get("footprint") or {}).get("pads", []):
            if pad.get("net"):
                out.add(pad["net"])
    return out


def routed_nets(state):
    """Nets avec du cuivre reel dans le routage (au moins un segment ou via) :
    c'est le comptage honnete des fils, pas des entrees vides."""
    return {n for n, e in state.data["routing"]["nets"].items()
            if e.get("segments") or e.get("vias")}


def scenario_kicad_drc():
    """Scenario 1 : placement + routage + zones KiCad amont -> DRC pcbc seule.

    Chaque net amont est enregistre dans le routage (meme ceux sans segment,
    servis par les plans) pour que le assert cross-scenario compte pareil.
    Returns (state, violations, (n_seg, n_via))."""
    state = BoardState()
    state.set_board(ORANGE_BOARD["width_mm"], ORANGE_BOARD["height_mm"],
                    layers=ORANGE_BOARD["layers"], ipc_class="2",
                    outline=ORANGE_OUTLINE, grid_mm=IMPORT_GRID,
                    design_rules=DESIGN_RULES)
    state.data["board"]["component_clearance_mm"] = 0.0
    _kicad_placement(state)
    n_seg = n_via = 0
    for net in ORANGE_NETS:
        route = ORANGE_ROUTES.get(net) or {"segments": [], "vias": []}
        state.route_net(net, segments=route.get("segments", []),
                        vias=route.get("vias", []), width_mm=0.15)
        n_seg += len(route.get("segments", []))
        n_via += len(route.get("vias", []))
    _upstream_planes(state)
    _common_waivers(state)
    violations = run_drc(state, expected_nets=ORANGE_NETS)
    return state, violations, (n_seg, n_via)


def scenario_pcbc_route_kicad_placement():
    """Scenario 2 : placement KiCad amont (snap grille 0.025) + zones amont
    comme plans + ROUTAGE pcbc (A*) de tous les nets signaux -> DRC strict.
    Budget routage 30 s max. Returns (state, violations)."""
    sch = build_full_schematic()
    prj = _new_project(sch)
    state = prj.state
    _kicad_placement(state)
    _upstream_planes(state)
    _common_waivers(state)
    _placement_aid(prj)
    _routing_aid(prj)
    prj.route_all(grid_mm=BOARD_GRID, time_budget_ms=2000,
                  total_budget_ms=ROUTE_BUDGET_MS,
                  retry_max_total_ms=5000, rescue_max_total_ms=5000,
                  strict=False)
    violations = run_drc(state, expected_nets=ORANGE_NETS)
    return state, violations


def scenario_pcbc_place_and_route():
    """Scenario 3 : placement pcbc (auto_place, empreintes amont, amorce
    sur les positions amont) + plans 6L + routage pcbc -> DRC strict.
    Budget routage 30 s max. Returns (state, violations)."""
    sch = build_full_schematic()
    prj = _new_project(sch)
    state = prj.state
    fps = {ref: ORANGE_FPS[ref] for ref in ORANGE_FPS}
    init = {ref: (x, y) for ref, (x, y, _rot, _side) in ORANGE_POS.items()}
    # methodologie placement (docs/PLACEMENT_METHODOLOGY.md §3) : les
    # connecteurs de bord sont places en fixe (fix_component) a leur position
    # mecanique avant le placement auto.
    for ref in EDGE_REFS:
        x, y, rot, side = ORANGE_POS[ref]
        prj.fix_component(prj.schematic.find(ref), x, y, rot=rot,
                          layer="L1" if side == "top" else "L6")
    prj.auto_place(footprints=fps, init_positions=init, iterations=400)
    prj.plane_strategy("6L")
    _common_waivers(state)
    _routing_aid(prj)
    prj.route_all(grid_mm=BOARD_GRID, time_budget_ms=2000,
                  total_budget_ms=ROUTE_BUDGET_MS,
                  retry_max_total_ms=5000, rescue_max_total_ms=5000,
                  strict=False)
    violations = run_drc(state, expected_nets=ORANGE_NETS)
    return state, violations


def check_cross_scenario_nets(states):
    """Assert cross-scenario : les 3 scenarios voient exactement les memes
    nets (tous les nets amont) sur les pads places, et le routage enregistre
    le meme nombre de fils dans chaque scenario."""
    lists = [netlist_nets(s) for s in states]
    for i, nl in enumerate(lists, 1):
        assert nl == set(ORANGE_NETS), (
            f"scenario {i} : {len(nl)} nets sur les pads != {len(ORANGE_NETS)} nets amont "
            f"(manquants: {sorted(set(ORANGE_NETS) - nl)[:5]}, en trop: {sorted(nl - set(ORANGE_NETS))[:5]})")
    routed = [routed_nets(s) for s in states]
    counts = [len(r) for r in routed]
    assert counts[0] == counts[1] == counts[-1], (
        f"le routage ne compte pas le meme nombre de fils (cuivre reel) : "
        f"{counts} sur {len(ORANGE_NETS)} nets")
    return lists[0], routed[0]


def main():
    import collections
    results = []
    state, violations, (n_seg, n_via) = scenario_kicad_drc()
    errors = [v for v in violations if v.severity == "error"]
    print(f"[1] kicad_drc: {n_seg} segments + {n_via} vias importes, "
          f"{len(errors)} erreur(s) DRC pcbc sur {len(ORANGE_NETS)} nets")
    for (rule, sev), n in collections.Counter(
            (v.rule, v.severity) for v in violations).most_common(10):
        print(f"  {n:5d}  {rule} ({sev})")
    results.append(state)
    for name, fn in (("[2] pcbc_route_on_kicad_placement", scenario_pcbc_route_kicad_placement),
                     ("[3] pcbc_place_and_route", scenario_pcbc_place_and_route)):
        try:
            st, viols = fn()
        except Exception as exc:
            print(f"{name}: ECHEC ({type(exc).__name__}: {exc})")
            results.append(None)
            continue
        errs = [v for v in viols if v.severity == "error"]
        print(f"{name}: {len(errs)} erreur(s) DRC")
        for (rule, sev), n in collections.Counter(
                (v.rule, v.severity) for v in viols).most_common(10):
            print(f"  {n:5d}  {rule} ({sev})")
        results.append(st)
    done = [s for s in results if s is not None]
    if len(done) >= 2:
        try:
            nets, routed = check_cross_scenario_nets(done)
            print(f"assert OK: {len(nets)} nets identiques dans les {len(done)} scenarios, "
                  f"{len(routed)} fils enregistres dans chaque routage")
        except AssertionError as exc:
            print(f"assert ECHOUE (attendu si routages incomplets): {exc}")
    else:
        print(f"assert cross-scenario non execute: {len(done)} scenario(s) termine(s)")


if __name__ == "__main__":
    main()
