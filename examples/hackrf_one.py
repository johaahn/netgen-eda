"""HackRF One (sous-ensemble) — réécriture fonctionnelle de
greatscottgadgets/hackrf (carte SDR 10 MHz - 6 GHz, 120 x 75 mm, 4 couches).

Licence : ce fichier est une réécriture fonctionnelle du projet original
greatscottgadgets/hackrf, distribué sous GPL-2.0 :
https://github.com/greatscottgadgets/hackrf

Sous-ensemble modélisé avec les composants réels du PCB amont :
- U23 : MCU LPC4320FBD144 (LQFP-144)
- U17 : transceiver MAX2837 (QFN-48) + horloge X1 (MAIN_XTAL)
- U18 : ADC/DAC MAX5864 (QFN-48), bus DA0..DA7 vers le MCU
- U4  : mixer RFFC5072 (QFN-32), LO depuis XCVR_CLKOUT
- U1  : switch RF SKY13453 (antenne RX/TX)
- U13 : LNA MGA-81563 (voie RX)
- U21 : buck TPS62410 (VBUS -> 3V3)
- J1  : USB micro-B (VBUS, DP, DM)
- X2  : quartz MCU (MCU_XTAL)

Nets nommés d'après le schéma amont : VBUS, 3V3, GND, DP, DM, SPIFI_SCK/
SPIFI_COPI/SPIFI_CIPO/SPIFI_CS, XCVR_EN, RXENABLE, TXENABLE,
XCVR_CLKOUT (MCU_CLK + LO mixer), I2C1_SDA/SCL, CLKIN/CLKOUT, DA0..DA7, RX_IF/TX_IF, RXBB*/TXBB* (I/Q),
RX_AMP_IN/OUT, TX_AMP_OUT, !ANT_BIAS, !RX_AMP_PWR, CLKIN.

ATTENTION COURANT : chaque net de puissance a un `current_a` (DRC -> largeur
de piste mini via règles usuelles inspirées d'IPC-2221, vias en parallèle) :
VBUS 0,5 A, 3V3 1 A, GND 2 A, voie RF 0,2 A.

Placement/empreintes extraits du hackrf-one.kicad_pcb amont
(voir hackrf_upstream_layout.py).

Lancer depuis examples/ :  PYTHONPATH=.. python hackrf_one.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from netgen_eda import new_schematic, Component, IO, IOType, board, write_netlist
from hackrf_upstream_layout import HACKRF_FPS, HACKRF_POS

BOARD_W, BOARD_H = 120.0, 75.0  # contour amont 60..180 x 100..175 mm


def _nc(used, numbers):
    """Broches NC pour tous les pads du footprint non utilisés."""
    return [IO(f"NC{n}", IOType.NC, number=str(n))
            for n in numbers if str(n) not in {str(u) for u in used}]


class LPC4320(Component):
    """MCU LPC4320FBD144 (LQFP-144) — numéros = pads du footprint."""
    ref_prefix = "U"

    def __init__(self):
        used = ["1", "2", "3", "4", "10", "11", "12", "13", "20", "21", "22",
                "30", "31", "32", "40", "41", "60"] + [str(50 + i) for i in range(8)]
        ios = [IO("VDD", IOType.POWER, number="1"), IO("VDD2", IOType.POWER, number="2"),
               IO("VSS", IOType.GROUND, number="3"), IO("VSS2", IOType.GROUND, number="4"),
               IO("SPIFI_SCK", IOType.INPUT, number="10"),
               IO("SPIFI_COPI", IOType.OUTPUT, number="11"),
               IO("SPIFI_CIPO", IOType.INPUT, number="12"),
               IO("SPIFI_CS", IOType.OUTPUT, number="13"),
               IO("XCVR_EN", IOType.OUTPUT, number="20"),
               IO("RXENABLE", IOType.OUTPUT, number="21"),
               IO("TXENABLE", IOType.OUTPUT, number="22"),
               IO("XTAL1", IOType.PASSIVE, number="30"), IO("XTAL2", IOType.PASSIVE, number="31"),
               IO("MCU_CLK", IOType.INPUT, number="32"),
               IO("I2C1_SDA", IOType.PASSIVE, number="40"), IO("I2C1_SCL", IOType.PASSIVE, number="41"),
               IO("RESET", IOType.INPUT, number="60")]
        ios += [IO(f"DA{i}", IOType.PASSIVE, number=str(50 + i)) for i in range(8)]
        ios += _nc(used, range(1, 145))
        super().__init__(ios=ios, value="LPC4320FBD144", footprint="HACKRF_LQFP144_LPC4320",
                         mpns=["LPC4320FBD144"])


class MAX2837(Component):
    """Transceiver RF MAX2837 (QFN-48)."""
    ref_prefix = "U"

    def __init__(self):
        used = ["1", "2", "5", "6", "7", "10", "11", "12", "13", "20", "21",
                "30", "31"] + [str(40 + i) for i in range(8)]
        ios = [IO("VDD", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
               IO("XCVR_EN", IOType.INPUT, number="5"),
               IO("RXENABLE", IOType.INPUT, number="6"), IO("TXENABLE", IOType.INPUT, number="7"),
               IO("SPIFI_SCK", IOType.INPUT, number="10"),
               IO("SPIFI_COPI", IOType.INPUT, number="11"),
               IO("SPIFI_CIPO", IOType.OUTPUT, number="12"),
               IO("SPIFI_CS", IOType.INPUT, number="13"),
               IO("RX_IF", IOType.PASSIVE, number="20"), IO("TX_IF", IOType.PASSIVE, number="21"),
               IO("CLKIN", IOType.INPUT, number="30"), IO("CLKOUT", IOType.OUTPUT, number="31"),
               IO("RXBBI_P", IOType.PASSIVE, number="40"), IO("RXBBI_N", IOType.PASSIVE, number="41"),
               IO("RXBBQ_P", IOType.PASSIVE, number="42"), IO("RXBBQ_N", IOType.PASSIVE, number="43"),
               IO("TXBBI_P", IOType.PASSIVE, number="44"), IO("TXBBI_N", IOType.PASSIVE, number="45"),
               IO("TXBBQ_P", IOType.PASSIVE, number="46"), IO("TXBBQ_N", IOType.PASSIVE, number="47")]
        ios += _nc(used, range(1, 49))
        super().__init__(ios=ios, value="MAX2837", footprint="HACKRF_QFN48_MAX2837",
                         mpns=["MAX2837"])


class MAX5864(Component):
    """ADC/DAC MAX5864 (QFN-48) — bus DA0..DA7 vers le MCU."""
    ref_prefix = "U"

    def __init__(self):
        used = ["1", "2"] + [str(40 + i) for i in range(8)] + [str(50 + i) for i in range(8)]
        ios = [IO("VDD", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2")]
        ios += [IO("RXBBI_P", IOType.PASSIVE, number="40"), IO("RXBBI_N", IOType.PASSIVE, number="41"),
                IO("RXBBQ_P", IOType.PASSIVE, number="42"), IO("RXBBQ_N", IOType.PASSIVE, number="43"),
                IO("TXBBI_P", IOType.PASSIVE, number="44"), IO("TXBBI_N", IOType.PASSIVE, number="45"),
                IO("TXBBQ_P", IOType.PASSIVE, number="46"), IO("TXBBQ_N", IOType.PASSIVE, number="47")]
        ios += [IO(f"DA{i}", IOType.PASSIVE, number=str(50 + i)) for i in range(8)]
        ios += _nc(used, range(1, 49))
        super().__init__(ios=ios, value="MAX5864", footprint="HACKRF_QFN48_MAX5864",
                         mpns=["MAX5864"])


class RFFC5072(Component):
    """Mixer RFFC5072 (QFN-32)."""
    ref_prefix = "U"

    def __init__(self):
        used = ["1", "2", "10", "11", "20", "21", "30", "40", "41"]
        ios = [IO("VDD", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
               IO("RF_IN", IOType.INPUT, number="10"), IO("RF_OUT", IOType.OUTPUT, number="11"),
               IO("RX_IF", IOType.OUTPUT, number="20"), IO("TX_IF", IOType.INPUT, number="21"),
               IO("LO", IOType.INPUT, number="30"),
               IO("MIXER_SCLK", IOType.INPUT, number="40"),
               IO("MIXER_SDATA", IOType.PASSIVE, number="41")]
        ios += _nc(used, range(1, 33))
        super().__init__(ios=ios, value="RFFC5072", footprint="HACKRF_QFN32_RFFC5072",
                         mpns=["RFFC5072"])


class SKY13453(Component):
    """Switch RF SPDT SKY13453 : antenne <-> RX / TX."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(ios=[IO("ANT", IOType.PASSIVE, number="1"),
                              IO("RX", IOType.PASSIVE, number="2"),
                              IO("TX", IOType.PASSIVE, number="3"),
                              IO("CTRL", IOType.INPUT, number="4"),
                              IO("VDD", IOType.POWER, number="5"),
                              IO("GND", IOType.GROUND, number="6")],
                         value="SKY13453", footprint="HACKRF_SKY13453", mpns=["SKY13453-374LF"])


