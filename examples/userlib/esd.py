from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType


class TVS_2CH(Component):
    ref_prefix = "D"
    def __init__(self):
        super().__init__(
            ios=[
                IO("IO1", IOType.PASSIVE, number="1"),
                IO("GND", IOType.GROUND, number="2"),
                IO("IO2", IOType.PASSIVE, number="3"),
            ],
            value="TVS 2 canaux 5V (ESD)",
            footprint="SOT-23-6",
            mpns=["USBLC6-2SC6", "USBLC6-2SC6Y", "SP0502BAHTG"],
        )
