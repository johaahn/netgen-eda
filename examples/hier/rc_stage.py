"""Under-design RC, in its propre file : components of base + builder.
Imported by power_stage.py (object hierarchical) then by hierarchical_demo.py.
"""

from pcbc import Component, IO, IOType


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
    """Construit the stage RC (R serial + C towards ground) in the schematic current."""
    r = Resistor(vin, vout)
    c = Capacitor(vout, gnd)
    return r, c
