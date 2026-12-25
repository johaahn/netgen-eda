from ..core.component import Component
from ..core.io import IO, IOType


class PassiveComponent(Component):
    def __init__(self, value=None, tol=None, footprint=None, mounted=True, **kw):
        super().__init__(
            ios=[
                IO("pin1", IOType.PASSIVE, number="1"),
                IO("pin2", IOType.PASSIVE, number="2"),
            ],
            value=value,
            tol=tol,
            footprint=footprint,
            mounted=mounted,
            **kw,
        )


class Resistor(PassiveComponent):
    ref_prefix = "R"

    def __init__(self, value=None, tol="5%", footprint=None, mounted=True, **kw):
        super().__init__(value=value, tol=tol, footprint=footprint, mounted=mounted, **kw)


class Capacitor(PassiveComponent):
    ref_prefix = "C"

    def __init__(self, value=None, tol="10%", vrating=None, footprint=None, mounted=True, **kw):
        super().__init__(value=value, tol=tol, footprint=footprint, mounted=mounted,
                         vrating=vrating, **kw)


class Inductor(PassiveComponent):
    ref_prefix = "L"

    def __init__(self, value=None, tol="10%", footprint=None, mounted=True, **kw):
        super().__init__(value=value, tol=tol, footprint=footprint, mounted=mounted, **kw)
