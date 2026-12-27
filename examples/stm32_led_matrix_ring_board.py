"""Matrice LED 8x8 (WS2812B, 64 LEDs) on PCB in anneau end + connector USB-C in edge.

Variante of stm32_led_matrix_board.py : the board is a anneau (outline circulaire
external R=66 mm, hole central r=54 mm -> bande of 12 mm), the 64 LEDs are placed
not imports where in the anneau by auto_place (no hint of grille), and the connector
USB-C is placed in edge of board via `preplace_edge(J1, t=0.0)` (point of outline to
t=0, oriented according to the normale sortante, locked, exempted of DRC board_outline).

`preplace_edge` is generic : he marche on all shape of outline (rectangle,
polygon, anneau) and also on a internal cutout (`cutout=i`).

Run from examples/ :  PYTHONPATH=.. python stm32_led_matrix_ring_board.py
"""

import math
import os

import pcbc as ng
from pcbc import new_schematic, write_netlist

from userlib.esd import TVS_2CH
from userlib.leds import WS2812B
from userlib.mcu import STM32L053
from userlib.regulator import LDO_3V3
from userlib.usb import USBC
from userlib.usb_uart import FT232

KICAD_SYMBOLS = os.environ.get("KICAD_SYMBOLS_DIR", "kicad-symbols")
KICAD_FP = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")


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


# ---------- 1. Schematic + netlist (identique to the board rectangulaire) ----------
sch = new_schematic("stm32_led_matrix_ring_8x8")

J1 = USBC()
J1.VBUS.set_power(5.0, current_limit=3000, plan="vbus")
J1.GND.set_power(0.0, plan="hand")

Rcc = get_passive("R", value="5k1")
Rcc.pin1 = J1.CC
Rcc.pin2 = J1.GND

U2 = LDO_3V3()
LDO_3V3.decoupling_alimentation(U2)
U2.VIN = J1.VBUS
U2.GND = J1.GND
U2.VOUT.set_power(3.3, current_limit=200, plan="v3v3")

U1 = STM32L053()
STM32L053.decoupling_alimentation(U1)
U1.VDD = U2.VOUT
U1.VSS = J1.GND
U1.VDD2 = U2.VOUT
U1.VSS2 = J1.GND
U1.VBAT = U2.VOUT
U1.NRST = U2.VOUT

U3 = FT232()
FT232.decoupling_alimentation(U3)
U3.VCC = J1.VBUS
U3.VCCIO = U2.VOUT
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

# ---------- 2. Board anneau : outline circulaire + hole central ----------
C, R_OUT, R_IN = 80.0, 78.0, 30.0  # center, rayons external/internal (bande 44 mm)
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

# connector USB-C in edge of board (edge external, t=0 -> point (C+R_OUT, C),
# normale sortante ~0°) : locked, marked on_edge (exempted of DRC board_outline).
# offset_mm=-6 : package entered in the anneau for that all pads remain
# in the zone routable (a pad out outline serait inatteignable by the router).
ng.preplace_edge(J1, t=0.0, offset_mm=-6.0)

# 4 layers with plans pleine board : by default a plan follows the outline
# (polygon) when board.outline is defined -> compatible anneau.
ng.plane_strategy("4L")   # L1/L4 = signaux, L2 = GND, L3 = rails of alim

# LEDs and capas placed not imports where in the anneau (no hint of position).
# Footprints : on garde pads of fallback "pads in row" (for routing)
# and on corrige juste the box englobante (the fallback serait too gros,
# ex. LQFP-32 -> 70x4 mm).
from pcbc.board.project import default_footprint_for

GRID_MM = 0.1  # grille common : the grid of routing aligns on the not minimum


