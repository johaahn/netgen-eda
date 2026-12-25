from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType


class USBC(Component):
    ref_prefix = "J"
    def __init__(self):
        super().__init__(
            ios=[
                IO("VBUS", IOType.PASSIVE, number="A4"),
                IO("GND", IOType.PASSIVE, number="A1"),
                IO("CC", IOType.PASSIVE, number="A5"),
                IO("DP", IOType.PASSIVE, number="A6"),
                IO("DM", IOType.PASSIVE, number="A7"),
            ],
            value="USB-C 16P",
            footprint="USB_C_Receptacle_GCT_USB4085",
            mpns=["USB4085-GF-A", "USB4105-GF-A", "TYPE-C-31-M-12"],
        )
