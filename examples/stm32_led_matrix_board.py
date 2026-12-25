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

LEDS = [WS2812B() for _ in range(64)]
LEDS[0].DIN = U1.PA0
for i in range(63):
    LEDS[i].DOUT = LEDS[i + 1].DIN
LEDS[-1].DOUT = "LED_OUT"
for led in LEDS:
    led.VDD = J1.VBUS
    led.GND = J1.GND
    c = get_passive("C", value="100n", tol="10%", vrating="16V")
    c.pin1 = led.VDD
    c.pin2 = led.GND

write_netlist("stm32_led_matrix_8x8.net")

# ---------- 2. Carte du contexte courant ----------
ng.board("stm32_led_matrix_board.json", width_mm=120, height_mm=120)

ng.preplace(J1, x=6, y=60, angle=90)   # empreinte auto depuis la librairie KiCad
ng.net_options(J1.GND, plane="AGND", layer="bottom")
ng.net_options(U2.VOUT, plane="V3V3", layer="bottom")

ng.auto_place(iterations=300)          # empreintes auto (librairie ou secours)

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
ng.route_all(grid_mm=0.5)

violations = ng.check()
for v in violations[:20]:
    print("DRC:", v.rule, v.net, v.message[:80])
print(f"DRC: {len(violations)} violation(s)")
if not violations:
    ng.checkpoint("routed_v1")
    ng.gerber("gerber_led_matrix/")
    ng.save()
    print("OK: netlist + gerber générés")
