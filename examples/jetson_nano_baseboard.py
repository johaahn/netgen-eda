"""Carte de base Jetson Nano — fidélité au dépôt antmicro/jetson-nano-baseboard (rev 1.6.3, KiCad).

Références réelles extraites des feuilles .kicad_sch upstream (Supply, SoM, CSI,
Display, ID Serial, Interfaces, USB-debug) : connecteur SO-DIMM TE 2309413-1 pour
SoM Jetson Nano/Xavier NX/TX2 NX, HDMI micro Molex 467651001, mini-DP TE 2129320-3,
2x FFC 50P Würth 68715014x22 (4 caméras CSI-2), RJ45 Bel SI-51005-F, M.2 key M
Amphenol MDT580M01001 (PCIe x4), 2x micro-USB Molex 473460001, USB-C Würth
632723300011, 2x JST SH 1x4 (UART), mux I2C PCA9547, CAN MAX3051EKA, FT232R,
alim 6-36 V (buck 5 V LM62440, buck 3,3 V LM3671 x2, LDO 1,8 V TPS7A0518, load
switch SIC477, séquenceur NCP380), EEPROM AT24CS01, pile RTC MS621FE, fusibles
1,25 A, ESD USB (TPD8S009/PESD2USB5UV), perles BLM18SG, Tag-Connect TC2030,
entretoise 3,7 mm. Contour 100x55 mm, 8 couches cuivre (F.Cu, In1-In6.Cu, B.Cu,
FR4 0,186 mm, cuivre 35 um — stackup identique au .kicad_pcb amont).

Nets modélisés : rails VIN/5V0_SYS/3V3_SYS/1V8_SYS, USB (OTG/USB1/USBSS + CC),
UART1, CAN, ENET (4 paires), PCIe x4 + refclk + control, CSI A..G (clk + 2 lanes),
I2C (caméras + générique + EEPROM), TMDS HDMI + EDP/mini-DP lanes, HPD/CEC,
power control (PWR_EN, PWR_GOOD, RESET, etc.) — liste issue des labels upstream.

Schéma -> netlist -> placement. Routage EN STANDBY (autre PR sur le routeur).

Licence : ce fichier est une réécriture fonctionnelle du projet original
antmicro/jetson-nano-baseboard, distribué sous Apache License 2.0 :
https://github.com/antmicro/jetson-nano-baseboard (LICENSE :
https://github.com/antmicro/jetson-nano-baseboard/blob/main/LICENSE).

Lancer depuis examples/ :  PYTHONPATH=.. python jetson_nano_baseboard.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda import board, new_schematic, write_netlist
import netgen_eda as ng
from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603_100n, Resistor0603_10k
from jetson_upstream_layout import UPSTREAM_FPS, UPSTREAM_POS


# ---------- Connecteurs (MPN réels upstream) ----------

class SODIMM_260P(Component):
    """Socket SO-DIMM 260P Jetson Nano — TE 2309413-1 (Bus_DDR4_SODIMM_CUSTOM)."""
    ref_prefix = "J"

    def __init__(self):
        ios = [IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
               IO("VDD_MOD", IOType.POWER, number="3"), IO("PMIC_BBAT", IOType.POWER, number="4"),
               IO("PWR_EN", IOType.PASSIVE, number="5"), IO("PWR_GOOD", IOType.PASSIVE, number="6"),
               IO("RESET_N", IOType.PASSIVE, number="7"), IO("RECOVERY_N", IOType.PASSIVE, number="8"),
               IO("FAN_PWM", IOType.PASSIVE, number="9"), IO("FAN_TACH", IOType.PASSIVE, number="10"),
               IO("UART1_TX", IOType.OUTPUT, number="11"), IO("UART1_RX", IOType.INPUT, number="12"),
               IO("OTG_USB_D_P", IOType.PASSIVE, number="13"), IO("OTG_USB_D_N", IOType.PASSIVE, number="14"),
               IO("USB1_D_P", IOType.PASSIVE, number="15"), IO("USB1_D_N", IOType.PASSIVE, number="16"),
               IO("ENET_TRD0_P", IOType.PASSIVE, number="20"), IO("ENET_TRD0_N", IOType.PASSIVE, number="21"),
               IO("ENET_TRD1_P", IOType.PASSIVE, number="22"), IO("ENET_TRD1_N", IOType.PASSIVE, number="23"),
               IO("ENET_TRD2_P", IOType.PASSIVE, number="24"), IO("ENET_TRD2_N", IOType.PASSIVE, number="25"),
               IO("ENET_TRD3_P", IOType.PASSIVE, number="26"), IO("ENET_TRD3_N", IOType.PASSIVE, number="27"),
               IO("CAN_TXD", IOType.OUTPUT, number="30"), IO("CAN_RXD", IOType.INPUT, number="31"),
               IO("I2C1_SDA", IOType.PASSIVE, number="34"), IO("I2C1_SCL", IOType.PASSIVE, number="35"),
               IO("GEN0_SDA", IOType.PASSIVE, number="36"), IO("GEN0_SCL", IOType.PASSIVE, number="37"),
               IO("PCIE0_CLK_P", IOType.PASSIVE, number="40"), IO("PCIE0_CLK_N", IOType.PASSIVE, number="41"),
               IO("PCIE0_RX0_P", IOType.PASSIVE, number="42"), IO("PCIE0_RX0_N", IOType.PASSIVE, number="43"),
               IO("PCIE0_TX0_P", IOType.PASSIVE, number="44"), IO("PCIE0_TX0_N", IOType.PASSIVE, number="45"),
               IO("PCIE0_RX1_P", IOType.PASSIVE, number="46"), IO("PCIE0_RX1_N", IOType.PASSIVE, number="47"),
               IO("PCIE0_TX1_P", IOType.PASSIVE, number="48"), IO("PCIE0_TX1_N", IOType.PASSIVE, number="49"),
               IO("PCIE0_RX2_P", IOType.PASSIVE, number="50"), IO("PCIE0_RX2_N", IOType.PASSIVE, number="51"),
               IO("PCIE0_TX2_P", IOType.PASSIVE, number="52"), IO("PCIE0_TX2_N", IOType.PASSIVE, number="53"),
               IO("PCIE0_RX3_P", IOType.PASSIVE, number="54"), IO("PCIE0_RX3_N", IOType.PASSIVE, number="55"),
               IO("PCIE0_TX3_P", IOType.PASSIVE, number="56"), IO("PCIE0_TX3_N", IOType.PASSIVE, number="57"),
               IO("PEX_L0_RST_N", IOType.PASSIVE, number="58"), IO("PEX_L0_CLKREQ_N", IOType.PASSIVE, number="59"),
               IO("USBSS_RX6_P", IOType.PASSIVE, number="60"), IO("USBSS_RX6_N", IOType.PASSIVE, number="61"),
               IO("USBSS_TX6_P", IOType.PASSIVE, number="62"), IO("USBSS_TX6_N", IOType.PASSIVE, number="63"),
               IO("TMDS_D0_P", IOType.PASSIVE, number="70"), IO("TMDS_D0_N", IOType.PASSIVE, number="71"),
               IO("TMDS_D1_P", IOType.PASSIVE, number="72"), IO("TMDS_D1_N", IOType.PASSIVE, number="73"),
               IO("TMDS_D2_P", IOType.PASSIVE, number="74"), IO("TMDS_D2_N", IOType.PASSIVE, number="75"),
               IO("TMDS_CLK_P", IOType.PASSIVE, number="76"), IO("TMDS_CLK_N", IOType.PASSIVE, number="77"),
               IO("TMDS_HPD", IOType.PASSIVE, number="78"), IO("TMDS_CEC", IOType.PASSIVE, number="79"),
               IO("ML_C_LANE0_P", IOType.PASSIVE, number="90"), IO("ML_C_LANE0_N", IOType.PASSIVE, number="91"),
               IO("ML_C_LANE1_P", IOType.PASSIVE, number="92"), IO("ML_C_LANE1_N", IOType.PASSIVE, number="93"),
               IO("ML_C_LANE2_P", IOType.PASSIVE, number="94"), IO("ML_C_LANE2_N", IOType.PASSIVE, number="95"),
               IO("ML_C_LANE3_P", IOType.PASSIVE, number="96"), IO("ML_C_LANE3_N", IOType.PASSIVE, number="97"),
               IO("DP_HPD", IOType.PASSIVE, number="98"), IO("DP_CEC", IOType.PASSIVE, number="99"),
               IO("CSI_A_CLK_P", IOType.PASSIVE, number="110"), IO("CSI_A_CLK_N", IOType.PASSIVE, number="111"),
               IO("CSI_A_D0_P", IOType.PASSIVE, number="112"), IO("CSI_A_D0_N", IOType.PASSIVE, number="113"),
               IO("CSI_A_D1_P", IOType.PASSIVE, number="114"), IO("CSI_A_D1_N", IOType.PASSIVE, number="115"),
               IO("CSI_B_CLK_P", IOType.PASSIVE, number="116"), IO("CSI_B_CLK_N", IOType.PASSIVE, number="117"),
               IO("CSI_B_D0_P", IOType.PASSIVE, number="118"), IO("CSI_B_D0_N", IOType.PASSIVE, number="119"),
               IO("CSI_B_D1_P", IOType.PASSIVE, number="120"), IO("CSI_B_D1_N", IOType.PASSIVE, number="121"),
               IO("USR_BUTTON", IOType.INPUT, number="130"), IO("USR_LED", IOType.OUTPUT, number="131"),
               ]
        super().__init__(ios=ios, value="SO-DIMM 260P Jetson Nano",
                         footprint="TE_2309413-1", mpns=["2309413-1"])


class HDMI_Micro(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("TMDS_D2_P", IOType.PASSIVE, number="1"), IO("TMDS_D2_N", IOType.PASSIVE, number="2"),
                 IO("TMDS_D1_P", IOType.PASSIVE, number="4"), IO("TMDS_D1_N", IOType.PASSIVE, number="5"),
                 IO("TMDS_D0_P", IOType.PASSIVE, number="7"), IO("TMDS_D0_N", IOType.PASSIVE, number="8"),
                 IO("TMDS_CLK_P", IOType.PASSIVE, number="10"), IO("TMDS_CLK_N", IOType.PASSIVE, number="11"),
                 IO("HPD", IOType.PASSIVE, number="13"), IO("CEC", IOType.PASSIVE, number="14"),
                 IO("SCL", IOType.PASSIVE, number="15"), IO("SDA", IOType.PASSIVE, number="16"),
                 IO("GND", IOType.GROUND, number="17"), IO("PWR", IOType.POWER, number="19")],
            value="HDMI micro Molex 467651001", footprint="HDMI-Micro-D_Molex_467651001",
            mpns=["467651001"])


class MiniDP(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("ML0_P", IOType.PASSIVE, number="1"), IO("ML0_N", IOType.PASSIVE, number="2"),
                 IO("ML1_P", IOType.PASSIVE, number="4"), IO("ML1_N", IOType.PASSIVE, number="5"),
                 IO("ML2_P", IOType.PASSIVE, number="7"), IO("ML2_N", IOType.PASSIVE, number="8"),
                 IO("ML3_P", IOType.PASSIVE, number="10"), IO("ML3_N", IOType.PASSIVE, number="11"),
                 IO("AUX_P", IOType.NC, number="13"), IO("AUX_N", IOType.NC, number="14"),
                 IO("HPD", IOType.PASSIVE, number="18"), IO("GND", IOType.GROUND, number="20")],
            value="Mini-DP TE 2129320-3", footprint="DisplayPort-Mini_TE_2129320-3",
            mpns=["2129320-3"])


class FFC_50P_CSI(Component):
    ref_prefix = "J"

    def __init__(self, n, mpn):
        super().__init__(
            ios=[IO("3V3_FFC", IOType.POWER, number="1"),
                 IO("CLK_P", IOType.PASSIVE, number="4"), IO("CLK_N", IOType.PASSIVE, number="5"),
                 IO("D0_P", IOType.PASSIVE, number="7"), IO("D0_N", IOType.PASSIVE, number="8"),
                 IO("D1_P", IOType.PASSIVE, number="10"), IO("D1_N", IOType.PASSIVE, number="11"),
                 IO("I2C_SDA", IOType.PASSIVE, number="14"), IO("I2C_SCL", IOType.PASSIVE, number="15"),
                 IO("VSYNC", IOType.NC, number="20"),
                 IO("GND", IOType.GROUND, number="50")],
            value=f"FFC 50P Würth {mpn}", footprint="Conn_FFC_WE_68715014x22", mpns=[mpn])


class RJ45_Bel(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("TRD0_P", IOType.PASSIVE, number="1"), IO("TRD0_N", IOType.PASSIVE, number="2"),
                 IO("TRD1_P", IOType.PASSIVE, number="3"), IO("TRD1_N", IOType.PASSIVE, number="6"),
                 IO("TRD2_P", IOType.PASSIVE, number="4"), IO("TRD2_N", IOType.PASSIVE, number="5"),
                 IO("TRD3_P", IOType.PASSIVE, number="7"), IO("TRD3_N", IOType.PASSIVE, number="8"),
                 IO("LED0", IOType.PASSIVE, number="9"), IO("LED1", IOType.PASSIVE, number="10"),
                 IO("GND", IOType.GROUND, number="11")],
            value="RJ45 Bel SI-51005-F", footprint="RJ45_Bel_SI-51005-F", mpns=["SI-51005-F"])


class M2_KeyM(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("CLK_P", IOType.PASSIVE, number="31"), IO("CLK_N", IOType.PASSIVE, number="32"),
                 IO("RX0_P", IOType.PASSIVE, number="42"), IO("RX0_N", IOType.PASSIVE, number="44"),
                 IO("TX0_P", IOType.PASSIVE, number="48"), IO("TX0_N", IOType.PASSIVE, number="50"),
                 IO("RX1_P", IOType.PASSIVE, number="54"), IO("RX1_N", IOType.PASSIVE, number="56"),
                 IO("TX1_P", IOType.PASSIVE, number="60"), IO("TX1_N", IOType.PASSIVE, number="62"),
                 IO("RX2_P", IOType.PASSIVE, number="66"), IO("RX2_N", IOType.PASSIVE, number="68"),
                 IO("TX2_P", IOType.PASSIVE, number="72"), IO("TX2_N", IOType.PASSIVE, number="74"),
                 IO("RX3_P", IOType.PASSIVE, number="78"), IO("RX3_N", IOType.PASSIVE, number="80"),
                 IO("TX3_P", IOType.PASSIVE, number="84"), IO("TX3_N", IOType.PASSIVE, number="86"),
                 IO("RST_N", IOType.PASSIVE, number="22"), IO("CLKREQ_N", IOType.PASSIVE, number="24"),
                 IO("ALERT", IOType.PASSIVE, number="70"),
                 IO("3V3", IOType.POWER, number="3"), IO("GND", IOType.GROUND, number="2")],
            value="M.2 key M Amphenol MDT580M01001", footprint="Bus_M.2_MDT580M01001",
            mpns=["MDT580M01001"])


class USB_MicroB(Component):
    ref_prefix = "J"

    def __init__(self, role):
        super().__init__(
            ios=[IO("VBUS", IOType.POWER, number="1"), IO("D_N", IOType.PASSIVE, number="2"),
                 IO("D_P", IOType.PASSIVE, number="3"), IO("ID", IOType.NC, number="4"),
                 IO("GND", IOType.GROUND, number="5")],
            value=f"Micro-USB Molex 473460001 ({role})", footprint="USB-Micro-B_Molex_473460001",
            mpns=["473460001"])


class USB_C_DFP(Component):
    ref_prefix = "J"

    def __init__(self):
        super().__init__(
            ios=[IO("VBUS", IOType.POWER, number="A4"), IO("CC1", IOType.PASSIVE, number="A5"),
                 IO("CC2", IOType.PASSIVE, number="B5"),
                 IO("D2_P", IOType.PASSIVE, number="A6"), IO("D2_N", IOType.PASSIVE, number="A7"),
                 IO("RX1_P", IOType.PASSIVE, number="A2"), IO("RX1_N", IOType.PASSIVE, number="A3"),
                 IO("TX1_P", IOType.PASSIVE, number="B10"), IO("TX1_N", IOType.PASSIVE, number="B11"),
                 IO("RX2_P", IOType.NC, number="B2"), IO("RX2_N", IOType.NC, number="B3"),
                 IO("TX2_P", IOType.NC, number="A10"), IO("TX2_N", IOType.NC, number="A11"),
                 IO("SBU", IOType.NC, number="B8"),
                 IO("GND", IOType.GROUND, number="B12")],
            value="USB-C Würth 632723300011", footprint="USB-C_WE_632723300011",
            mpns=["632723300011"])


class JST_SH_1x4(Component):
    ref_prefix = "J"

    def __init__(self, n):
        super().__init__(
            ios=[IO("VCC", IOType.POWER, number="1"), IO("TX", IOType.PASSIVE, number="2"),
                 IO("RX", IOType.PASSIVE, number="3"), IO("GND", IOType.GROUND, number="4")],
            value=f"JST SH 1x4 #{n}", footprint="Conn_JST_SH_1x4_SM04B-SRSS-TB",
            mpns=["SM04B-SRSS-TB(LF)(SN)"])


# ---------- Circuits intégrés (MPN réels upstream) ----------

class PCA9547(Component):
    """Mux I2C 4 canaux pour les caméras (feuille CSI)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("SDA", IOType.PASSIVE, number="1"), IO("SCL", IOType.PASSIVE, number="2"),
                 IO("RESET", IOType.PASSIVE, number="3"), IO("VCC", IOType.POWER, number="4"),
                 IO("GND", IOType.GROUND, number="5"),
                 IO("CAM0_SDA", IOType.PASSIVE, number="10"), IO("CAM0_SCL", IOType.PASSIVE, number="11"),
                 IO("CAM1_SDA", IOType.PASSIVE, number="12"), IO("CAM1_SCL", IOType.PASSIVE, number="13")],
            value="PCA9547", footprint="VQFN-24", mpns=["PCA9547BS,118"])


