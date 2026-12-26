"""Carte de base Jetson Nano (équivalent fonctionnel de antmicro/jetson-nano-baseboard).

Fidèle à la liste de features du README upstream (rev 1.6.x, KiCad) :
connecteur SO-DIMM 260 broches pour module Jetson Nano / Xavier NX / TX2 NX,
RJ45 Ethernet Gigabit, micro-USB debug, USB-C DFP (host), micro-HDMI, mini
DisplayPort, 2x FFC 50 broches pour jusqu'à 4 caméras MIPI CSI-2, M.2 key M
(PCIe x4), batterie RTC, EEPROM AT24CS01 (ID/SN), alim 6-36 VDC (jack DC).
Contour mécanique 100x55 mm, 4 couches, plan GND en face arrière.

Schéma -> netlist -> placement. Routage EN STANDBY (autre PR sur le routeur).

Lancer depuis examples/ :  PYTHONPATH=.. python jetson_nano_baseboard.py
Produit : jetson_nano_baseboard.net (+ board json) dans le cwd
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda import board, new_schematic, write_netlist
import netgen_eda as ng
from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603_100n, Resistor0603_10k


# ---------- Connecteurs & composants ----------

class SODIMM_260P(Component):
    """Connecteur SO-DIMM 260 broches pour SoM Jetson Nano / Xavier NX / TX2 NX."""
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"),
                 IO("GND", IOType.GROUND, number="2"),
                 IO("USB_DP", IOType.PASSIVE, number="10"),
                 IO("USB_DM", IOType.PASSIVE, number="12"),
                 IO("HDMI_TMDS_P", IOType.PASSIVE, number="20"),
                 IO("HDMI_TMDS_M", IOType.PASSIVE, number="22"),
                 IO("DP_ML_P", IOType.PASSIVE, number="24"),
                 IO("DP_ML_M", IOType.PASSIVE, number="26"),
                 IO("ETH_TXP", IOType.PASSIVE, number="30"),
                 IO("ETH_TXM", IOType.PASSIVE, number="32"),
                 IO("PCIE_TXP", IOType.PASSIVE, number="40"),
                 IO("PCIE_TXM", IOType.PASSIVE, number="42"),
                 IO("CSI0_D0P", IOType.PASSIVE, number="50"),
                 IO("CSI0_D0M", IOType.PASSIVE, number="52"),
                 IO("I2C_SDA", IOType.PASSIVE, number="60"),
                 IO("I2C_SCL", IOType.PASSIVE, number="62"),
                 IO("RTC_VCC", IOType.POWER, number="70")],
            value="SO-DIMM 260P (Jetson SoM)",
            footprint="SODIMM_260P_Edge",
            mpns=["10-5822-260"],
        )


class RJ45_GbE(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("TXP", IOType.PASSIVE, number="1"), IO("TXM", IOType.PASSIVE, number="2"),
                 IO("RXP", IOType.NC, number="3"), IO("RXM", IOType.NC, number="6"),
                 IO("GND", IOType.GROUND, number="8")],
            value="RJ45 Gigabit (avec magnétiques intégrés)",
            footprint="RJ45_Amphenol_RJHSE-5080",
            mpns=["RJHSE-5080"],
        )


class MicroUSB_Debug(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("VBUS", IOType.POWER, number="1"), IO("DM", IOType.PASSIVE, number="2"),
                 IO("DP", IOType.PASSIVE, number="3"), IO("GND", IOType.GROUND, number="5")],
            value="Micro-USB debug (FTDI)",
            footprint="USB_Micro-B_Molex_105017",
            mpns=["105017-0001"],
        )


class USB_C_DFP(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("VBUS", IOType.POWER, number="A4"), IO("CC", IOType.NC, number="A5"),
                 IO("D2P", IOType.PASSIVE, number="A6"), IO("D2M", IOType.PASSIVE, number="A7"),
                 IO("GND", IOType.GROUND, number="B12")],
            value="USB-C DFP host",
            footprint="USB_C_Receptacle_GCT_USB4085",
            mpns=["USB4085-GF-A"],
        )


class MicroHDMI(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("TMDS2P", IOType.PASSIVE, number="1"), IO("TMDS2M", IOType.PASSIVE, number="3"),
                 IO("TMDS0P", IOType.NC, number="7"), IO("TMDS0M", IOType.NC, number="9"),
                 IO("HPD", IOType.PASSIVE, number="13"), IO("GND", IOType.GROUND, number="17")],
            value="Micro-HDMI",
            footprint="HDMI_Micro_Amphenol_10132328",
            mpns=["10132328-3012LF"],
        )


class MiniDP(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("ML0P", IOType.PASSIVE, number="1"), IO("ML0M", IOType.PASSIVE, number="2"),
                 IO("HPD", IOType.NC, number="18"), IO("GND", IOType.GROUND, number="20")],
            value="Mini DisplayPort",
            footprint="MiniDP_Molex_472460001",
            mpns=["472460001"],
        )


class FFC_50P_CSI(Component):
    ref_prefix = "J"

    def __init__(self, n=1):
        super().__init__(
            ios=[IO("V3V3", IOType.POWER, number="1"),
                 IO("CSI_D0P", IOType.PASSIVE, number="4"), IO("CSI_D0M", IOType.PASSIVE, number="5"),
                 IO("CSI_D1P", IOType.NC, number="7"), IO("CSI_D1M", IOType.NC, number="8"),
                 IO("I2C_SDA", IOType.PASSIVE, number="10"), IO("I2C_SCL", IOType.PASSIVE, number="12"),
                 IO("GND", IOType.GROUND, number="50")],
            value=f"FFC 50P caméra CSI-{n}",
            footprint="FFC_50P_0.5mm",
            mpns=["FH34-50S-0.5SH"],
        )


class M2_KeyM(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("PCIE_TXP", IOType.PASSIVE, number="42"), IO("PCIE_TXM", IOType.PASSIVE, number="44"),
                 IO("V3V3", IOType.POWER, number="3"), IO("GND", IOType.GROUND, number="2")],
            value="M.2 key M (PCIe x4)",
            footprint="M2_KeyM_Connector",
            mpns=["10134594-10011E"],
        )


class EEPROM_ID(Component):
    """EEPROM AT24CS01 pour l'ID/SN de la carte (feuille ID Serial upstream)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("SDA", IOType.PASSIVE, number="1"), IO("SCL", IOType.PASSIVE, number="2"),
                 IO("GND", IOType.GROUND, number="3"), IO("VCC", IOType.POWER, number="5")],
            value="AT24CS01",
            footprint="SOT-23-5",
            mpns=["AT24CS01-ST"],
        )


