from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603, Capacitor0805_10u


class STM32L053(Component):
    ref_prefix = "U"
    def __init__(self, current_ma=4, current_ma_max=10):
        super().__init__(
            ios=[
                IO("VBAT", IOType.POWER, number="1"),
                IO("NRST", IOType.INPUT, number="7"),
                IO("VSS", IOType.GROUND, number="8"),
                IO("VDD", IOType.POWER, number="9"),
                IO("PA0", IOType.OUTPUT, number="10"),
                IO("PA1", IOType.NC, number="11"),
                IO("USART2_TX", IOType.OUTPUT, number="12"),
                IO("USART2_RX", IOType.INPUT, number="13"),
                IO("PA4", IOType.NC, number="14"),
                IO("PA5", IOType.NC, number="15"),
                IO("PA6", IOType.NC, number="16"),
                IO("PA7", IOType.NC, number="17"),
                IO("PB0", IOType.NC, number="18"),
                IO("PB1", IOType.NC, number="19"),
                IO("PB2", IOType.NC, number="20"),
                IO("VSS2", IOType.GROUND, number="21"),
                IO("VDD2", IOType.POWER, number="22"),
                IO("PB10", IOType.NC, number="23"),
                IO("PA8", IOType.NC, number="29"),
                IO("PA9", IOType.NC, number="30"),
                IO("PA10", IOType.NC, number="31"),
                IO("PA11", IOType.NC, number="32"),
            ],
            value="STM32L053C8T6",
            footprint="LQFP-48_7x7mm_P0.8mm",
            current_ma=current_ma,
            current_ma_max=current_ma_max,
            mpns=["STM32L053C8T6", "STM32L053C8T6TR"],
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        c1 = Capacitor0603(value="100n", tol="10%", vrating="16V")
        c2 = Capacitor0603(value="100n", tol="10%", vrating="16V")
        c3 = Capacitor0805_10u(value="4.7u", tol="20%", vrating="16V")
        for c in (c1, c2):
            c.pin1 = instance.VDD
            c.pin2 = instance.VSS
        c3.pin1 = instance.VDD
        c3.pin2 = instance.VSS2
        return instance