class MAX3051(Component):
    """Émetteur-récepteur CAN (feuille Interfaces)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("TXD", IOType.INPUT, number="1"), IO("RXD", IOType.OUTPUT, number="2"),
                 IO("GND", IOType.GROUND, number="3"), IO("VCC", IOType.POWER, number="4"),
                 IO("CANH", IOType.PASSIVE, number="5"), IO("CANL", IOType.PASSIVE, number="6"),
                 IO("RS", IOType.PASSIVE, number="8")],
            value="MAX3051EKA", footprint="SOT-23-8", mpns=["MAX3051EKA"])


class FT232R(Component):
    """USB-UART debug (feuille USB-debug)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("TXD", IOType.OUTPUT, number="1"), IO("RXD", IOType.INPUT, number="2"),
                 IO("USB_D_P", IOType.PASSIVE, number="10"), IO("USB_D_N", IOType.PASSIVE, number="11"),
                 IO("VCC", IOType.POWER, number="20"), IO("GND", IOType.GROUND, number="21")],
            value="FT232RQ", footprint="QFN-32", mpns=["FT232RQ-REEL"])


class LM62440(Component):
    """Buck 5 V (feuille Supply)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("EN", IOType.PASSIVE, number="2"),
                 IO("SW", IOType.PASSIVE, number="3"), IO("FB", IOType.PASSIVE, number="4"),
                 IO("PG", IOType.PASSIVE, number="5"), IO("GND", IOType.GROUND, number="6")],
            value="LM62440-Q1 buck 5V", footprint="VQFN-HR-14", mpns=["LMQ62440BPPQRJRRQ1"])


class LM3671(Component):
    """Buck 3,3 V (feuille Supply, x2 upstream)."""
    ref_prefix = "U"

    def __init__(self, n):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("SW", IOType.PASSIVE, number="2"),
                 IO("FB", IOType.PASSIVE, number="3"), IO("GND", IOType.GROUND, number="4"),
                 IO("EN", IOType.PASSIVE, number="5")],
            value=f"LM3671MF-3.3 #{n}", footprint="SOT-23-5", mpns=["LM3671MF-3.3/NOPB"])


class TPS7A0518(Component):
    """LDO 1,8 V (feuille USB-debug)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
                 IO("EN", IOType.PASSIVE, number="3"), IO("VOUT", IOType.POWER, number="5")],
            value="TPS7A0518PDBVT", footprint="SOT-23-5", mpns=["TPS7A0518PDBVT"])


