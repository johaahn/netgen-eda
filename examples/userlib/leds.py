from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType


class WS2812B(Component):
    ref_prefix = "D"
    def __init__(self, current_ma=5, current_ma_max=40):
        super().__init__(
            ios=[
                IO("DIN", IOType.INPUT, number="4"),
                IO("DOUT", IOType.OUTPUT, number="2"),
                IO("VDD", IOType.POWER, number="1"),
                IO("GND", IOType.GROUND, number="3"),
            ],
            value="WS2812B RGB 5050",
            footprint="LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
            current_ma=current_ma,
            current_ma_max=current_ma_max,
            mpns=["WS2812B", "IN-PI05FCH", "APA102-2020"],
        )
