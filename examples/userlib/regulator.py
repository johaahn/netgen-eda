from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603, Capacitor0805


class LDO_3V3(Component):
    ref_prefix = "U"
    def __init__(self, current_ma_max=200):
        super().__init__(
            ios=[
                IO("VIN", IOType.POWER, number="1"),
                IO("GND", IOType.GROUND, number="2"),
                IO("VOUT", IOType.POWER, number="3"),
            ],
            value="LDO 3.3V 200mA",
            footprint="SOT-23-5",
            current_ma_max=current_ma_max,
            mpns=["XC6206P332MR-G", "AP2112K-3.3", "LDL1117S33R"],
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        cin = Capacitor0805(value="1u", tol="20%", vrating="16V")
        cout = Capacitor0603(value="1u", tol="20%", vrating="16V")
        cin.pin1 = instance.VIN
        cin.pin2 = instance.GND
        cout.pin1 = instance.VOUT
        cout.pin2 = instance.GND
        return instance