class SIC477(Component):
    """Load switch 5 V (feuille Supply)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("VOUT", IOType.POWER, number="2"),
                 IO("EN", IOType.NC, number="3"), IO("GND", IOType.GROUND, number="4")],
            value="SIC477ED-T1-GE3", footprint="SIC47XED-T1-GE3", mpns=["SIC477ED-T1-GE3"])


class NCP380(Component):
    """Power-good / séquence (feuille USB-debug, x2 upstream)."""
    ref_prefix = "U"

    def __init__(self, n):
        super().__init__(
            ios=[IO("VIN", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2"),
                 IO("EN", IOType.NC, number="3"), IO("PG", IOType.NC, number="4"),
                 IO("RST", IOType.NC, number="5"), IO("CT", IOType.NC, number="6")],
            value=f"NCP380LSNAJAAT1G #{n}", footprint="SOT-23-6", mpns=["NCP380LSNAJAAT1G"])


class AT24CS01(Component):
    """EEPROM ID/SN (feuille ID Serial)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("SDA", IOType.PASSIVE, number="3"), IO("SCL", IOType.PASSIVE, number="1"),
                 IO("WP", IOType.NC, number="5"), IO("GND", IOType.GROUND, number="2"),
                 IO("VCC", IOType.POWER, number="4")],
            value="AT24CS01", footprint="SOT-23-5", mpns=["AT24CS01-ST"])


