"""Carte en forme de L avec trous de fixation non métallisés (NPTH).

Schéma -> netlist -> carte à contour polygonal + NPTH -> routage -> DRC -> Gerber.

Lancer depuis examples/ :  PYTHONPATH=.. python exotic_board.py
Produit : out/exotic/ (board.json, F.Cu/B.Cu/Edge.Cuts.gbr, drill.drl, board.svg)
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda import board, new_schematic, write_netlist
import netgen_eda as ng
from netgen_eda.board import render_svg, current_board

from userlib.parts import Capacitor0603_100n, Resistor0603_10k

OUT = os.path.join(os.path.dirname(__file__), "out", "exotic")

# ---------- 1. Schéma + netlist ----------
sch = new_schematic("exotic_board")
R1 = Resistor0603_10k(value="10k")
C1 = Capacitor0603_100n(value="100n")
gnd = sch.net("GND")
sig = sch.net("SIG")
R1.pin1 = sig
R1.pin2 = gnd
C1.pin1 = sig
C1.pin2 = gnd
write_netlist("exotic.net")

# ---------- 2. Carte à contour exotique + trous non métallisés ----------
# carte en L : coin bas-droite coupé ; width/height = boîte englobante
board("exotic_board.json", width_mm=50, height_mm=50,
      outline=[[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
ng.add_npth(5, 5, diameter_mm=3.2)                       # trou de fixation M3 (rond)
ng.add_npth(45, 5, diameter_mm=3.2)
ng.add_npth_slot(25, 40, width_mm=3.0, length_mm=12.0, angle=0)  # slot oblong
ng.add_npth(40, 40, shape={"type": "polygon",            # découpe polygonale
                           "points": [[-2, -2], [2, -2], [0, 2]]})

# ---------- 3. Placement + routage ----------
ng.preplace(R1, x=12, y=12)
ng.preplace(C1, x=30, y=20)
ng.route_all()
violations = ng.check()
print("DRC:", violations if violations else "clean")

# ---------- 4. Export ----------
os.makedirs(OUT, exist_ok=True)
ng.gerber(OUT)
render_svg(current_board().state, os.path.join(OUT, "board.svg"))
print("export dans", OUT)