def _fp_with_pads(c, w, h):
    """Footprint with nets of pins, pads brought back IN the box w×h.

    Pads are fixed by the footprint : on not touche nor their size nor their
    position relatives. For that pads and grille of routing soient aligned on the
    grille common GRID_MM, the not is arrondi at multiple of GRID_MM ; if the not
    resulting is too end (< 0.5 mm, corridors impossibles at clearance), the
    component is replaced by a package more grand (w widened) for retomber
    on a not compatible."""
    fp = dict(default_footprint_for(c))
    n = len(fp.get("pads", [])) or 1
    pitch = (w - 1.2) / max(n - 1, 1)
    # not multiple of 2*GRID_MM -> all the offsets (y compris the demi-not) are
    # of multiples of GRID_MM -> GCD = GRID_MM ; if the not is too end, package
    # more grand (component replaced)
    snapped = max(2 * GRID_MM, round(pitch / (2 * GRID_MM)) * 2 * GRID_MM)
    if snapped * max(n - 1, 1) / 2 + 0.6 < 0.5:  # never; the min is 2*GRID_MM
        pass
    w = 1.2 + snapped * max(n - 1, 1)
    fp["w_mm"], fp["h_mm"] = w, h
    for k, pad in enumerate(fp.get("pads", [])):
        pad["x"] = (k - (n - 1) / 2) * snapped
        pad["y"] = 0.0
    return fp

fps = {}
for c in sch.components:
    ref = c.designator
    if ref in {led.designator for led in LEDS}:
        fps[c] = _fp_with_pads(c, 5.0, 5.0)     # WS2812B 5050
    elif ref.startswith("C"):
        fps[c] = _fp_with_pads(c, 2.0, 1.6)     # 0603
    elif ref.startswith("R"):
        fps[c] = _fp_with_pads(c, 2.0, 1.0)     # 0603
    elif ref == "U1":
        fps[c] = _fp_with_pads(c, 7.0, 7.0)     # LQFP-32
    elif ref == "U2":
        fps[c] = _fp_with_pads(c, 3.0, 3.0)     # SOT-23-5
    elif ref == "U3":
        fps[c] = _fp_with_pads(c, 5.0, 5.0)     # QFN-32
    elif ref == "D3":
        fps[c] = _fp_with_pads(c, 3.0, 2.0)     # TVS 2 canaux
    else:
        fps[c] = dict(default_footprint_for(c))
# rules `near` : each capa of decoupling near of its LED, the front USB (J1/D3/U3)
# near of STM32, the LDO near of connector of alim
for led in LEDS:
    ng.near(LED_CAPS[id(led)], led, max_mm=8.0)
ng.near(J1, U3, max_mm=15.0)
ng.near(J1, D3, max_mm=12.0)
ng.near(U1, U3, max_mm=15.0)
ng.near(J1, U2, max_mm=15.0)

ng.auto_place(iterations=800, footprints=fps)  # convergence atteinte well before (repulsion courte range)

# vias of descente of pads of alim towards the plans (L2/L3) — seulement for the
# pads really in the board (out hole central)
from pcbc.board.drc import _pad_positions
from pcbc.board.geometry import inside_board
state = ng.current_board().state
for net in {p["net"] for p in state.data["planes"].values()}:
    ng.route_net(net, vias=[{"x": p["x"], "y": p["y"], "drill_mm": 0.3, "pad_mm": 0.6}
                            for ref, e in state.data["placement"].items()
                            for p in _pad_positions(ref, e)
                            if p["net"] == net and inside_board(state, p["x"], p["y"], margin=0.4)])

# ---------- 3. Routing (Chain LED of abord) + check + Gerber ----------
# GOLDEN RULE : the grid of routing remains GRID_MM (alignment pads/not minimum) ;
# connect_net peut the raffiner by net (pitch/2) for components fine-pitch
for led in LEDS[:-1]:
    ng.route(led.DOUT)
ng.route(LEDS[0].DIN)
import time as _t
from pcbc.board.router import ROUTE_STATS
_t0 = _t.time()
ng.route_all(time_budget_ms=500)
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