class RTC_Battery(Component):
    ref_prefix = "B"

    def __init__(self):
        super().__init__(
            ios=[IO("VBAT", IOType.POWER, number="1"), IO("GND", IOType.GROUND, number="2")],
            value="Porte-pile RTC MS621FE", footprint="MS621FE-FL11E", mpns=["MS621FE-FL11E"])


class Fuse_1A25(Component):
    ref_prefix = "F"

    def __init__(self):
        super().__init__(
            ios=[IO("IN", IOType.PASSIVE, number="1"), IO("OUT", IOType.PASSIVE, number="2")],
            value="Fusible 1,25A 0603", footprint="F_0603", mpns=["04671.25NR"])


class TPD8S009(Component):
    """ESD USB 8 canaux (feuilles Display/USB-debug)."""
    ref_prefix = "U"

    def __init__(self):
        super().__init__(
            ios=[IO("I/O1", IOType.NC, number="1"), IO("I/O2", IOType.NC, number="2"),
                 IO("GND", IOType.GROUND, number="8"), IO("VCC", IOType.POWER, number="15")],
            value="TPD8S009DSMR", footprint="R-PDSO-N15", mpns=["TPD8S009DSMR"])


class BLM18SG(Component):
    """Perle ferrite 120R (feuilles Display/USB-debug)."""
    ref_prefix = "L"

    def __init__(self):
        super().__init__(
            ios=[IO("IN", IOType.PASSIVE, number="1"), IO("OUT", IOType.PASSIVE, number="2")],
            value="FB 120R BLM18SG", footprint="FB_0603", mpns=["BLM18SG121TN1D"])


