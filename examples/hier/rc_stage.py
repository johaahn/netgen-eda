"""Sous-design RC, dans son propre fichier, appelé par le @design de
power_stage.py (mêmes marqueurs côté racine). La feuille "RC" est imbriquée
sous "STAGE1" : les nets créés ici ont un nom dérivé "STAGE1/RC/..."
(debug/netlist/Gerber only).
"""

from pcbc import Component, IO, IOType, current_schematic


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
    """Construit le stage RC (R série + C vers la masse) ; consignes du groupe
    "RC_SIG" posées dans la sous-feuille "RC" (relative à ce fichier)."""
    sch = current_schematic()
    with sch.sheet("RC"):                     # sous-feuille -> "STAGE1/RC"
        sig = sch.group("RC_SIG")
        sig.add(vout)                         # vout devient "STAGE1/VOUT" côté racine
        sig.width_mm = 0.25                   # consigne de groupe relative à cette feuille
    r = Resistor(vin, vout)
    c = Capacitor(vout, gnd)
    return r, c
