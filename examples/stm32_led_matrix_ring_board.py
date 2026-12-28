"""Matrice LED 8x8 (WS2812B, 64 LEDs) on PCB in anneau end + connector USB-C in edge.

Variante of stm32_led_matrix_board.py : the board is a anneau (outline circulaire
external R=78 mm, hole central r=30 mm -> bande of 44 mm), the 64 LEDs are placed
by auto_place — the DOUT->DIN chain is detected automatically and seeded ordered
along the perimeter of the ring (see placement._chain_init_positions) — and the
connector USB-C is placed in edge of board via `preplace_edge(J1, t=0.0)` (locked,
exempted of DRC board_outline).

`preplace_edge` is generic : he marche on all shape of outline (rectangle,
polygon, anneau) and also on a internal cutout (`cutout=i`).

Run from examples/ :  PYTHONPATH=.. python stm32_led_matrix_ring_board.py
Or by stages (DRC bloquant at chaque stade) :
  PYTHONPATH=.. python -m pcbc stm32_led_matrix_ring_board.py --stage placement
"""

import math
import os

import pcbc as ng
from pcbc import new_schematic, write_netlist, design, placement, routing

from userlib.esd import TVS_2CH
from userlib.leds import WS2812B
from userlib.mcu import STM32L053
from userlib.regulator import LDO_3V3
from userlib.usb import USBC
from userlib.usb_uart import FT232

KICAD_SYMBOLS = os.environ.get("KICAD_SYMBOLS_DIR", "kicad-symbols")
KICAD_FP = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")

C, R_OUT, R_IN = 80.0, 78.0, 30.0  # center, rayons external/internal (bande 44 mm)
GRID_MM = 0.1  # grille common : the grid of routing aligns on the not minimum

sch = None
J1 = Rcc = U1 = U2 = U3 = D3 = None
IC_CAPS = {}
LEDS = []
LED_CAPS = {}


def get_passive(kind, **kw):
    """Component passif from kcadlib (Device.kicad_sym) if dispo, otherwise userlib."""
    sym = os.path.join(KICAD_SYMBOLS, "Device.kicad_sym")
    if os.path.isfile(sym):
        from pcbc.board import kcadlib
        lib = kcadlib(sym, footprints_root=KICAD_FP)
        return lib.get("R" if kind == "R" else "C", **kw)
    from userlib.parts import Capacitor0603, Resistor0603_5k1
    if kind == "R":
        return Resistor0603_5k1(**kw)
    return Capacitor0603(**kw)


@design
def ring_design():
    """Schematic + netlist (identique to the board rectangulaire)."""
    global sch, J1, Rcc, U1, U2, U3, D3, LEDS, LED_CAPS, IC_CAPS
    sch = new_schematic("stm32_led_matrix_ring_8x8")

    # rails nommés explicitement (sinon the nom of the net = première pin connectée,
    # ex. "C6.pin1" au lieu of "VBUS")
    vbus = sch.net("VBUS")
    gnd = sch.net("GND")
    v3v3 = sch.net("V3V3")

    J1 = USBC()
    J1.VBUS = vbus
    J1.GND = gnd
    J1.VBUS.set_power(5.0, current_limit=3000, plan="vbus")
    J1.GND.set_power(0.0, plan="hand")

    Rcc = get_passive("R", value="5k1")
    Rcc.pin1 = J1.CC
    Rcc.pin2 = J1.GND

    U2 = LDO_3V3()
    _c = {c.designator for c in sch.components if c.designator and c.designator[0] == "C"}
    LDO_3V3.decoupling_alimentation(U2)
    IC_CAPS[U2] = {c for c in sch.components
                   if c.designator and c.designator[0] == "C" and c.designator not in _c}
    U2.VIN = J1.VBUS
    U2.GND = J1.GND
    U2.VOUT = v3v3
    U2.VOUT.set_power(3.3, current_limit=200, plan="v3v3")

    U1 = STM32L053()
    _c = {c.designator for c in sch.components if c.designator and c.designator[0] == "C"}
    STM32L053.decoupling_alimentation(U1)
    IC_CAPS[U1] = {c for c in sch.components
                   if c.designator and c.designator[0] == "C" and c.designator not in _c}
    U1.VDD = U2.VOUT
    U1.VSS = J1.GND
    U1.VDD2 = U2.VOUT
    U1.VSS2 = J1.GND
    U1.VBAT = U2.VOUT
    U1.NRST = U2.VOUT

    U3 = FT232()
    _c = {c.designator for c in sch.components if c.designator and c.designator[0] == "C"}
    FT232.decoupling_alimentation(U3)
    IC_CAPS[U3] = {c for c in sch.components
                   if c.designator and c.designator[0] == "C" and c.designator not in _c}
    U3.VCC = J1.VBUS
    U3.VCCIO = U2.VOUT
    # FT232 en LDO interne : V3V3OUT est relie a VCCIO (sinon la capa de
    # decoupling de V3V3OUT formerait un net flottant parasite)
    U3.V3V3OUT = U3.VCCIO
    U3.GND = J1.GND
    U3.AGND = J1.GND
    U3.TEST = J1.GND

    D3 = TVS_2CH()
    J1.DP = U3.USBDP
    J1.DM = U3.USBDM
    J1.DP = D3.IO1
    J1.DM = D3.IO2
    D3.GND = J1.GND

    U3.TXD = U1.USART2_RX
    U3.RXD = U1.USART2_TX

    WS2812B.ref_prefix = "LED"
    LEDS = [WS2812B() for _ in range(64)]
    LEDS[0].DIN = U1.PA0
    for i in range(63):
        LEDS[i].DOUT = LEDS[i + 1].DIN
    LEDS[-1].DOUT = "LED_OUT"
    LED_CAPS = {}
    for led in LEDS:
        led.VDD = J1.VBUS
        led.GND = J1.GND
        c = get_passive("C", value="100n", tol="10%", vrating="16V")
        c.pin1 = led.VDD
        c.pin2 = led.GND
        LED_CAPS[id(led)] = c

    write_netlist("stm32_led_matrix_ring_8x8.net")


