"""Objet hiérarchique PowerStage : agrège le sous-design RC (rc_stage.py,
fichier séparé) + un condensateur de découplage, et expose des broches agrégées.
"""

from netgen_eda import Component, IO, IOType

from rc_stage import build_rc_stage


class DecouplingCap(Component):
    ref_prefix = "C"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


class PowerStage:
    """Composant hiérarchique : contient les composants du sous-design RC
    (définis dans rc_stage.py) plus son propre condensateur de découplage."""

    def __init__(self, vin, vout, gnd):
        self.vin = vin
        self.vout = vout
        self.gnd = gnd
        self.rc_r, self.rc_c = build_rc_stage(vin, vout, gnd)
        self.cdec = DecouplingCap(vin, gnd)

    @property
    def components(self):
        return [self.rc_r, self.rc_c, self.cdec]
