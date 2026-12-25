"""Filtre RC BNC : schéma + carte + netlist + Gerber en un seul script.

Lancer depuis examples/ :  PYTHONPATH=.. python rc_filter_bnc_board.py
"""

from netgen_eda import new_schematic, write_netlist
from netgen_eda.board import project

from userlib.connectors import BNC
from userlib.parts import Capacitor0603_100n, Resistor0603_10k

# ---------- 1. Schéma (netlist) ----------
sch = new_schematic("rc_filter_bnc")
J1 = BNC(role="input")
J2 = BNC(role="output")
R1 = Resistor0603_10k(value="10k")
C1 = Capacitor0603_100n(value="100n")
J1.signal = "SIG_IN"
R1.pin1 = "SIG_IN"
R1.pin2 = "SIG_OUT"
J2.signal = "SIG_OUT"
C1.pin1 = "SIG_OUT"
C1.pin2 = "GND"
J1.shield = "GND"
J2.shield = "GND"

# ---------- 2. Carte (mêmes composants, contexte courant) ----------
b = project(sch, "rc_filter_bnc_board.json", width_mm=50, height_mm=30)

# empreintes géométriques minimales (pads nommés comme les nets du schéma)
bnc_in_fp = {"w_mm": 8, "h_mm": 8, "pads": [
    {"net": "SIG_IN", "x": 0, "y": -3, "size_mm": 1.6},
    {"net": "GND", "x": 0, "y": 3, "size_mm": 1.6},
]}
bnc_out_fp = {"w_mm": 8, "h_mm": 8, "pads": [
    {"net": "SIG_OUT", "x": 0, "y": -3, "size_mm": 1.6},
    {"net": "GND", "x": 0, "y": 3, "size_mm": 1.6},
]}
r_fp = {"w_mm": 2, "h_mm": 1, "pads": [
    {"net": "SIG_IN", "x": -0.95, "y": 0, "size_mm": 0.8},
    {"net": "SIG_OUT", "x": 0.95, "y": 0, "size_mm": 0.8},
]}
c_fp = {"w_mm": 2, "h_mm": 1, "pads": [
    {"net": "SIG_OUT", "x": -0.95, "y": 0, "size_mm": 0.8},
    {"net": "GND", "x": 0.95, "y": 0, "size_mm": 0.8},
]}

b.preplace("J1", 5, 15, footprint=bnc_in_fp)    # connecteurs fixés
b.preplace("J2", 45, 15, footprint=bnc_out_fp)
b.auto_place(footprints={"R1": r_fp, "C1": c_fp})    # R1/C1 placés automatiquement

# plan de masse pleine carte (GND déclaré dans le schéma)
b.add_plane("AGND", "GND", layer="bottom")
# vias de descente des pads GND (top) vers le plan AGND (bottom), calculés depuis le placement
from netgen_eda.board.drc import _pad_positions
gnd_vias = [
    {"x": pad["x"], "y": pad["y"], "drill_mm": 0.3, "pad_mm": 0.6}
    for ref, entry in b.state.data["placement"].items()
    for pad in _pad_positions(ref, entry) if pad["net"] == "GND"
]
b.state.route_net("GND", vias=gnd_vias)

# ---------- 3. Routage + vérif + exports ----------
b.route_all(grid_mm=0.5)
violations = b.check()
for v in violations:
    print("DRC:", v.rule, v.message)

write_netlist("rc_filter_bnc.net")
if not violations:
    b.checkpoint("routed_v1")
    b.gerber("gerber/")
    b.state.save()
    print("OK: netlist + gerber générés")
