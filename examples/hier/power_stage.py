"""Composant hiérarchique PowerStage : mêmes marqueurs @design/@placement/@routing
que le fichier racine. Les consignes (groupe de nets, attributs de fils) sont
posées sur des OBJETS, dans ce fichier, relativement à la feuille "STAGE1"
ouverte par le design racine. Aucun nom de net en string dans l'API.

Importé par hierarchical_demo.py ; exécuté par le runner pcbc (qui découvre
les marqueurs de tous les fichiers du design, stage par stage).
"""

import pcbc as ng
from pcbc import Component, IO, IOType, current_schematic, design, placement, routing

from rc_stage import build_rc_stage


class DecouplingCap(Component):
    ref_prefix = "C"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


class PowerStage:
    """Conteneur d'objets hiérarchique : les nets/groupes/paires sont des objets
    partagés avec le design racine (posés ici, surchargables depuis le parent
    via `sch.find("STAGE1/VIN")`)."""

    def __init__(self, vin, vout, gnd, sheet_name="STAGE1"):
        self.vin = vin
        self.vout = vout
        self.gnd = gnd
        self.sheet_name = sheet_name  # la feuille est rouverte par notre @design
        self.power = None      # objet NetGroup, créé au stage design
        self.rc_r = self.rc_c = None
        self.cdec = None


stage = None   # instance posée par le @design racine
power = None   # objet groupe du stage


@design
def power_stage_design():
    """Consignes du stage, relatives à sa feuille (rouverte ici)."""
    global power
    sch = current_schematic()
    with sch.sheet(stage.sheet_name):          # feuille "STAGE1"
        power = sch.group("POWER")            # groupe objet (label = lookup/debug)
        power.add(stage.vin, stage.vout, stage.gnd)
        power.width_mm = 0.8                  # consignes posées sur le groupe
        power.clearance_mm = 0.4
        stage.vin.current_a = 1.0             # consigne directe on the fil (objet Net)
        stage.vin.voltage_v = 24.0
        stage.rc_r, stage.rc_c = build_rc_stage(stage.vin, stage.vout, stage.gnd)
        stage.cdec = DecouplingCap(stage.vin, stage.gnd)
    # netlist écrite en fin de stage design (après le @design racine)
    from pcbc import write_netlist as _wn
    _wn("hier.net")


def _rfp(a, b):
    return {"w_mm": 2, "h_mm": 1, "pads": [
        {"net": a, "x": -0.95, "y": 0, "size_mm": 0.8},
        {"net": b, "x": 0.95, "y": 0, "size_mm": 0.8},
    ]}


@placement
def power_stage_placement():
    """Placement des composants du stage (objets Component, coordonnées absolues,
    composables via les autres composants ex. `C.place(R1.x + 2, R1.y)`)."""
    stage.rc_r.place(12, 7, footprint=_rfp(stage.vin, stage.vout))
    stage.rc_c.place(20, 7, footprint=_rfp(stage.vout, stage.gnd))
    stage.cdec.place(12, 3, footprint=_rfp(stage.vin, stage.gnd))
    stage.cdec.near(stage.rc_r, max_mm=4.5)   # proximité entre objets


@routing
def power_stage_routing():
    # le groupe objet est déjà pris en compte par ng.route_all() (découverte par
    # sch.groups) ; on peut aussi router le groupe explicitement :
    if power is not None and not ng.current_board().state.data["routing"]["nets"]:
        power.route()                         # route tous les nets du groupe (objets)