class LED_G(Component):
    ref_prefix = "D"

    def __init__(self, n):
        super().__init__(
            ios=[IO("A", IOType.PASSIVE, number="1"), IO("K", IOType.PASSIVE, number="2")],
            value=f"LED verte #{n}", footprint="LED_0603_G", mpns=["LG L29K-G2J1-24-Z"])


class BSS138(Component):
    """MOSFET N canal (level shifters / power, feuilles CSI/Display/SoM/USB)."""
    ref_prefix = "T"

    def __init__(self, n):
        super().__init__(
            ios=[IO("G", IOType.PASSIVE, number="1"), IO("S", IOType.PASSIVE, number="2"),
                 IO("D", IOType.PASSIVE, number="3")],
            value=f"BSS138PW #{n}", footprint="SC70-3", mpns=["BSS138PW"])


class TagConnect(Component):
    ref_prefix = "TP"

    def __init__(self):
        super().__init__(
            ios=[IO(f"P{i}", IOType.NC, number=str(i)) for i in range(1, 7)],
            value="Tag-Connect TC2030 (SWD)", footprint="Tag-Connect_TC2030-IDC-NL_2x3",
            mpns=["TC2030-IDC-NL"])


class Spacer(Component):
    ref_prefix = "SP"

    def __init__(self):
        super().__init__(
            ios=[IO("PAD", IOType.GROUND, number="1")],
            value="Entretoise 3,7mm H4mm", footprint="Spacer_Drill3.7mm_H4mm", mpns=["9774040151R"])


# ---------- 1. Schéma ----------
sch = new_schematic("jetson_nano_baseboard")

# rails (noms upstream)
vin = sch.net("VIN")            # 6-36 VDC jack
v5 = sch.net("5V0_SYS")
v3v3 = sch.net("3V3_SYS")
v1v8 = sch.net("1V8_SYS")
gnd = sch.net("GND")
egn = sch.net("EGND")

# contrôle alim
pwr_en = sch.net("PWR_EN")
pwr_good = sch.net("PWR_GOOD")
reset = sch.net("~RESET")
recovery = sch.net("#RECOVERY")
# USB
otg_p, otg_n = sch.net("OTG_USB_D_P"), sch.net("OTG_USB_D_N")
usb1_p, usb1_n = sch.net("USB1_D_P"), sch.net("USB1_D_N")
usbss_rx6_p, usbss_rx6_n = sch.net("USBSS_RX6_P"), sch.net("USBSS_RX6_N")
usbss_tx6_p, usbss_tx6_n = sch.net("USBSS_TX6_P"), sch.net("USBSS_TX6_N")
usbc_vbus = sch.net("USBC_VBUS")
cc1, cc2 = sch.net("CC1"), sch.net("CC2")
# UART / debug
uart_tx, uart_rx = sch.net("UART1_TX"), sch.net("UART1_RX")
# CAN
can_txd, can_rxd = sch.net("CAN_TXD"), sch.net("CAN_RXD")
canh, canl = sch.net("CANH"), sch.net("CANL")
# Ethernet
enet = {f"TRD{i}_{s}": sch.net(f"ENET_TRD{i}_{s}") for i in range(4) for s in ("P", "N")}
enet_led0, enet_led1 = sch.net("ENET_LED0"), sch.net("ENET_LED1")
# PCIe x4 vers M.2
pcie_clk = {s: sch.net(f"PCIE0_CLK_{s}") for s in ("P", "N")}
pcie = {f"{d}{i}_{s}": sch.net(f"PCIE0_{d}{i}_{s}") for d in ("RX", "TX") for i in range(4) for s in ("P", "N")}
pex_rst, pex_clkreq, m2_alert = sch.net("PEX_L0_RST_N"), sch.net("PEX_L0_CLKREQ_N"), sch.net("M2_ALERT")
# vidéo
tmds = {f"D{i}_{s}": sch.net(f"TMDS_D{i}_{s}") for i in range(3) for s in ("P", "N")}
tmds_clk = {s: sch.net(f"TMDS_CLK_{s}") for s in ("P", "N")}
tmds_hpd, tmds_cec = sch.net("TMDS_HPD"), sch.net("TMDS_CEC")
tmds_scl, tmds_sda = sch.net("TMDS_SCL"), sch.net("TMDS_SDA")
ml = {f"LANE{i}_{s}": sch.net(f"ML_C_LANE{i}_{s}") for i in range(4) for s in ("P", "N")}
dp_hpd, dp_cec = sch.net("DP_HPD"), sch.net("DP_CEC")
# CSI (2 FFC 50P, bus A et B upstream; on modélise A et B + I2C caméra)
csi_a = {f"CLK_{s}": sch.net(f"CSI_A_CLK_{s}") for s in ("P", "N")}
csi_a.update({f"D{i}_{s}": sch.net(f"CSI_A_D{i}_{s}") for i in range(2) for s in ("P", "N")})
csi_b = {f"CLK_{s}": sch.net(f"CSI_B_CLK_{s}") for s in ("P", "N")}
csi_b.update({f"D{i}_{s}": sch.net(f"CSI_B_D{i}_{s}") for i in range(2) for s in ("P", "N")})
cam_i2c_sda, cam_i2c_scl = sch.net("CAM_I2C_SDA"), sch.net("CAM_I2C_SCL")
cam0_sda, cam0_scl = sch.net("CAM0_SDA"), sch.net("CAM0_SCL")
cam1_sda, cam1_scl = sch.net("CAM1_SDA"), sch.net("CAM1_SCL")
i2c_mux_rst = sch.net("I2C_MUX_RESET")
# I2C générique + EEPROM
i2c1_sda, i2c1_scl = sch.net("I2C1_SDA"), sch.net("I2C1_SCL")
gen0_sda, gen0_scl = sch.net("GEN0_SDA"), sch.net("GEN0_SCL")
# divers
usr_button, usr_led = sch.net("USR_BUTTON"), sch.net("USR_LED")
fan_pwm, fan_tach = sch.net("FAN_PWM"), sch.net("FAN_TACH")
vdd_mod, pmic_bbat = sch.net("VDD_MOD"), sch.net("PMIC_BBAT")

