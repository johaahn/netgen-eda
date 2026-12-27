"""ESC 4-en-1 20x20 (1 canal modélisé) — réécriture fonctionnelle de
OpenDrone-hw/OpenESC-20x20 (carte 4in1-mini, ~30x30 mm, 6 couches cuivre).

Licence : ce fichier est une réécriture fonctionnelle du projet original
OpenDrone-hw/OpenESC-20x20, distribué sous CERN-OHL-S-2.0 :
https://github.com/OpenDrone-hw/OpenESC-20x20

Un canal ESC modélisé avec les composants réels du PCB amont :
- U10 : MCU AT32F421G8U7 (QFN-32)
- U11 : driver de grille NSG2065Q (24 pads)
- Q15,Q16,Q21..Q24 : 6 MOSFET DOY180N03T (PowerDI3333-8) : 3 phases haut/bas
- U1 : LDO TLV76733DRVR (+3V3)
- J1 : connecteur signal JST SH SM08B-SRSS-TB (8 pts)
- Pads d'alim +BATT / GND (pads cuivre du PCB amont)

Nets nommés d'après le schéma amont : +BATT, +12V, +3V3, GND, MotorA/B/C,
GHA/GLA..GHC/GLC (grilles), CURR (mesure de courant), PWM1..3.

ATTENTION COURANT : chaque net de puissance a un `current_a` (DRC -> largeur
de piste mini via IPC-2221, vias en parallèle) : +BATT 20 A, phases moteur
10 A, +12V 2 A, +3V3 0,5 A.

Placement/empreintes extraits du 4in1-mini.kicad_pcb amont
(voir openesc_upstream_layout.py).

Lancer depuis examples/ :  PYTHONPATH=.. python openesc_20x20.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from netgen_eda import new_schematic, Component, IO, IOType, board, write_netlist
from openesc_upstream_layout import ESC_FPS, ESC_POS, ESC_BOARD_W, ESC_BOARD_H


class AT32F421(Component):
    """MCU 32 bits (QFN-32) — broches simplifiées, numéros = pads du footprint."""
    ref_prefix = "U"

    def __init__(self):
        ios = [IO("VDD", IOType.POWER, number="9"), IO("VDDA", IOType.POWER, number="10"),
               IO("VSS", IOType.GROUND, number="8"), IO("NRST", IOType.INPUT, number="7"),
               IO("PWM1", IOType.INPUT, number="15"), IO("PWM2", IOType.INPUT, number="16"),
               IO("PWM3", IOType.INPUT, number="17"),
               IO("GH_A", IOType.OUTPUT, number="20"), IO("GL_A", IOType.OUTPUT, number="21"),
               IO("GH_B", IOType.OUTPUT, number="22"), IO("GL_B", IOType.OUTPUT, number="23"),
               IO("GH_C", IOType.OUTPUT, number="24"), IO("GL_C", IOType.OUTPUT, number="25"),
               IO("CURR", IOType.INPUT, number="11")]
        ios += [IO(f"P{n}", IOType.NC, number=str(n)) for n in range(1, 33)
                if str(n) not in {io.number for io in ios}]
        super().__init__(ios=ios, value="AT32F421G8U7",
                         footprint="ESC_QFN32_AT32F421", mpns=["AT32F421G8U7"])


class NSG2065Q(Component):
    """Driver de grille 3 canaux (24 pads) — broches simplifiées."""
    ref_prefix = "U"

    def __init__(self):
        names = ["IN1", "IN2", "IN3", "IN4", "IN5", "IN6",
                 "GH1", "GL1", "GH2", "GL2", "GH3", "GL3",
                 "VDD", "VCC", "GND", "BST1", "BST2", "BST3", "SW"]
        ios = [IO(n, IOType.NC, number=str(i + 1)) for i, n in enumerate(names)]
        super().__init__(ios=ios, value="NSG2065Q", footprint="ESC_QFN24_NSG2065", mpns=["NSG2065Q"])


class MOSFET_PowerDI(Component):
    """MOSFET DOY180N03T (PowerDI3333-8, 5 pads) : G=1, S=2..3, D=tab 4..5."""
    ref_prefix = "Q"

    def __init__(self):
        super().__init__(ios=[IO("G", IOType.INPUT, number="1"),
                              IO("S", IOType.PASSIVE, number="2"),
                              IO("D", IOType.POWER, number="4")],
                         value="DOY180N03T", footprint="ESC_PowerDI3333_DOY180N03T",
                         mpns=["DOY180N03T"])


class LDO_TLV76733(Component):
    ref_prefix = "U"

    def __init__(self):
        super().__init__(ios=[IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
                              IO("EN", IOType.INPUT, number="3"), IO("OUT", IOType.POWER, number="5"),
                              IO("NC1", IOType.NC, number="4"), IO("NC2", IOType.NC, number="6"),
                              IO("NC3", IOType.NC, number="7")],
                         value="TLV76733DRVR", footprint="ESC_SOT583_TLV76733", mpns=["TLV76733DRVR", "C2848334"])


class JST_SH_8P(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(ios=[IO("VBUS", IOType.POWER, number="1"), IO("PWM1", IOType.INPUT, number="2"),
                              IO("PWM2", IOType.INPUT, number="3"), IO("PWM3", IOType.INPUT, number="4"),
                              IO("CURR", IOType.OUTPUT, number="5"), IO("NC1", IOType.NC, number="6"),
                              IO("NC2", IOType.NC, number="7"), IO("GND", IOType.GROUND, number="8")],
                         value="JST SH SM08B-SRSS-TB", footprint="ESC_JST_SH_8P",
                         mpns=["SM08B-SRSS-TB"])


class PowerPad(Component):
    ref_prefix = "P"

    def __init__(self, name):
        super().__init__(ios=[IO("PAD", IOType.POWER, number="1")],
                         value=name, footprint=f"ESC_PAD_{name}")


sch = new_schematic("openesc_20x20")

# --- Nets (noms amont) ---
batt = sch.net("+BATT")      # 4S LiPo ~16.8 V, 20 A continu
v12 = sch.net("+12V")
v3v3 = sch.net("+3V3")
gnd = sch.net("GND")
motor_a = sch.net("MotorA"); motor_b = sch.net("MotorB"); motor_c = sch.net("MotorC")
gh_a = sch.net("GHA"); gl_a = sch.net("GLA")
gh_b = sch.net("GHB"); gl_b = sch.net("GLB")
gh_c = sch.net("GHC"); gl_c = sch.net("GLC")
pwm1 = sch.net("PWM1"); pwm2 = sch.net("PWM2"); pwm3 = sch.net("PWM3")
curr = sch.net("CURR")

# --- Un canal ESC ---
U10 = AT32F421()
U10.VDD = v3v3; U10.VDDA = v3v3; U10.VSS = gnd; U10.NRST = v3v3
U10.PWM1 = pwm1; U10.PWM2 = pwm2; U10.PWM3 = pwm3
U10.GH_A = gh_a; U10.GL_A = gl_a; U10.GH_B = gh_b; U10.GL_B = gl_b
U10.GH_C = gh_c; U10.GL_C = gl_c; U10.CURR = curr

U11 = NSG2065Q()
U11.VDD = v3v3; U11.VCC = v12; U11.GND = gnd
U11.IN1 = gh_a; U11.IN2 = gl_a; U11.IN3 = gh_b; U11.IN4 = gl_b; U11.IN5 = gh_c; U11.IN6 = gl_c
U11.GH1 = gh_a; U11.GL1 = gl_a; U11.GH2 = gh_b; U11.GL2 = gl_b; U11.GH3 = gh_c; U11.GL3 = gl_c

# 3 phases : haut (D=+BATT, S=phase) / bas (D=phase, S=GND)
Q_HA, Q_LA = MOSFET_PowerDI(), MOSFET_PowerDI()
Q_HA.D = batt; Q_HA.S = motor_a; Q_HA.G = gh_a
Q_LA.D = motor_a; Q_LA.S = gnd; Q_LA.G = gl_a
Q_HB, Q_LB = MOSFET_PowerDI(), MOSFET_PowerDI()
Q_HB.D = batt; Q_HB.S = motor_b; Q_HB.G = gh_b
Q_LB.D = motor_b; Q_LB.S = gnd; Q_LB.G = gl_b
Q_HC, Q_LC = MOSFET_PowerDI(), MOSFET_PowerDI()
Q_HC.D = batt; Q_HC.S = motor_c; Q_HC.G = gh_c
Q_LC.D = motor_c; Q_LC.S = gnd; Q_LC.G = gl_c

U1 = LDO_TLV76733()
U1.VIN = v12; U1.GND = gnd; U1.EN = batt; U1.OUT = v3v3

J1 = JST_SH_8P()
J1.VBUS = v12; J1.PWM1 = pwm1; J1.PWM2 = pwm2; J1.PWM3 = pwm3
J1.CURR = curr; J1.GND = gnd

PB = PowerPad("+BATT"); PB.PAD = batt
PG = PowerPad("GND"); PG.PAD = gnd

write_netlist("openesc_20x20.net")

# --- Carte : 6 couches comme l'amont ---
# Rails en plans ; courants -> largeur de piste (IPC-2221) et vias DRC
batt.pins[0].set_power(16.8, plan="BATT")
v12.pins[0].set_power(12.0, plan="12V")
v3v3.pins[0].set_power(3.3, plan="3V3")
gnd.pins[0].set_power(0.0, plan="main")

# départ propre : on ne recharge pas un état de run précédent
_board_json = "openesc_20x20_board.json"
if os.path.exists(_board_json):
    os.remove(_board_json)
ng = board("openesc_20x20_board.json", width_mm=ESC_BOARD_W, height_mm=ESC_BOARD_H,
           layers=6, grid_mm=0.0001,
           design_rules={"clearance_mm": 0.1, "trace_width_mm": 0.3})  # regles design amont (4in1-mini)
ng.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
ng.plane_strategy("6L")
# courants par net -> DRC largeur de piste / nombre de vias
ng.net_options(batt, voltage_v=16.8, current_a=20.0)    # +BATT : 20 A
for m in (motor_a, motor_b, motor_c):
    ng.net_options(m, voltage_v=16.8, current_a=10.0)    # phase moteur : 10 A
ng.net_options(v12, voltage_v=12.0, current_a=2.0)
ng.net_options(v3v3, voltage_v=3.3, current_a=0.5)
ng.net_options(gnd, voltage_v=0.0, current_a=20.0)

# --- Placement : LAYOUT = "upstream" (défaut) ou "auto" ---
# upstream : positions/empreintes réelles du PCB amont ; auto : J1 en bord + auto_place
LAYOUT = os.environ.get("LAYOUT", "upstream")
_var = {"U10": U10, "U11": U11, "U1": U1, "J1": J1,
        "Q21": Q_HA, "Q22": Q_LA, "Q23": Q_HB, "Q24": Q_LB, "Q15": Q_HC, "Q16": Q_LC}
if LAYOUT == "auto":
    ng.preplace_edge(J1, near=(ESC_BOARD_W / 2, 1), footprint=ESC_FPS["J1"])
    ng.place(U10, ESC_BOARD_W * 0.55, ESC_BOARD_H * 0.45, footprint=ESC_FPS["U10"])
    ng.place(U11, ESC_BOARD_W * 0.35, ESC_BOARD_H * 0.45, footprint=ESC_FPS["U11"])
    ng.place(U1, ESC_BOARD_W * 0.5, ESC_BOARD_H * 0.75, footprint=ESC_FPS["U1"])
    ng.auto_place()
else:
    for _v, _c in _var.items():
        _x, _y, _r, _l = ESC_POS[_v]
        ng.place(_c, _x, _y, rot=_r, layer=_l, footprint=ESC_FPS[_v],
                 on_edge=(_v == "J1"))  # connecteur de bord : peut dépasser du contour
print("Placement:", LAYOUT)
# pads d'alim aux coins (positions approx. du PCB amont)
ng.place(PB, ESC_BOARD_W - 2.0, ESC_BOARD_H - 2.0,
         footprint={"w_mm": 4.0, "h_mm": 4.0, "pads": [{"number": "1", "x": 0, "y": 0, "size_mm": 3.0}]})
ng.place(PG, 2.0, ESC_BOARD_H - 2.0,
         footprint={"w_mm": 4.0, "h_mm": 4.0, "pads": [{"number": "1", "x": 0, "y": 0, "size_mm": 3.0}]})

# ---------- Routage ----------
ng.route_all(grid_mm=0.1)
_viol = [v for v in ng.check() if v.severity == "error"]
for v in _viol[:10]:
    print("DRC:", v.rule, v.message[:100])
print(f"Routage effectué : {len(_viol)} erreur(s) DRC")
print("OK: netlist + routage générés")
