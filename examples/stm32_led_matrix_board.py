"""Matrice LED 8x8 (WS2812B) pilotée par STM32 : composants génériques depuis la
librairie KiCad via kcadlib (quand dispo), schéma -> netlist -> carte (placement auto,
plans, routage auto) -> DRC -> Gerber.

Librairies KiCad : clone partiel (sparse) suffisant, ex. :
    git clone --depth 1 --filter=blob:none --sparse https://github.com/KiCad/kicad-symbols.git
    cd kicad-symbols && git sparse-checkout set Device.kicad_sym
    git clone --depth 1 --filter=blob:none --sparse https://github.com/KiCad/kicad-footprints.git
    cd kicad-footprints && git sparse-checkout set Resistor_SMD.pretty Capacitor_SMD.pretty
    export KICAD_SYMBOLS_DIR=$PWD/../kicad-symbols KICAD_FOOTPRINTS_DIR=$PWD/../kicad-footprints
Sans les libs : fallback userlib + empreintes de secours depuis les broches.

Lancer depuis examples/ :  PYTHONPATH=.. python stm32_led_matrix_board.py
"""

import os

import netgen_eda as ng
from netgen_eda import new_schematic, write_netlist

from userlib.esd import TVS_2CH
from userlib.leds import WS2812B
from userlib.mcu import STM32L053
from userlib.regulator import LDO_3V3
from userlib.usb import USBC
from userlib.usb_uart import FT232

KICAD_SYMBOLS = os.environ.get("KICAD_SYMBOLS_DIR", "kicad-symbols")
KICAD_FP = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")


def get_passive(kind, **kw):
    """Composant passif depuis kcadlib (Device.kicad_sym) si dispo, sinon userlib."""
    sym = os.path.join(KICAD_SYMBOLS, "Device.kicad_sym")
    if os.path.isfile(sym):
        from netgen_eda.board import kcadlib
        lib = kcadlib(sym, footprints_root=KICAD_FP)
        return lib.get("R" if kind == "R" else "C", **kw)
    from userlib.parts import Capacitor0603, Resistor0603_5k1
    if kind == "R":
        return Resistor0603_5k1(**kw)
    return Capacitor0603(**kw)


# ---------- 1. Schéma + netlist ----------
sch = new_schematic("stm32_led_matrix_8x8")

J1 = USBC()
J1.VBUS.set_power(5.0, current_limit=3000)
J1.GND.set_power(0.0, plan="main")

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

write_netlist("stm32_led_matrix_8x8.net")

# ---------- 2. Carte du contexte courant ----------
ng.board("stm32_led_matrix_board.json", width_mm=160, height_mm=130, auto_planes_from_schematic=False)

ng.preplace(J1, x=6, y=60, angle=90)   # empreinte auto depuis la librairie KiCad
ng.plane_strategy("4L")   # L1/L4 = signaux, L2 = GND, L3 = rails d'alim (VBUS, V3V3)

# matrice 8x8 en grille (hint de placement) ; capas juste à côté de leur LED
hints = {}
for i, led in enumerate(LEDS):
    row, col = i // 8, i % 8
    # serpentin : rangées impaires tournées à 180° pour rapprocher DOUT -> DIN
    x, y = 15 + (col if row % 2 == 0 else 7 - col) * 15, 15 + row * 15
    hints[led] = (x, y, 180 if row % 2 == 1 else 0)
    cap = LED_CAPS.get(id(led))
    if cap is not None:
        hints[cap] = (x + 7, y)
# le reste (MCU, LDO, FT232, TVS, Rcc + leurs capas) sur la bande droite
others = [c for c in sch.components if c not in hints]
for k, c in enumerate(others):
    hints[c] = (135, 8 + k * 9)
ng.auto_place(iterations=300, init_positions=hints)

# vias de descente des pads d'alim vers les plans
from netgen_eda.board.drc import _pad_positions
state = ng.current_board().state
for net in {p["net"] for p in state.data["planes"].values()}:
    ng.route_net(net, vias=[{"x": p["x"], "y": p["y"], "drill_mm": 0.3, "pad_mm": 0.6}
                            for ref, e in state.data["placement"].items()
                            for p in _pad_positions(ref, e) if p["net"] == net])

# ---------- 3. Routage (chaîne LED d'abord) + vérif + Gerber ----------
for led in LEDS[:-1]:
    ng.route(led.DOUT, grid_mm=0.5)
ng.route(LEDS[0].DIN, grid_mm=0.5)
import time as _t
from netgen_eda.board.router import ROUTE_STATS
_t0 = _t.time()
ng.route_all(grid_mm=0.5, time_budget_ms=500)
print("route_all: %.1fs, appels A*: %d, echecs: %d, ms A* total: %.1fs" % (
    _t.time() - _t0, ROUTE_STATS["calls"], ROUTE_STATS["failures"], ROUTE_STATS["ms_total"] / 1000))
for _n, _ms in sorted(ROUTE_STATS["per_net_ms"].items(), key=lambda kv: -kv[1])[:8]:
    print("  %8.1f ms  %s" % (_ms, _n))

violations = ng.check()
errors = [v for v in violations if v.severity == "error"]
for v in violations[:10]:
    print("DRC:", v.severity, v.rule, v.net, v.message[:80])
print(f"DRC: {len(errors)} erreur(s), {len(violations) - len(errors)} warning(s)")
if not errors:
    ng.checkpoint("routed_v1")
    ng.gerber("gerber_led_matrix/")
    ng.save()
    print("OK: netlist + gerber générés")