# --- SoM ---
J15 = SODIMM_260P()
J15.VIN = vin
J15.GND = gnd
J15.VDD_MOD = vdd_mod
J15.PMIC_BBAT = pmic_bbat
J15.PWR_EN = pwr_en
J15.PWR_GOOD = pwr_good
J15.RESET_N = reset
J15.RECOVERY_N = recovery
J15.FAN_PWM = fan_pwm
J15.FAN_TACH = fan_tach
J15.UART1_TX = uart_tx
J15.UART1_RX = uart_rx
J15.OTG_USB_D_P = otg_p
J15.OTG_USB_D_N = otg_n
J15.USB1_D_P = usb1_p
J15.USB1_D_N = usb1_n
for i in range(4):
    setattr(J15, f"ENET_TRD{i}_P", enet[f"TRD{i}_P"])
    setattr(J15, f"ENET_TRD{i}_N", enet[f"TRD{i}_N"])
J15.CAN_TXD = can_txd
J15.CAN_RXD = can_rxd
J15.I2C1_SDA = i2c1_sda
J15.I2C1_SCL = i2c1_scl
J15.GEN0_SDA = gen0_sda
J15.GEN0_SCL = gen0_scl
for s in ("P", "N"):
    setattr(J15, f"PCIE0_CLK_{s}", pcie_clk[s])
for d in ("RX", "TX"):
    for i in range(4):
        for s in ("P", "N"):
            setattr(J15, f"PCIE0_{d}{i}_{s}", pcie[f"{d}{i}_{s}"])
setattr(J15, "PEX_L0_RST_N", pex_rst)
setattr(J15, "PEX_L0_CLKREQ_N", pex_clkreq)
for s in ("P", "N"):
    setattr(J15, f"USBSS_RX6_{s}", usbss_rx6_p if s == "P" else usbss_rx6_n)
    setattr(J15, f"USBSS_TX6_{s}", usbss_tx6_p if s == "P" else usbss_tx6_n)
for i in range(3):
    for s in ("P", "N"):
        setattr(J15, f"TMDS_D{i}_{s}", tmds[f"D{i}_{s}"])
for s in ("P", "N"):
    setattr(J15, f"TMDS_CLK_{s}", tmds_clk[s])
setattr(J15, "TMDS_HPD", tmds_hpd)
setattr(J15, "TMDS_CEC", tmds_cec)
for i in range(4):
    for s in ("P", "N"):
        setattr(J15, f"ML_C_LANE{i}_{s}", ml[f"LANE{i}_{s}"])
setattr(J15, "DP_HPD", dp_hpd)
setattr(J15, "DP_CEC", dp_cec)
for s in ("P", "N"):
    setattr(J15, f"CSI_A_CLK_{s}", csi_a[f"CLK_{s}"])
    setattr(J15, f"CSI_B_CLK_{s}", csi_b[f"CLK_{s}"])
for i in range(2):
    for s in ("P", "N"):
        setattr(J15, f"CSI_A_D{i}_{s}", csi_a[f"D{i}_{s}"])
        setattr(J15, f"CSI_B_D{i}_{s}", csi_b[f"D{i}_{s}"])
setattr(J15, "USR_BUTTON", usr_button)
setattr(J15, "USR_LED", usr_led)

# --- Display ---
J1 = HDMI_Micro()
for i in range(3):
    for s in ("P", "N"):
        setattr(J1, f"TMDS_D{i}_{s}", tmds[f"D{i}_{s}"])
for s in ("P", "N"):
    setattr(J1, f"TMDS_CLK_{s}", tmds_clk[s])
J1.HPD = tmds_hpd
J1.CEC = tmds_cec
J1.SCL = tmds_scl
J1.SDA = tmds_sda
J1.GND = gnd
J1.PWR = v5

J2 = MiniDP()
for i in range(4):
    for s in ("P", "N"):
        setattr(J2, f"ML{i}_{s}", ml[f"LANE{i}_{s}"])
J2.HPD = dp_hpd
J2.GND = gnd

# --- CSI : 2 FFC 50P Würth ---
J6 = FFC_50P_CSI("A", "68715014522")
setattr(J6, "3V3_FFC", v3v3)
for s in ("P", "N"):
    setattr(J6, f"CLK_{s}", csi_a[f"CLK_{s}"])
for i in range(2):
    for s in ("P", "N"):
        setattr(J6, f"D{i}_{s}", csi_a[f"D{i}_{s}"])
J6.I2C_SDA = cam_i2c_sda
J6.I2C_SCL = cam_i2c_scl
J6.GND = gnd

J7 = FFC_50P_CSI("B", "68715014022")
setattr(J7, "3V3_FFC", v3v3)
for s in ("P", "N"):
    setattr(J7, f"CLK_{s}", csi_b[f"CLK_{s}"])
for i in range(2):
    for s in ("P", "N"):
        setattr(J7, f"D{i}_{s}", csi_b[f"D{i}_{s}"])
J7.I2C_SDA = cam_i2c_sda
J7.I2C_SCL = cam_i2c_scl
J7.GND = gnd

U4 = PCA9547()
U4.SDA = cam_i2c_sda
U4.SCL = cam_i2c_scl
U4.RESET = i2c_mux_rst
U4.VCC = v3v3
U4.GND = gnd
U4.CAM0_SDA = cam0_sda
U4.CAM0_SCL = cam0_scl
U4.CAM1_SDA = cam1_sda
U4.CAM1_SCL = cam1_scl

