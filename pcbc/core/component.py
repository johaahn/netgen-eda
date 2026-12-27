from .io import IOType
from .net import PinRef


class Component:
    ref_prefix = None

    def __init__(self, ios, value=None, tol=None, vrating=None, footprint=None,
                 mpns=None, mounted=True, current_ma=None, current_ma_max=None):
        object.__setattr__(self, "_ios", {io.name: io for io in ios})
        object.__setattr__(self, "_pinrefs", {io.name: PinRef(self, io) for io in ios})
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "tol", tol)
        object.__setattr__(self, "vrating", vrating)
        object.__setattr__(self, "footprint", footprint)
        object.__setattr__(self, "mpns", list(mpns) if mpns else [])
        object.__setattr__(self, "mounted", mounted)
        object.__setattr__(self, "current_ma", current_ma)
        object.__setattr__(self, "current_ma_max", current_ma_max)
        object.__setattr__(self, "max_current_a", None)  # somme des courants des nets des broches -> DRC component_current
        object.__setattr__(self, "silk_text", None)  # texte sérigraphié au niveau composant -> F.SilkS
        object.__setattr__(self, "designator", None)
        from .schematic import current_schematic
        current_schematic().add(self)

    def __getattr__(self, name):
        pinrefs = self.__dict__.get("_pinrefs", {})
        if name in pinrefs:
            return pinrefs[name]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        pinrefs = self.__dict__.get("_pinrefs", {})
        if name in pinrefs:
            self._connect(pinrefs[name], value)
        else:
            object.__setattr__(self, name, value)

    def _connect(self, pinref, value):
        from .net import Net
        from .schematic import current_schematic
        sch = current_schematic()
        if isinstance(value, PinRef):
            sch.connect_pins(pinref, value)
        elif isinstance(value, Net):
            sch._attach(pinref, value)
        elif isinstance(value, str):
            sch.connect_pin_name(pinref, value)
        else:
            raise TypeError(
                f"connexion invalide pour {pinref}: {value!r} (attendu: broche, Net ou nom de net)"
            )

    @property
    def pins(self):
        return list(self._pinrefs.values())

    def __repr__(self):
        return f"{self.designator or self.__class__.__name__}"
