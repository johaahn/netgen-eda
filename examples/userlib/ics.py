from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603, Capacitor0805


class ADA4004_2(Component):
    ref_prefix = "U"
    def __init__(self):
        super().__init__(
            ios=[
                IO("OUT1", IOType.OUTPUT, number="1"),
                IO("IN1M", IOType.INPUT, number="2"),
                IO("IN1P", IOType.INPUT, number="3"),
                IO("VSS", IOType.GROUND, number="4"),
                IO("IN2P", IOType.INPUT, number="5"),
                IO("IN2M", IOType.INPUT, number="6"),
                IO("OUT2", IOType.OUTPUT, number="7"),
                IO("VCC", IOType.POWER, number="8"),
            ],
            value="ADA4004-2",
            footprint="SOIC-8_3.9x4.9mm_P1.27mm",
            mpns=["ADA4004-2BRZ"],
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        c1 = Capacitor0603(value="100n", tol="10%", vrating="50V")
        c2 = Capacitor0805(value="10u", tol="20%", vrating="25V")
        for c in (c1, c2):
            c.pin1 = instance.VCC
            c.pin2 = instance.VSS
        return instance