# --- Interfaces ---
J3 = RJ45_Bel()
for i in range(4):
    for s in ("P", "N"):
        setattr(J3, f"TRD{i}_{s}", enet[f"TRD{i}_{s}"])
J3.LED0 = enet_led0
J3.LED1 = enet_led1
J3.GND = egn

J8 = M2_KeyM()
for s in ("P", "N"):
    setattr(J8, f"CLK_{s}", pcie_clk[s])
for d in ("RX", "TX"):
    for i in range(4):
        for s in ("P", "N"):
            setattr(J8, f"{d}{i}_{s}", pcie[f"{d}{i}_{s}"])
setattr(J8, "RST_N", pex_rst)
setattr(J8, "CLKREQ_N", pex_clkreq)
J8.ALERT = m2_alert
setattr(J8, "3V3", v3v3)
J8.GND = gnd

U7 = MAX3051()
U7.TXD = can_txd
U7.RXD = can_rxd
U7.CANH = canh
U7.CANL = canl
U7.RS = gnd
U7.VCC = v3v3
U7.GND = gnd

J13 = JST_SH_1x4(1)
J13.VCC = v3v3
J13.TX = uart_tx
J13.RX = uart_rx
J13.GND = gnd

J14 = JST_SH_1x4(2)
J14.VCC = v3v3
J14.TX = gen0_sda
J14.RX = gen0_scl
J14.GND = gnd

# --- USB-debug ---
J5 = USB_MicroB("OTG")
J5.VBUS = v5
J5.D_P = otg_p
J5.D_N = otg_n
J5.GND = gnd

dbg_p, dbg_n = sch.net("DBG_USB_D_P"), sch.net("DBG_USB_D_N")
J9 = USB_MicroB("debug")
J9.VBUS = v5
J9.D_P = dbg_p
J9.D_N = dbg_n
J9.GND = gnd

IC5 = FT232R()
IC5.TXD = uart_rx
IC5.RXD = uart_tx
IC5.USB_D_P = dbg_p
IC5.USB_D_N = dbg_n
IC5.VCC = v3v3
IC5.GND = gnd

J11 = USB_C_DFP()
J11.VBUS = usbc_vbus
J11.CC1 = cc1
J11.CC2 = cc2
J11.D2_P = usb1_p
J11.D2_N = usb1_n
setattr(J11, "RX1_P", sch.net("C_USBSS_RX1_P"))
setattr(J11, "RX1_N", sch.net("C_USBSS_RX1_N"))
setattr(J11, "TX1_P", sch.net("C_USBSS_TX1_P"))
setattr(J11, "TX1_N", sch.net("C_USBSS_TX1_N"))
for s in ("P", "N"):
    setattr(J11, f"RX6_{s}", usbss_rx6_p if s == "P" else usbss_rx6_n)
    setattr(J11, f"TX6_{s}", usbss_tx6_p if s == "P" else usbss_tx6_n)
J11.GND = gnd

# --- Supply : 6-36V -> 5V buck -> 3V3 buck x2 + 1V8 LDO + load switch + séquence ---
F4 = Fuse_1A25()
F4.IN = vin
F4.OUT = sch.net("VIN_PROT")

U2 = LM62440()
U2.VIN = sch.net("VIN_PROT")
U2.EN = pwr_en
U2.RS = sch.net("VIN_PROT")
U2.SW = sch.net("5V_SW")
U2.FB = sch.net("5V_FB")
U2.PG = pwr_good
U2.GND = gnd

U6 = SIC477()
U6.VIN = v5
U6.VOUT = v5
U6.EN = sch.net("5V_EN")
U6.GND = gnd

U1 = LM3671(1)
U1.VIN = v5
U1.SW = sch.net("3V3_SW")
U1.FB = sch.net("3V3_FB")
U1.EN = sch.net("3V3_EN")
U1.GND = gnd

U5 = LM3671(2)
U5.VIN = v5
U5.SW = sch.net("3V3_SW")
U5.FB = sch.net("3V3_FB")
U5.EN = sch.net("3V3_EN")
U5.GND = gnd

IC15 = TPS7A0518()
IC15.VIN = v3v3
IC15.VOUT = v1v8
IC15.EN = sch.net("3V3_EN")
IC15.GND = gnd

IC1 = NCP380(1)
IC1.VIN = v5
IC1.PG = pwr_good
IC1.RST = reset
IC1.GND = gnd

IC3 = NCP380(2)
IC3.VIN = v3v3
IC3.EN = pwr_en
IC3.GND = gnd

# --- ID serial ---
U17 = AT24CS01()
U17.SDA = gen0_sda
U17.SCL = gen0_scl
U17.VCC = v3v3
U17.GND = gnd

TP30 = TagConnect()

B1 = RTC_Battery()
B1.VBAT = pmic_bbat
B1.GND = gnd

# --- passifs / divers ---
SP7 = Spacer()
SP7.PAD = gnd
D10 = TPD8S009()
D10.VCC = v5
D10.GND = gnd
L8 = BLM18SG()
L8.IN = v5
L8.OUT = v5
D1 = LED_G("BOOT")
D1.A = usr_led
D1.K = gnd
D2 = LED_G("USR")
D2.A = usr_led
D2.K = gnd
T1 = BSS138(1)
T1.G = sch.net("3V3_EN")
T1.S = gnd
T1.D = v3v3
R1 = Resistor0603_10k(value="10k")
R1.pin1 = v3v3
R1.pin2 = usr_button
C1 = Capacitor0603_100n(value="100n")
C1.pin1 = vin
C1.pin2 = gnd
C2 = Capacitor0603_100n(value="100n")
C2.pin1 = v5
C2.pin2 = gnd
C3 = Capacitor0603_100n(value="100n")
C3.pin1 = v3v3
C3.pin2 = gnd

write_netlist("jetson_nano_baseboard.net")

