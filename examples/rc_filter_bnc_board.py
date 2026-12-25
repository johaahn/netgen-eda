"""Filtre RC BNC : schéma -> netlist -> carte (contexte courant) -> routage -> DRC
-> Gerber, en un seul script. Aucun objet à traîner : comme display()/write_netlist(),
la carte courante est implicite (board(...) puis preplace/route_all/check/gerber).

Lancer depuis examples/ :  PYTHONPATH=.. python rc_filter_bnc_board.py
"""

from netgen_eda import display, new_schematic, write_netlist
import netgen_eda.board as brd

from userlib.connectors import BNC
from userlib.parts import Capacitor0603_100n, Resistor0603_10k

# ---------- 1. Schéma + netlist (d'abord) ----------
new_schematic("rc_filter_bnc")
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

display()
write_netlist("rc_filter_bnc.net")   # netlist générée avant toute la carte

# ---------- 2. Carte du contexte courant ----------
brd.board("rc_filter_bnc_board.json", width_mm=50, height_mm=30)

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

# options par net
brd.net_options("SIG_IN",  width_mm=0.3, length_group="BUS")
brd.net_options("SIG_OUT", width_mm=0.3, length_group="BUS")
brd.net_options("GND", plane="AGND", layer="bottom")

# connecteurs fixés, le reste en placement automatique
brd.preplace("J1", 5, 15, footprint=bnc_in_fp)
brd.preplace("J2", 45, 15, footprint=bnc_out_fp)
brd.auto_place(footprints={"R1": r_fp, "C1": c_fp})

# vias de descente des pads GND vers le plan AGND (calculés depuis le placement)
from netgen_eda.board.drc import _pad_positions
gnd_vias = [
    {"x": pad["x"], "y": pad["y"], "drill_mm": 0.3, "pad_mm": 0.6}
    for ref, entry in brd.current_board().state.data["placement"].items()
    for pad in _pad_positions(ref, entry) if pad["net"] == "GND"
]
brd.route_net("GND", vias=gnd_vias)

# ---------- 3. Routage + vérif + Gerber ----------
brd.route_all(grid_mm=0.5)
# length matching du groupe BUS : allonge le net le plus court (trombone)
from netgen_eda.board import add_trombone, net_length_mm
bus = brd.current_board().state.data["rules"]["length_groups"][0]
lengths = {n: net_length_mm(brd.current_board().state, n) for n in bus["nets"]}
shortest = min(lengths, key=lengths.get)
if lengths[max(lengths, key=lengths.get)] - lengths[shortest] > bus["tolerance_mm"]:
    add_trombone(brd.current_board().state, shortest,
                 lengths[max(lengths, key=lengths.get)] - lengths[shortest])
violations = brd.check()
for v in violations:
    print("DRC:", v.rule, v.message)

if not violations:
    brd.checkpoint("routed_v1")
    brd.gerber("gerber/")
    brd.save()
    print("OK: netlist + gerber générés")
