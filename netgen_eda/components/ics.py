from ..core.component import Component
from ..core.io import IO, IOType
from .passives import Capacitor


class MCU(Component):
    ref_prefix = "U"

    def __init__(self, **kw):
        super().__init__(
            ios=[
                IO("VDD", IOType.POWER, number="1"),
                IO("VSS", IOType.GROUND, number="2"),
            ],
            **kw,
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        c = Capacitor(value="100n", tol="10%")
        c.pin1 = instance.VDD
        c.pin2 = instance.VSS
        return instance


class Regulator(Component):
    ref_prefix = "U"

    def __init__(self, **kw):
        super().__init__(
            ios=[
                IO("VIN", IOType.POWER, number="1"),
                IO("GND", IOType.GROUND, number="2"),
                IO("VOUT", IOType.POWER, number="3"),
            ],
            **kw,
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        cin = Capacitor(value="1u", tol="20%")
        cout = Capacitor(value="1u", tol="20%")
        cin.pin1 = instance.VIN
        cin.pin2 = instance.GND
        cout.pin1 = instance.VOUT
        cout.pin2 = instance.GND
        return instance
