"""Démo e2e d'un design hiérarchique multi-fichiers, formalisme marqueurs :
le fichier racine et chaque composant hiérarchique (power_stage.py, rc_stage.py)
déclarent leurs étapes via @design / @placement / @routing. Le runner pcbc
découvre les marqueurs de TOUS les fichiers du design et les exécute stage par
stage (design, puis placement, puis routing), racine d'abord.

Toutes les consignes passent par des OBJETS (Net, NetGroup, DiffPair,
Component) ; les noms hiérarchiques en slashes ("STAGE1/VMID", "STAGE1/RC/N1")
ne sont dérivés que pour la netlist/le debug/le Gerber, et servent de clé de
lookup via `sch.find("STAGE1/VIN")` pour surcharger une consigne depuis le parent.

Run from examples/hier/ :  PYTHONPATH=../.. python hierarchical_demo.py
Or by stages :  PYTHONPATH=../.. python -m pcbc hierarchical_demo.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pcbc as ng
from pcbc import Component, IO, IOType, new_schematic, write_netlist
from pcbc import design, placement, routing

import power_stage
from power_stage import PowerStage


class J(Component):
    ref_prefix = "J"

    def __init__(self, a, dp, dm):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("DP", IOType.PASSIVE, number="2"),
                              IO("DM", IOType.PASSIVE, number="3")])
        self.A = a
        self.DP = dp
        self.DM = dm


@design
def hier_design():
    sch = new_schematic("hierarchical_demo")
    with sch.sheet("STAGE1"):                  # feuille du stage hiérarchique
        vin = sch.net("VIN")                   # -> "STAGE1/VIN"
        vout = sch.net("VOUT")
        gnd = sch.net("GND")
        dp = sch.net("DP")                     # -> "STAGE1/DP"
        dm = sch.net("DM")
        power_stage.stage = PowerStage(vin, vout, gnd)
        usb = sch.diff_pair(dp, dm)            # paire différentielle = objet
        usb.impedance = 90.0
        usb.gap_mm = 0.15
        power_stage.stage.usb = usb
        j1 = J(vin, dp, dm)
        power_stage.stage.j1 = j1
    # surcharge d'une consigne depuis le parent, par lookup hiérarchique :
    sch.find("STAGE1/VIN").width_mm = 1.0     # le parent écrase la consigne du fils


@placement
def hier_placement():
    ng.board("hier_board.json", width_mm=30, height_mm=15, layers=2, grid_mm=0.1)

    def rfp(a, b):
        return {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": a, "x": -0.95, "y": 0, "size_mm": 0.8},
            {"net": b, "x": 0.95, "y": 0, "size_mm": 0.8},
        ]}
    def jfp(a, b, c):
        return {"w_mm": 6, "h_mm": 2, "pads": [
            {"net": a, "x": -2, "y": 0, "size_mm": 1.2},
            {"net": b, "x": 0, "y": 0, "size_mm": 1.2},
            {"net": c, "x": 2, "y": 0, "size_mm": 1.2},
        ]}
    stage = power_stage.stage
    stage.j1.preplace(3, 7, footprint=jfp(stage.vin, stage.usb.net_p, stage.usb.net_m))
    ng.auto_place()


@routing
def hier_routing():
    stage = power_stage.stage
    ng.priority(stage.usb)                      # objet DiffPair
    stage.usb.route()                           # DP + DM + trombone
    ng.route_all(grid_mm=0.5)                  # découvre groupes/paires par objet
    viol = ng.check()
    errors = [v for v in viol if v.severity == "error"]
    print("DRC: %d erreur(s)" % len(errors))
    for v in errors[:10]:
        print("  ", v.severity, v.rule, v.net, v.message[:80])
    assert not errors, "la démo hiérarchique doit finir sans erreur DRC"
    print("OK: démo hiérarchique multi-fichiers sans erreur")


def main():
    # même ordre que le runner : stage par stage, racine puis sous-modules
    hier_design()
    power_stage.power_stage_design()
    write_netlist("hier.net")   # après tous les @design
    hier_placement()
    power_stage.power_stage_placement()
    hier_routing()
    power_stage.power_stage_routing()


if __name__ == "__main__":
    main()
