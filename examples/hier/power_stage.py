"""Object hierarchical PowerStage : aggregates the under-design RC (rc_stage.py,
file separated) + a capacitor of decoupling, and expose of pins aggregated.
"""

from pcbc import Component, IO, IOType

from rc_stage import build_rc_stage


class DecouplingCap(Component):
    ref_prefix = "C"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


class PowerStage:
    """Component hierarchical : contient components of under-design RC
    (defined in rc_stage.py) more its propre capacitor of decoupling."""

    def __init__(self, vin, vout, gnd):
        self.vin = vin
        self.vout = vout
        self.gnd = gnd
        self.rc_r, self.rc_c = build_rc_stage(vin, vout, gnd)
        self.cdec = DecouplingCap(vin, gnd)

    @property
    def components(self):
        return [self.rc_r, self.rc_c, self.cdec]
