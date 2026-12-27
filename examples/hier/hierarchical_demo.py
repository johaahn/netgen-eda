"""Démo e2e d'un design hiérarchique multi-fichiers : le design parent importe
l'objet hiérarchique PowerStage (power_stage.py), qui lui-même importe le
sous-design RC (rc_stage.py).

Lancer depuis examples/hier/ :  PYTHONPATH=../.. python hierarchical_demo.py
Ou par étages :  PYTHONPATH=../.. python -m pcbc hierarchical_demo.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import netgen_eda as ng
from netgen_eda import Component, IO, IOType, new_schematic, write_netlist
from pcbc import design, placement, routing

from power_stage import PowerStage


class J(Component):
    ref_prefix = "J"

    def __init__(self, a):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1")])
        self.A = a


stage = None
J1 = None


@design
def hier_design():
    global stage, J1
    sch = new_schematic("hierarchical_demo")
    vin = sch.net("VIN")
    vout = sch.net("VOUT")
    gnd = sch.net("GND")
    stage = PowerStage(vin, vout, gnd)   # objet hiérarchique, 2 fichiers amont
    J1 = J(vin)
    write_netlist("hier.net")


@placement
def hier_placement():
    ng.board("hier_board.json", width_mm=30, height_mm=15, layers=2)

    def rfp(a, b):
        return {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": a, "x": -0.95, "y": 0, "size_mm": 0.8},
            {"net": b, "x": 0.95, "y": 0, "size_mm": 0.8},
        ]}
    jfp = lambda net: {"w_mm": 2, "h_mm": 2,
                      "pads": [{"net": net, "x": 0, "y": 0, "size_mm": 1.2}]}
    ng.preplace("J1", 3, 7, footprint=jfp("VIN"))
    ng.preplace("R1", 12, 7, footprint=rfp("VIN", "VOUT"))
    ng.preplace("C1", 20, 7, footprint=rfp("VOUT", "GND"))
    ng.preplace("C2", 12, 3, footprint=rfp("VIN", "GND"))


@routing
def hier_routing():
    ng.route_all(grid_mm=0.5)
    viol = ng.check()
    errors = [v for v in viol if v.severity == "error"]
    print("DRC: %d erreur(s)" % len(errors))
    for v in errors[:10]:
        print("  ", v.severity, v.rule, v.net, v.message[:80])
    assert not errors, "le demo hiérarchique doit finir sans erreur DRC"
    print("OK: demo hiérarchique multi-fichiers sans erreur")


def main():
    hier_design()
    hier_placement()
    hier_routing()


if __name__ == "__main__":
    main()