class MGA81563(Component):
    """LNA MGA-81563 (voie RX)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(ios=[IO("IN", IOType.INPUT, number="1"),
                              IO("OUT", IOType.OUTPUT, number="2"),
                              IO("VDD", IOType.POWER, number="3"),
                              IO("GND", IOType.GROUND, number="4"),
                              IO("NC5", IOType.NC, number="5"), IO("NC6", IOType.NC, number="6")],
                         value="MGA-81563", footprint="HACKRF_MGA81563", mpns=["MGA-81563"])


class TPS62410(Component):
    """Buck TPS62410 (QFN-20) : VBUS -> 3V3."""
    ref_prefix = "U"

    def __init__(self):
        used = ["1", "2", "5", "8"]
        ios = [IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
               IO("VOUT", IOType.POWER, number="5"), IO("EN", IOType.INPUT, number="8")]
        ios += _nc(used, range(1, 21))
        super().__init__(ios=ios, value="TPS62410", footprint="HACKRF_QFN20_TPS62410",
                         mpns=["TPS62410"])


class USBMicroB(Component):
    """Connecteur USB micro-B (17 pads, dont pads de blindage 0)."""
    ref_prefix = "J"

    def __init__(self):
        used = ["1", "2", "3", "5"]
        ios = [IO("VBUS", IOType.POWER, number="1"), IO("DM", IOType.PASSIVE, number="2"),
               IO("DP", IOType.PASSIVE, number="3"), IO("GND", IOType.GROUND, number="5")]
        ios += _nc(used, range(1, 6))
        super().__init__(ios=ios, value="USB-MICRO-B", footprint="HACKRF_USBMICROB",
                         mpns=["USB-MICRO-B"])


class XTAL4(Component):
    """Quartz 4 pads (1=XTAL1, 2=GND, 3=XTAL2, 4=GND)."""
    ref_prefix = "X"

    def __init__(self, value):
        super().__init__(ios=[IO("XTAL1", IOType.PASSIVE, number="1"),
                              IO("GND", IOType.GROUND, number="2"),
                              IO("XTAL2", IOType.PASSIVE, number="3"),
                              IO("GND2", IOType.GROUND, number="4")],
                         value=value, footprint=f"HACKRF_XTAL4_{value}", mpns=[value])


sch = new_schematic("hackrf_one")

# --- Nets (noms amont) ---
vbus = sch.net("VBUS")      # 5 V USB, 0,5 A
v3v3 = sch.net("3V3")
gnd = sch.net("GND")
dp = sch.net("DP"); dm = sch.net("DM")
spifi_sck = sch.net("SPIFI_SCK"); spifi_copi = sch.net("SPIFI_COPI")
spifi_cipo = sch.net("SPIFI_CIPO"); spifi_cs = sch.net("SPIFI_CS")
xcvr_en = sch.net("XCVR_EN"); rxenable = sch.net("RXENABLE"); txenable = sch.net("TXENABLE")
xcvr_clkout = sch.net("XCVR_CLKOUT")
i2c_sda = sch.net("I2C1_SDA"); i2c_scl = sch.net("I2C1_SCL")
xtal1 = sch.net("XTAL1"); xtal2 = sch.net("XTAL2")
clkin = sch.net("CLKIN")
rx_if = sch.net("RX_IF"); tx_if = sch.net("TX_IF")
rxbb = [sch.net(f"RXBB{n}{s}") for n in ("I", "Q") for s in ("+", "-")]
txbb = [sch.net(f"TXBB{n}{s}") for n in ("I", "Q") for s in ("+", "-")]
da = [sch.net(f"DA{i}") for i in range(8)]
rf_rx = sch.net("RX_AMP_IN"); rf_rx_out = sch.net("RX_AMP_OUT")
rf_tx = sch.net("TX_AMP_OUT")
ant = sch.net("ANT"); ant_bias = sch.net("!ANT_BIAS"); rx_amp_pwr = sch.net("!RX_AMP_PWR")
mixer_sclk = sch.net("MIXER_SCLK"); mixer_sdata = sch.net("MIXER_SDATA")

# --- Connexions ---
U23 = LPC4320()
U23.VDD = v3v3; U23.VDD2 = v3v3; U23.VSS = gnd; U23.VSS2 = gnd; U23.RESET = v3v3  # reset tiré haut
U23.SPIFI_SCK = spifi_sck; U23.SPIFI_COPI = spifi_copi; U23.SPIFI_CIPO = spifi_cipo
U23.SPIFI_CS = spifi_cs
U23.XCVR_EN = xcvr_en; U23.RXENABLE = rxenable; U23.TXENABLE = txenable
U23.XTAL1 = xtal1; U23.XTAL2 = xtal2; U23.MCU_CLK = xcvr_clkout
U23.I2C1_SDA = i2c_sda; U23.I2C1_SCL = i2c_scl
for i in range(8):
    setattr(U23, f"DA{i}", da[i])

U17 = MAX2837()
U17.VDD = v3v3; U17.GND = gnd
U17.XCVR_EN = xcvr_en; U17.RXENABLE = rxenable; U17.TXENABLE = txenable
U17.SPIFI_SCK = spifi_sck; U17.SPIFI_COPI = spifi_copi; U17.SPIFI_CIPO = spifi_cipo
U17.SPIFI_CS = spifi_cs
U17.RX_IF = rx_if; U17.TX_IF = tx_if
U17.CLKIN = clkin; U17.CLKOUT = xcvr_clkout
for io, net in zip((U17.RXBBI_P, U17.RXBBI_N, U17.RXBBQ_P, U17.RXBBQ_N,
                    U17.TXBBI_P, U17.TXBBI_N, U17.TXBBQ_P, U17.TXBBQ_N),
                   rxbb + txbb):
    io.net = net

U18 = MAX5864()
U18.VDD = v3v3; U18.GND = gnd
for io, net in zip((U18.RXBBI_P, U18.RXBBI_N, U18.RXBBQ_P, U18.RXBBQ_N,
                    U18.TXBBI_P, U18.TXBBI_N, U18.TXBBQ_P, U18.TXBBQ_N),
                   rxbb + txbb):
    io.net = net
for i in range(8):
    setattr(U18, f"DA{i}", da[i])

U4 = RFFC5072()
U4.VDD = v3v3; U4.GND = gnd
U4.RF_IN = rf_rx_out; U4.RF_OUT = rf_tx
U4.RX_IF = rx_if; U4.TX_IF = tx_if
U4.LO = xcvr_clkout
U4.MIXER_SCLK = mixer_sclk; U4.MIXER_SDATA = mixer_sdata

U1 = SKY13453()
U1.ANT = ant; U1.RX = rf_rx; U1.TX = rf_tx; U1.CTRL = ant_bias
U1.VDD = rx_amp_pwr; U1.GND = gnd

U13 = MGA81563()
U13.IN = rf_rx; U13.OUT = rf_rx_out; U13.VDD = rx_amp_pwr; U13.GND = gnd

U21 = TPS62410()
U21.VIN = vbus; U21.VOUT = v3v3; U21.EN = vbus; U21.GND = gnd

J1 = USBMicroB()
J1.VBUS = vbus; J1.DP = dp; J1.DM = dm; J1.GND = gnd

clkout = sch.net("CLKOUT")
X1 = XTAL4("MAIN_XTAL")
X1.XTAL1 = clkin; X1.GND = gnd; X1.XTAL2 = clkout; X1.GND2 = gnd

X2 = XTAL4("MCU_XTAL")
X2.XTAL1 = xtal1; X2.GND = gnd; X2.XTAL2 = xtal2; X2.GND2 = gnd


write_netlist("hackrf_one.net")

# --- Carte : 120 x 75 mm, 4 couches comme l'amont ---
vbus.pins[0].set_power(5.0, plan="VBUS")
v3v3.pins[0].set_power(3.3, plan="3V3")
gnd.pins[0].set_power(0.0, plan="main")

# départ propre : on ne recharge pas un état de run précédent
_board_json = "hackrf_one_board.json"
if os.path.exists(_board_json):
    os.remove(_board_json)
ng = board("hackrf_one_board.json", width_mm=BOARD_W, height_mm=BOARD_H,
           layers=4, grid_mm=0.0001, auto_planes_from_schematic=False,
           design_rules={"clearance_mm": 0.1778, "trace_width_mm": 0.3048})  # regles design amont (hackrf-one)
ng.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
ng.plane_strategy("4L")
# courants par net -> DRC largeur de piste / nombre de vias
ng.net_options(vbus, voltage_v=5.0, current_a=0.5)     # VBUS : 0,5 A
ng.net_options(v3v3, voltage_v=3.3, current_a=1.0)      # 3V3 : 1 A
ng.net_options(gnd, voltage_v=0.0, current_a=2.0)       # GND : 2 A
ng.net_options(rf_rx, current_a=0.2)                   # voie RF RX : 0,2 A
ng.net_options(rf_tx, current_a=0.2)                    # voie RF TX : 0,2 A
ng.net_options(dp, current_a=0.1); ng.net_options(dm, current_a=0.1)

# --- Placement : LAYOUT = "upstream" (défaut) ou "auto" ---
LAYOUT = os.environ.get("LAYOUT", "upstream")
_var = {"MCU": U23, "XCVR": U17, "ADC_DAC": U18, "MIXER": U4, "SW_RF": U1,
        "LNA": U13, "BUCK": U21, "USB": J1, "XTAL_MAIN": X1, "XTAL_MCU": X2}
if LAYOUT == "auto":
    ng.preplace_edge(J1, near=(BOARD_W / 2, 1), footprint=HACKRF_FPS["USB"])
    ng.place(U23, BOARD_W * 0.5, BOARD_H * 0.5, footprint=HACKRF_FPS["MCU"])
    ng.place(U17, BOARD_W * 0.3, BOARD_H * 0.4, footprint=HACKRF_FPS["XCVR"])
    ng.place(U18, BOARD_W * 0.3, BOARD_H * 0.6, footprint=HACKRF_FPS["ADC_DAC"])
    ng.auto_place()
else:
    for _v, _c in _var.items():
        _x, _y, _r, _l = HACKRF_POS[_v]
        ng.place(_c, _x, _y, rot=_r, layer=_l, footprint=HACKRF_FPS[_v],
                 on_edge=(_v == "USB"))  # connecteur de bord : peut dépasser du contour
print("Placement:", LAYOUT)

# ---------- Routage ----------
ng.route_all(grid_mm=0.05)
_viol = [v for v in ng.check() if v.severity == "error"]
for v in _viol[:10]:
    print("DRC:", v.rule, v.message[:100])
print(f"Routage effectué : {len(_viol)} erreur(s) DRC")

# ---------- Export ----------
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "hackrf_one")
os.makedirs(OUT, exist_ok=True)
ng.gerber(os.path.join(OUT, "gerber"), check=(len(_viol) == 0))
ng.fab(os.path.join(OUT, "fab"))
ng.save()
print("OK: netlist + routage + gerber générés")
