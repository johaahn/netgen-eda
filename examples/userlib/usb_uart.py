from netgen_eda.core.component import Component
from netgen_eda.core.io import IO, IOType

from userlib.parts import Capacitor0603


class FT232(Component):
    ref_prefix = "U"
    def __init__(self, current_ma=15, current_ma_max=30):
        super().__init__(
            ios=[
                IO("VCCIO", IOType.POWER, number="1"),
                IO("USBDM", IOType.PASSIVE, number="16"),
                IO("USBDP", IOType.PASSIVE, number="15"),
                IO("V3V3OUT", IOType.POWER, number="17"),
                IO("RXD", IOType.INPUT, number="18"),
                IO("TXD", IOType.OUTPUT, number="19"),
                IO("VCC", IOType.POWER, number="20"),
                IO("GND", IOType.GROUND),
                IO("AGND", IOType.GROUND),
                IO("TEST", IOType.GROUND),
                IO("RESET", IOType.NC),
                IO("OSCI", IOType.NC),
                IO("OSCO", IOType.NC),
                IO("EECS", IOType.NC),
                IO("EESK", IOType.NC),
                IO("EEDO", IOType.NC),
                IO("CBUS0", IOType.NC),
                IO("CBUS1", IOType.NC),
                IO("CBUS2", IOType.NC),
                IO("CBUS3", IOType.NC),
                IO("CBUS4", IOType.NC),
                IO("RTS", IOType.NC),
                IO("DTR", IOType.NC),
                IO("DSR", IOType.NC),
                IO("DCD", IOType.NC),
                IO("CTS", IOType.NC),
                IO("RI", IOType.NC),
            ],
            value="USB-UART bridge FT232",
            footprint="SSOP-28_5.3x10.2mm_P0.65mm",
            current_ma=current_ma,
            current_ma_max=current_ma_max,
            mpns=["FT232RL", "FT232RQ", "FT232RNL"],
        )

    @classmethod
    def decoupling_alimentation(cls, instance):
        c_vcc = Capacitor0603(value="100n", tol="10%", vrating="16V")
        c_vccio = Capacitor0603(value="100n", tol="10%", vrating="16V")
        c_3v3 = Capacitor0603(value="100n", tol="10%", vrating="16V")
        c_vcc.pin1 = instance.VCC
        c_vcc.pin2 = instance.GND
        c_vccio.pin1 = instance.VCCIO
        c_vccio.pin2 = instance.GND
        c_3v3.pin1 = instance.V3V3OUT
        c_3v3.pin2 = instance.GND
        return instance
