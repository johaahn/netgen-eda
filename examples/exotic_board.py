"""Carte en forme de L avec trous de fixation non métallisés (NPTH).

Schéma -> netlist -> carte à contour polygonal + NPTH -> routage -> DRC -> Gerber.

Lancer depuis examples/ :  PYTHONPATH=.. python exotic_board.py
Ou par étages :  PYTHONPATH=.. python -m pcbc exotic_board.py
Produit : out/exotic/ (board.json, F.Cu/B.Cu/Edge.Cuts.gbr, drill.drl, board.svg)
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda import board, new_schematic, write_netlist
import netgen_eda as ng
from netgen_eda.board import render_svg, current_board
from pcbc import design, placement, routing

from userlib.parts import Capacitor0603_100n, Resistor0603_10k

OUT = os.path.join("out", "exotic")  # relatif au cwd, comme rc_filter_bnc_board.py

R1 = C1 = None


@design
def exotic_design():
    global R1, C1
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


@placement
def exotic_placement():
    # carte en L avec coin supérieur gauche en quart de cercle (arc), découpe interne
    # (encoche de connecteur) et trous NPTH ; width/height = boîte englobante
    board("exotic_board.json", width_mm=50, height_mm=50,
          outline=[[10, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50], [0, 10],
                   {"arc": {"to": [10, 0], "center": [0, 0], "clockwise": True}}])
    ng.add_cutout([[38, 42], [46, 42], [46, 48], [38, 48]])  # encoche interne (Edge.Cuts)
    ng.add_npth(5, 45, diameter_mm=3.2)                     # trou de fixation M3 (rond)
    ng.add_npth(45, 5, diameter_mm=3.2)
    ng.add_npth_slot(25, 40, width_mm=3.0, length_mm=12.0, angle=0)  # slot oblong
    ng.add_npth(40, 20, shape={"type": "polygon",            # trou de forme libre
                               "points": [[-2, -2], [2, -2], [0, 2]]})
    ng.preplace(R1, x=12, y=12)
    ng.preplace(C1, x=30, y=20)


@routing
def exotic_routing():
    ng.route_all()
    violations = ng.check()
    print("DRC:", violations if violations else "clean")

    os.makedirs(OUT, exist_ok=True)
    ng.gerber(OUT)
    ng.ipc2581(os.path.join(OUT, "board.xml"))
    ng.kicad_pcb(os.path.join(OUT, "board.kicad_pcb"))
    render_svg(current_board().state, os.path.join(OUT, "board.svg"))
    print("export dans", OUT)


def main():
    exotic_design()
    exotic_placement()
    exotic_routing()


if __name__ == "__main__":
    main()
