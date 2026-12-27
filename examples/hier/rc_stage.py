"""Sous-design RC, dans son propre fichier : composants de base + builder.
Importé par power_stage.py (objet hiérarchique) puis par hierarchical_demo.py.
"""

from netgen_eda import Component, IO, IOType


class Resistor(Component):
    ref_prefix = "R"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


class Capacitor(Component):
    ref_prefix = "C"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


def build_rc_stage(vin, vout, gnd):
    """Construit l'étage RC (R série + C vers la masse) dans le schéma courant."""
    r = Resistor(vin, vout)
    c = Capacitor(vout, gnd)
    return r, c
