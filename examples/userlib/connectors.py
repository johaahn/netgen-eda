from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType


class BNC(Component):
    ref_prefix = "J"
    def __init__(self, role="input"):
        signal_type = IOType.OUTPUT if role == "input" else IOType.INPUT
        super().__init__(
            ios=[
                IO("signal", signal_type, number="1"),
                IO("shield", IOType.GROUND, number="2"),
            ],
            value=f"BNC {role}",
            footprint="BNC_Amphenol_031-0107",
            mpns=["031-0107", "5227161-1"],
        )
        self.role = role


class Alim2P(Component):
    ref_prefix = "J"
    def __init__(self):
        super().__init__(
            ios=[
                IO("pin1", IOType.PASSIVE, number="1"),
                IO("pin2", IOType.PASSIVE, number="2"),
            ],
            value="bornier alim 2P",
            footprint="TerminalBlock_2P_5.08mm",
            mpns=["282834-2", "691102710002"],
        )


class Header3P(Component):
    ref_prefix = "J"
    def __init__(self):
        super().__init__(
            ios=[
                IO("TX", IOType.INPUT, number="1"),
                IO("RX", IOType.OUTPUT, number="2"),
                IO("GND", IOType.GROUND, number="3"),
            ],
            value="header 3P 2.54mm",
            footprint="PinHeader_1x03_P2.54mm",
            mpns=["M20-9990345", "61300311121"],
        )
