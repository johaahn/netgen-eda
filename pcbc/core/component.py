from .io import IOType
from .net import PinRef


class Component:
    ref_prefix = None

    def __init__(self, ios, value=None, tol=None, vrating=None, footprint=None,
                 mpns=None, mounted=True, current_ma=None, current_ma_max=None,
                 datasheet=None):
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
        object.__setattr__(self, "max_current_a", None)  # sum of currents nets of pins -> DRC component_current
        object.__setattr__(self, "datasheet", datasheet)  # URL of the datasheet fabricant
        object.__setattr__(self, "default_footprint", None)  # footprint dict/Footprint par défaut (ex. MountingHole)
        object.__setattr__(self, "silk_text", None)  # text silkscreened at the level of component -> F.SilkS
        object.__setattr__(self, "designator", None)
        object.__setattr__(self, "sheet_path", ())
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
                f"connection invalide for {pinref}: {value!r} (attendu: pin, Net or nom of net)"
            )

    @property
    def pins(self):
        return list(self._pinrefs.values())

    @property
    def hier_name(self):
        """Nom hiérarchique dérivé ("STAGE1/R1") — debug/netlist/find() only."""
        return "/".join(list(self.sheet_path) + [self.designator or ""])

    def _board(self):
        from ..board.project import current_board
        return current_board()

    @property
    def x(self):
        """Position X placée (board courante), None si pas encore placé."""
        e = self._board().state.data["placement"].get(self.designator)
        return float(e["x"]) if e else None

    @property
    def y(self):
        e = self._board().state.data["placement"].get(self.designator)
        return float(e["y"]) if e else None

    def place(self, x=None, y=None, rot=None, **kw):
        """Place le composant (board courante) : coordonnées absolues, composables
        via les autres composants ex. `C1.place(R1.x + 2, R1.y)`."""
        return self._board().place(self, x, y, rot=rot, **kw)

    def preplace(self, x=None, y=None, rot=None, **kw):
        return self._board().preplace(self, x, y, rot=rot, **kw)

    def preplace_edge(self, t=0.5, **kw):
        return self._board().preplace_edge(self, t=t, **kw)

    def near(self, other, max_mm):
        """Règle de proximité entre deux composants objets : `C1.near(R1, max_mm=2)`."""
        return self._board().near(self, other, max_mm=max_mm)

    def fix(self, **kw):
        """Verrouille le composant à sa position courante."""
        return self._board().fix_component(self, self.x, self.y, **kw)

    def __repr__(self):
        return f"{self.designator or self.__class__.__name__}"