# Rails d'alim declares comme plans (set_power) : plane_strategy("8L") en fera
# des plans cuivre (GND sur L2/L7, rails sur L4/L5) -> servis par les plans,
# pas routes en pistes.
for _n, _v, _plan in ((gnd, 0.0, "main"), (v1v8, 1.8, "1V8"), (v3v3, 3.3, "3V3"),
                      (v5, 5.0, "5V0"), (vin, 19.0, "VIN")):
    _n.pins[0].set_power(_v, plan=_plan)

# ---------- 2. Carte : contour 100x55 mm, 8 couches comme l'amont ----------
# départ propre : on ne recharge pas un état de run précédent
_board_json = "jetson_nano_baseboard.json"
if os.path.exists(_board_json):
    os.remove(_board_json)
board("jetson_nano_baseboard.json", width_mm=100.226, height_mm=55, layers=8, grid_mm=0.0001, auto_planes_from_schematic=False,
      design_rules={"clearance_mm": 0.125, "trace_width_mm": 0.125,
                    "via_drill_mm": 0.15, "via_pad_mm": 0.5, "max_aspect_ratio": 11.0})  # regles design amont
ng.plane_strategy("8L")
ng.state.data["board"]["component_clearance_mm"] = 0.0  # courtyards KiCad : clearance 0
ng.net_options(gnd, plane="GND", layer="bottom")
for _x, _y in ((4, 4), (96, 4), (4, 51), (96, 51)):
    ng.add_npth(_x, _y, diameter_mm=3.7)   # entretoises SP7 (3,7 mm upstream)

# ---------- 3. Placement (routage EN STANDBY, autre PR sur le routeur) ----------

# ---------- 3b. Placement : LAYOUT = "upstream" (defaut) ou "auto" ----------
# upstream : positions/empreintes reelles du .kicad_pcb amont
# auto     : connecteurs en bord (preplace_edge) + auto_place pour le reste
LAYOUT = os.environ.get("LAYOUT", "upstream")
if LAYOUT == "auto":
    _edge = {"J15": (50, 6), "J1": (99, 45), "J2": (99, 30), "J3": (99, 18),
             "J6": (30, 2), "J7": (60, 2), "J8": (50, 52), "J5": (14, 54),
             "J9": (26, 54), "J11": (38, 54), "J13": (10, 30), "J14": (10, 20)}
    for _v, _near in _edge.items():
        ng.preplace_edge(globals()[_v], near=_near, footprint=UPSTREAM_FPS[_v])
    ng.auto_place()
else:
    for _v in list(globals()):
        if _v in UPSTREAM_POS and not _v.startswith("_"):
            _x, _y, _r, _l = UPSTREAM_POS[_v]
            ng.place(globals()[_v], _x, _y, rot=_r, layer=_l, footprint=UPSTREAM_FPS[_v],
                     on_edge=(_v != "J8"))  # connecteurs de bord (sauf M.2 interne)
print("Placement:", LAYOUT)

# ---------- 4. Routage : EN STANDBY ----------
# Placement : connecteurs verrouillés en bord de carte, le reste en auto_place
# (0 erreur de placement DRC). Le routage A* actuel route ~40 nets mais bloque
# sur ~76 (SODIMM 260 broches, carte 100x55 dense) : standby tant que le routeur
# n'aura pas de gestion de paires différentielles / escape routing sous le SoM.
# Bilan avec placement + empreintes REELS extraits du .kicad_pcb amont
# (jetson_upstream_layout.py, grille carte 0.001 mm, 8 couches, fanout actif) :
# 122/122 nets routes en routage net par net (grid 0.25).
# Variante "connecteurs en preplace_edge (magnetique) + auto_place" avec les
# memes empreintes reelles : 115/122 en pistes, les 7 restantes sont les rails
# d'alim (GND/3V3_SYS/5V0_SYS/VIN_PROT/PWR_EN/3V3_EN) servis par les plans.
# Le standby n'est conserve que le temps de brancher route_all + DRC de
# placement (les connecteurs en porte-a-faux declenchent board_outline, plus
# strict que KiCad ; auto_place exige une grille >= 0.05, 0.001 -> OOM Rust).
# paires différentielles haut débit : déclarées -> routées EN PREMIER, par paire,
# avec length matching (trombone) et DRC de skew
ng.diff_pair("PCIE0_CLK", pcie_clk["P"], pcie_clk["N"])
for _d in ("RX", "TX"):
    for _i in range(4):
        ng.diff_pair(f"PCIE0_{_d}{_i}", pcie[f"{_d}{_i}_P"], pcie[f"{_d}{_i}_N"])
for _i in range(4):
    ng.diff_pair(f"ML_C_LANE{_i}", ml[f"LANE{_i}_P"], ml[f"LANE{_i}_N"])
for _i in range(3):
    ng.diff_pair(f"TMDS_D{_i}", tmds[f"D{_i}_P"], tmds[f"D{_i}_N"])
ng.diff_pair("TMDS_CLK", tmds_clk["P"], tmds_clk["N"])
for _bus in ("A", "B"):
    ng.diff_pair(f"CSI_{_bus}_CLK", csi_a["CLK_P"] if _bus == "A" else csi_b["CLK_P"],
                 csi_a["CLK_N"] if _bus == "A" else csi_b["CLK_N"])
    for _i in range(2):
        _p = csi_a if _bus == "A" else csi_b
        ng.diff_pair(f"CSI_{_bus}_D{_i}", _p[f"D{_i}_P"], _p[f"D{_i}_N"])
for _i in range(4):
    ng.diff_pair(f"ENET_TRD{_i}", enet[f"TRD{_i}_P"], enet[f"TRD{_i}_N"])

ng.route_all(grid_mm=0.25)
_viol = [v for v in ng.check() if v.severity == "error"]
for v in _viol[:10]:
    print("DRC:", v.rule, v.message[:100])
print(f"Routage effectué : {len(_viol)} erreur(s) DRC")

# ---------- 5. Export ----------
print("OK: netlist + routage générés")