def _fp_with_pads(c, w, h):
    """Footprint with nets of pins, pads ramenés dans la box w×h.

    The not (pitch) is snapped on the grille common (multiple of 2*GRID_MM) and
    is jamais inférieur au halo d'un pad voisin (size/2 + clearance + trace/2)
    : sinon the halo of the pad voisin bloque toute cellule autour du pad et the
    A* ne peut plus s'échapper (no path). Si besoin the box is widened (w) pour
    garder ce pas min. Au-delà de 8 pads, répartition sur 2 lignes (like a
    vrai package QFP/SSOP) pour ne pas allonger démesurément the composant."""
    from pcbc.board.project import default_footprint_for
    from pcbc.board.drc import board_rules
    fp = dict(default_footprint_for(c))
    pads = fp.get("pads", [])
    n = len(pads) or 1
    size = max((float(p.get("size_mm") or 1.0) for p in pads), default=1.0)
    rules = board_rules(ng.current_board().state.data["board"])
    halo = size / 2 + float(rules.get("clearance_mm", 0.2)) + float(rules.get("trace_width_mm", 0.2)) / 2
    min_pitch = math.ceil((halo + 2 * GRID_MM) / (2 * GRID_MM)) * 2 * GRID_MM
    two_rows = n > 8
    per_row = (n + 1) // 2 if two_rows else n
    pitch = (w - 1.2) / max(per_row - 1, 1)
    snapped = max(min_pitch, math.ceil(pitch / (2 * GRID_MM)) * (2 * GRID_MM))
    w = 1.2 + snapped * max(per_row - 1, 1)
    fp["w_mm"], fp["h_mm"] = w, h
    for k, pad in enumerate(pads):
        if two_rows:
            pad["x"] = (k // 2 - (per_row - 1) / 2) * snapped
            pad["y"] = snapped if k % 2 == 0 else -snapped
        else:
            pad["x"] = (k - (n - 1) / 2) * snapped
            pad["y"] = 0.0
    return fp


@placement
def ring_placement():
    """Board anneau (outline circulaire + hole central), connector USB-C in edge,
    auto_place (chaîne LED seedée on the perimeter), plans 4L en secteurs, vias."""
    from pcbc.board.project import default_footprint_for
    ring_outline = [
        [C + R_OUT, C],
        {"arc": {"to": [C - R_OUT, C], "center": [C, C], "clockwise": True}},
        {"arc": {"to": [C + R_OUT, C], "center": [C, C], "clockwise": True}},
    ]
    inner_hole = [[C + R_IN * math.cos(2 * math.pi * k / 72), C + R_IN * math.sin(2 * math.pi * k / 72)]
                  for k in range(72)]

    ng.board("stm32_led_matrix_ring_board.json", width_mm=2 * C, height_mm=2 * C,
             layers=4, outline=ring_outline, auto_planes_from_schematic=False)
    ng.add_cutout(inner_hole)

    # connector USB-C in edge of board (edge external, t=0 -> point (C+R_OUT, C)) :
    # locked, marked on_edge. offset_mm=-14 : package entered in the anneau for that
    # all pads remain in the zone routable and clear of the LEDs seedées at t~0.
    ng.preplace_edge(J1, t=0.0, offset_mm=-14.0)

    # Footprints : on garde pads of fallback "pads in row" (for routing)
    # and on corrige juste the box englobante (the fallback serait too gros,
    # ex. LQFP-32 -> 70x4 mm).
    fps = {}
    for c in sch.components:
        ref = c.designator
        if ref in {led.designator for led in LEDS}:
            fps[c] = _fp_with_pads(c, 5.0, 5.0)     # WS2812B 5050
        elif ref.startswith("C"):
            fps[c] = _fp_with_pads(c, 2.0, 1.6)     # 0603
        elif ref.startswith("R"):
            fps[c] = _fp_with_pads(c, 2.0, 1.0)     # 0603
        elif ref == U1.designator:                   # STM32 (designator selon ordre de création)
            fps[c] = _fp_with_pads(c, 7.0, 7.0)     # LQFP-48 7x7
        elif ref == U2.designator:                   # LDO
            fps[c] = _fp_with_pads(c, 3.0, 3.0)     # SOT-23-5
        elif ref == U3.designator:                   # FT232
            fps[c] = _fp_with_pads(c, 6.0, 5.0)     # SSOP-28
        elif ref == D3.designator:                   # TVS 2 canaux
            fps[c] = _fp_with_pads(c, 3.0, 2.0)     # SOT-23-6
        else:
            fps[c] = dict(default_footprint_for(c))
    # rules `near` : each capa of decoupling near of its LED, the front USB (J1/D3/U3)
    # near of STM32, the LDO near of connector of alim
    for led in LEDS:
        ng.near(LED_CAPS[id(led)], led, max_mm=8.0)
    ng.near(J1, U3, max_mm=15.0)
    ng.near(J1, D3, max_mm=22.0)
    ng.near(U1, U3, max_mm=15.0)
    ng.near(J1, U2, max_mm=22.0)
    # capas of decoupling of each IC near of their IC : elles restent dans la
    # zone du rail (secteur de plan) -> pas de long dogbone de stitching
    for ic in (U1, U2, U3):
        for cap in IC_CAPS.get(ic, ()):
            ng.near(cap, ic, max_mm=12.0)

    # LEDs placed by auto_place : the DOUT->DIN chain is detected automatically and
    # seeded ordered along the perimeter of the ring (see _chain_init_positions), so
    # each LED lands next to its neighbor in the chain.
    ng.auto_place(iterations=800, footprints=fps)  # DRC of placement bloquant en sortie

    # 4 layers : L1/L4 = signaux, L2 = plan GND pleine board, L3 = rails of alim
    # découpés en secteurs angulaires selon the placement (VBUS vs 3V3).
    ng.plane_strategy("4L")

    # vias of stitching pads d'alim -> plans : faits par route_all (skip_plane_nets)
    # via _stitch_plane_pads, au point du plan le plus proche du pad.

    # rendu PNG de l'état après placement (inspection visuelle, même sans routage)
    ng.render_png("ring_placement.png", scale=10.0)


@routing
def ring_routing():
    """Routing (budget global ~30 s) + DRC bloquant + Gerber."""
    import time as _t
    from pcbc.board.router import ROUTE_STATS
    _t0 = _t.time()
    # GOLDEN RULE : the grid of routing remains GRID_MM (alignment pads/not minimum).
    # route_all trie the nets by HPWL croissant : the courts maillons of the chaîne
    # LED (DOUT->DIN) are routed first, then the rest. Budget global ~30 s : au-delà,
    # il y a un problème. DRC bloquant en sortie (strict=True par défaut).
    # escape fan-out du connecteur (pads J1 au pas de 2 mm) avant le batch
    # CC (R1.pin1) entre les pads VBUS et DP de J1 : on le route AVANT la paire
    # USB pour qu'il prenne son corridor avant J1.DM/DP
    ng.priority(ng.current_schematic().find("R1.pin1"))
    # paire USB routée ensemble (P d'abord, M voit les traces de P : pas de croisement)
    ng.diff_pair(J1.DP, J1.DM, spacing_mm=0.3)
    try:
        ng.route_all(grid_mm=0.1, time_budget_ms=1500, total_budget_ms=30000, retry_max_total_ms=5000,
                     rescue_max_total_ms=0)
    finally:
        # rendu PNG même si le routage échoue : ratsnest des nets non routés +
        # surbrillance des nets en erreur DRC
        from pcbc.board.drc import run_drc
        _err_nets = {v.net for v in run_drc(ng.current_board().state)
                     if v.severity == "error" and v.net}
        ng.render_png("ring_routing.png", scale=10.0, ratsnest=True,
                      highlight_nets=_err_nets)
    print("route_all: %.1fs, calls A*: %d, echecs: %d, ms A* total: %.1fs" % (
        _t.time() - _t0, ROUTE_STATS["calls"], ROUTE_STATS["failures"], ROUTE_STATS["ms_total"] / 1000))
    for _n, _ms in sorted(ROUTE_STATS["per_net_ms"].items(), key=lambda kv: -kv[1])[:8]:
        print("  %8.1f ms  %s" % (_ms, _n))

    violations = ng.check()
    errors = [v for v in violations if v.severity == "error"]
    for v in violations[:10]:
        print("DRC:", v.severity, v.rule, v.net, v.message[:80])
    print(f"DRC: {len(errors)} error(s), {len(violations) - len(errors)} warning(s)")
    if not errors:
        ng.checkpoint("routed_v1")
        ng.gerber("gerber_led_ring/")
        ng.save()
        print("OK: netlist + gerber generated")