class RTC_Battery(Component):
    ref_prefix = "B"

    def __init__(self):
        super().__init__(
            ios=[IO("VBAT", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2")],
            value="Pile RTC CR2032",
            footprint="BatteryHolder_CR2032",
            mpns=["BS-1220"],
        )


class DC_Jack_Wide(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2")],
            value="Jack DC 6-36V",
            footprint="DC_Jack_5.5x2.1",
            mpns=["PJ-002AH-SMT"],
        )


# ---------- 1. Schéma ----------
sch = new_schematic("jetson_nano_baseboard")
vin = sch.net("VIN")          # 6-36 VDC entrant
v5 = sch.net("5V")
v3v3 = sch.net("3V3")
vbat = sch.net("RTC_VBAT")
gnd = sch.net("GND")
usb_dp = sch.net("USB_DP")
usb_dm = sch.net("USB_DM")
hdmi_p = sch.net("HDMI_TMDS2_P")
hdmi_m = sch.net("HDMI_TMDS2_M")
dp_p = sch.net("DP_ML0_P")
dp_m = sch.net("DP_ML0_M")
eth_txp = sch.net("ETH_TXP")
eth_txm = sch.net("ETH_TXM")
pcie_txp = sch.net("PCIE_TXP")
pcie_txm = sch.net("PCIE_TXM")
csi0_p = sch.net("CSI0_D0P")
csi0_m = sch.net("CSI0_D0M")
i2c_sda = sch.net("I2C_SDA")
i2c_scl = sch.net("I2C_SCL")

J1 = SODIMM_260P()
J1.VIN = v5
J1.GND = gnd
J1.USB_DP = usb_dp
J1.USB_DM = usb_dm
J1.HDMI_TMDS_P = hdmi_p
J1.HDMI_TMDS_M = hdmi_m
J1.DP_ML_P = dp_p
J1.DP_ML_M = dp_m
J1.ETH_TXP = eth_txp
J1.ETH_TXM = eth_txm
J1.PCIE_TXP = pcie_txp
J1.PCIE_TXM = pcie_txm
J1.CSI0_D0P = csi0_p
J1.CSI0_D0M = csi0_m
J1.I2C_SDA = i2c_sda
J1.I2C_SCL = i2c_scl
J1.RTC_VCC = vbat

J2 = RJ45_GbE()
J2.TXP = eth_txp; J2.TXM = eth_txm; J2.GND = gnd

J3 = MicroUSB_Debug()
J3.VBUS = v5; J3.DP = usb_dp; J3.DM = usb_dm; J3.GND = gnd

J4 = USB_C_DFP()
J4.VBUS = v5; J4.D2P = usb_dp; J4.D2M = usb_dm; J4.GND = gnd

J5 = MicroHDMI()
J5.TMDS2P = hdmi_p; J5.TMDS2M = hdmi_m; J5.GND = gnd

J6 = MiniDP()
J6.ML0P = dp_p; J6.ML0M = dp_m; J6.GND = gnd

J7 = FFC_50P_CSI(1)
J7.V3V3 = v3v3; J7.CSI_D0P = csi0_p; J7.CSI_D0M = csi0_m
J7.I2C_SDA = i2c_sda; J7.I2C_SCL = i2c_scl; J7.GND = gnd

J8 = FFC_50P_CSI(2)
J8.V3V3 = v3v3; J8.CSI_D0P = csi0_p; J8.CSI_D0M = csi0_m
J8.I2C_SDA = i2c_sda; J8.I2C_SCL = i2c_scl; J8.GND = gnd

J9 = M2_KeyM()
J9.PCIE_TXP = pcie_txp; J9.PCIE_TXM = pcie_txm; J9.V3V3 = v3v3; J9.GND = gnd

U1 = EEPROM_ID()
U1.SDA = i2c_sda; U1.SCL = i2c_scl; U1.VCC = v3v3; U1.GND = gnd

B1 = RTC_Battery()
B1.VBAT = vbat; B1.GND = gnd

J10 = DC_Jack_Wide()
J10.VIN = vin; J10.GND = gnd

# découplage rails
C1 = Capacitor0603_100n(value="100n"); C1.pin1 = vin; C1.pin2 = gnd
C2 = Capacitor0603_100n(value="100n"); C2.pin1 = v5; C2.pin2 = gnd
C3 = Capacitor0603_100n(value="100n"); C3.pin1 = v3v3; C3.pin2 = gnd
R1 = Resistor0603_10k(value="10k"); R1.pin1 = v3v3; R1.pin2 = J5.HPD   # pull-up HPD HDMI
R2 = Resistor0603_10k(value="10k"); R2.pin1 = v3v3; R2.pin2 = i2c_sda  # pull-up I2C
R3 = Resistor0603_10k(value="10k"); R3.pin1 = v3v3; R3.pin2 = i2c_scl

write_netlist("jetson_nano_baseboard.net")

# ---------- 2. Carte : contour mécanique 100x55 mm, 4 couches ----------
board("jetson_nano_baseboard.json", width_mm=100, height_mm=55, layers=4)
ng.net_options(gnd, plane="GND", layer="bottom")
for _x, _y in ((4, 4), (96, 4), (4, 51), (96, 51)):
    ng.add_npth(_x, _y, diameter_mm=3.0)

# empreintes (pads = broches du schéma)
sodimm_fp = {"w_mm": 70, "h_mm": 8, "pads": [
    {"net": J1.VIN, "x": -30, "y": 0, "size_mm": 0.6, "drill_mm": 0.5},
    {"net": J1.GND, "x": -28, "y": 0, "size_mm": 0.6, "drill_mm": 0.5},
    {"net": J1.USB_DP, "x": -20, "y": 0, "size_mm": 0.4},
    {"net": J1.USB_DM, "x": -18, "y": 0, "size_mm": 0.4},
    {"net": J1.HDMI_TMDS_P, "x": -10, "y": 0, "size_mm": 0.4},
    {"net": J1.HDMI_TMDS_M, "x": -8, "y": 0, "size_mm": 0.4},
    {"net": J1.DP_ML_P, "x": -4, "y": 0, "size_mm": 0.4},
    {"net": J1.DP_ML_M, "x": -2, "y": 0, "size_mm": 0.4},
    {"net": J1.ETH_TXP, "x": 4, "y": 0, "size_mm": 0.4},
    {"net": J1.ETH_TXM, "x": 6, "y": 0, "size_mm": 0.4},
    {"net": J1.PCIE_TXP, "x": 14, "y": 0, "size_mm": 0.4},
    {"net": J1.PCIE_TXM, "x": 16, "y": 0, "size_mm": 0.4},
    {"net": J1.CSI0_D0P, "x": 24, "y": 0, "size_mm": 0.3},
    {"net": J1.CSI0_D0M, "x": 26, "y": 0, "size_mm": 0.3},
    {"net": J1.I2C_SDA, "x": 32, "y": 0, "size_mm": 0.4},
    {"net": J1.I2C_SCL, "x": 34, "y": 0, "size_mm": 0.4},
    {"net": J1.RTC_VCC, "x": -34, "y": 0, "size_mm": 0.5},
]}
rj45_fp = {"w_mm": 16, "h_mm": 21, "pads": [
    {"net": J2.TXP, "x": -3, "y": 6, "size_mm": 0.5},
    {"net": J2.TXM, "x": -1, "y": 6, "size_mm": 0.5},
    {"net": J2.GND, "x": 3, "y": -6, "size_mm": 0.8},
]}
usb_fp = {"w_mm": 8, "h_mm": 5.5, "pads": [
    {"net": J3.VBUS, "x": -3, "y": -2, "size_mm": 0.8},
    {"net": J3.DM, "x": -1, "y": -2, "size_mm": 0.4},
    {"net": J3.DP, "x": 1, "y": -2, "size_mm": 0.4},
    {"net": J3.GND, "x": 3, "y": -2, "size_mm": 0.8},
]}
usbc_fp = {"w_mm": 9, "h_mm": 7.5, "pads": [
    {"net": J4.VBUS, "x": -2.5, "y": -2.5, "size_mm": 0.8},
    {"net": J4.D2P, "x": 0.5, "y": -2.5, "size_mm": 0.4},
    {"net": J4.D2M, "x": -0.5, "y": -2.5, "size_mm": 0.4},
    {"net": J4.GND, "x": 2.5, "y": 2.5, "size_mm": 0.8},
]}
hdmi_fp = {"w_mm": 10, "h_mm": 8, "pads": [
    {"net": J5.TMDS2P, "x": -2, "y": 2.5, "size_mm": 0.35},
    {"net": J5.TMDS2M, "x": 0, "y": 2.5, "size_mm": 0.35},
    {"net": J5.HPD, "x": 2, "y": 2.5, "size_mm": 0.35},
    {"net": J5.GND, "x": 3, "y": -2.5, "size_mm": 0.7},
]}
dp_fp = {"w_mm": 10, "h_mm": 6.5, "pads": [
    {"net": J6.ML0P, "x": -2, "y": 1.5, "size_mm": 0.35},
    {"net": J6.ML0M, "x": 0, "y": 1.5, "size_mm": 0.35},
    {"net": J6.GND, "x": 3, "y": -1.5, "size_mm": 0.7},
]}
ffc_fp = {"w_mm": 25, "h_mm": 3, "pads": [
    {"net": J7.V3V3, "x": -10, "y": 0, "size_mm": 0.5},
    {"net": J7.CSI_D0P, "x": -4, "y": 0, "size_mm": 0.3},
    {"net": J7.CSI_D0M, "x": -2, "y": 0, "size_mm": 0.3},
    {"net": J7.I2C_SDA, "x": 4, "y": 0, "size_mm": 0.3},
    {"net": J7.I2C_SCL, "x": 6, "y": 0, "size_mm": 0.3},
    {"net": J7.GND, "x": 10, "y": 0, "size_mm": 0.5},
]}
m2_fp = {"w_mm": 22, "h_mm": 4, "pads": [
    {"net": J9.PCIE_TXP, "x": -6, "y": 0, "size_mm": 0.35},
    {"net": J9.PCIE_TXM, "x": -4, "y": 0, "size_mm": 0.35},
    {"net": J9.V3V3, "x": 6, "y": 1, "size_mm": 0.5},
    {"net": J9.GND, "x": 8, "y": -1, "size_mm": 0.6},
]}
eeprom_fp = {"w_mm": 3, "h_mm": 3.2, "pads": [
    {"net": U1.SDA, "x": -1, "y": -1, "size_mm": 0.5},
    {"net": U1.SCL, "x": 0, "y": -1, "size_mm": 0.5},
    {"net": U1.GND, "x": 1, "y": -1, "size_mm": 0.5},
    {"net": U1.VCC, "x": 0, "y": 1, "size_mm": 0.5},
]}
bat_fp = {"w_mm": 20, "h_mm": 20, "pads": [
    {"net": B1.VBAT, "x": 0, "y": 0, "size_mm": 3.0, "drill_mm": 0},
    {"net": B1.GND, "x": 8, "y": 8, "size_mm": 3.0},
]}
dc_fp = {"w_mm": 12, "h_mm": 10, "pads": [
    {"net": J10.VIN, "x": -2, "y": 2, "size_mm": 1.2, "drill_mm": 1.2},
    {"net": J10.GND, "x": 2, "y": -2, "size_mm": 1.2, "drill_mm": 1.2},
]}


def _r_fp(res):
    return {"w_mm": 2.0, "h_mm": 1.0, "pads": [
        {"net": res.pin1, "x": -0.8, "y": 0, "size_mm": 0.8},
        {"net": res.pin2, "x": 0.8, "y": 0, "size_mm": 0.8}]}


def _c_fp(cap):
    return {"w_mm": 2.0, "h_mm": 1.0, "pads": [
        {"net": cap.pin1, "x": -0.8, "y": 0, "size_mm": 0.8},
        {"net": cap.pin2, "x": 0.8, "y": 0, "size_mm": 0.8}]}


# ---------- 3. Placement (routage EN STANDBY, autre PR sur le routeur) ----------
ng.preplace(J1, 50, 28, footprint=sodimm_fp)    # SoM au centre
ng.preplace(J2, 90, 45, footprint=rj45_fp)      # RJ45 haut droit
ng.preplace(J3, 10, 45, footprint=usb_fp)       # micro-USB debug haut gauche
ng.preplace(J4, 25, 45, footprint=usbc_fp)      # USB-C DFP host
ng.preplace(J5, 90, 10, footprint=hdmi_fp)      # micro-HDMI bas droit
ng.preplace(J6, 75, 10, footprint=dp_fp)        # mini-DP
ng.preplace(J7, 35, 6, footprint=ffc_fp)        # FFC CSI-1 bord bas
ng.preplace(J8, 62, 6, footprint=ffc_fp)        # FFC CSI-2 bord bas
ng.preplace(J9, 50, 48, footprint=m2_fp)        # M.2 key M bord haut
ng.preplace(U1, 20, 20, footprint=eeprom_fp)    # EEPROM ID/SN
ng.preplace(B1, 85, 28, footprint=bat_fp)       # pile RTC
ng.preplace(J10, 6, 10, footprint=dc_fp)        # jack DC coin bas gauche
ng.preplace(C1, 12, 16, footprint=_c_fp(C1))
ng.preplace(C2, 30, 34, footprint=_c_fp(C2))
ng.preplace(C3, 40, 20, footprint=_c_fp(C3))
ng.preplace(R1, 82, 16, footprint=_r_fp(R1))
ng.preplace(R2, 16, 24, footprint=_r_fp(R2))
ng.preplace(R3, 24, 24, footprint=_r_fp(R3))

# ---------- 4. Routage : EN STANDBY ----------
# ng.route_all(grid_mm=0.5)   # à réactiver quand la PR routeur sera mergée
print("Routage en standby (voir commentaire dans le script)")

# ---------- 5. Export ----------
# Standby : pas d'export Gerber tant que le routage n'est pas actif.
print("OK: netlist généré (routage en standby)")
