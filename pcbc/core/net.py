import enum


class Rule(enum.Enum):
    """Règles DRC adressables par objet (jamais par string dans l'API)."""
    CLEARANCE = "clearance"
    SAME_NET_CLEARANCE = "same_net_clearance"
    VOLTAGE_CLEARANCE = "voltage_clearance"
    NET_CLEARANCE = "net_clearance"
    TRACE_AMPACITY = "trace_ampacity"
    LENGTH_MATCH = "length_match"
    SKEW = "diff_pair_skew"
    KEEPOUT = "keep_out"

    @classmethod
    def of(cls, value):
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value))
        except ValueError:
            return value  # nom de règle hors enum : transmis tel quel (état interne)


class Net:
    def __init__(self, name=None, local_name=None, sheet_path=()):
        self.name = name            # nom hiérarchique dérivé ("STAGE1/VIN") — debug/netlist/Gerber only
        self.local_name = local_name if local_name is not None else name
        self.sheet_path = tuple(sheet_path)
        self.pins = []
        self.current_a = None  # max current of net (A) -> DRC trace_ampacity
        self.voltage_v = None  # voltage of net (V) -> DRC voltage_clearance
        # consignes de routage posables directement sur l'objet (None = hérite du groupe/classe/board)
        self.width_mm = None
        self.clearance_mm = None
        self.via_drill_mm = None
        self.via_pad_mm = None
        self.same_net_clearance_mm = None
        self.length_tolerance_mm = None
        self.length_target_mm = None
        self.impedance = None

    # --- API objet : consignes et actions sur le net ---

    def route_options(self, **kw):
        """Pose des consignes de routage sur l'objet net (équivalent objet de net_options)."""
        for key in ("width_mm", "clearance_mm", "via_drill_mm", "via_pad_mm",
                    "same_net_clearance_mm", "length_tolerance_mm", "length_target_mm",
                    "impedance", "current_a", "voltage_v"):
            if key in kw and kw[key] is not None:
                setattr(self, key, float(kw[key]) if key != "impedance" else float(kw[key]))
        _sync_net_to_board(self)
        return self

    def route(self, **kw):
        """Route ce net (board courante)."""
        from ..board.project import current_board
        return current_board().route(self, **kw)

    def waypoint(self, x, y, layer="top"):
        """Point de passage obligé : `sig.waypoint(20, 12)` — le routage
        rechaîne pad -> waypoints -> pads (A* chaîné)."""
        from ..board.project import current_board
        return current_board().waypoint(self, x, y, layer=layer)

    def rip_up(self):
        """Retire tout le routage de ce net (pour le refaire autrement)."""
        from ..board.project import current_board
        return current_board().remove_net(self)

    def waive(self, rule):
        """Waive documenté sur ce net : `sig.waive(Rule.CLEARANCE)`."""
        from ..board.project import current_board
        return current_board().waive(Rule.of(rule), net=self)

    def clearance_to(self, other, min_mm):
        """Règle de clearance entre ce net et un autre (objets) : `hv.clearance_to(gnd, 3.0)`."""
        from ..board.project import current_board
        return current_board().add_custom_rule_object("clearance", min_mm, net_a=self, net_b=other)

    def __repr__(self):
        return f"Net({self.name!r})"


class PinRef:
    def __init__(self, component, io):
        self.component = component
        self.io = io
        self.net = None

    def set_power(self, voltage, plan="hand", current_limit=None):
        self.io.set_power(voltage, plan=plan, current_limit=current_limit)

    def __repr__(self):
        des = getattr(self.component, "designator", None) or self.component.__class__.__name__
        return f"{des}.{self.io.name}"


def _sync_net_to_board(net):
    """Pousse les attributs posés sur l'objet Net vers la board courante (si existe)."""
    try:
        from ..board.project import current_board
        current_board().sync_net_object(net)
    except Exception:
        pass


class NetGroup:
    """Groupe de nets = objet. On y ajoute des nets (objets) et on pose les
    consignes directement dessus, comme sur un Net :

        power = sch.group()
        power.add(vbus, v3v3, gnd)
        power.width_mm = 0.5
        power.clearance_mm = 0.3
        power.length_tolerance_mm = 0.5   # active le length-matching du groupe
    """

    kind = "group"

    def __init__(self, label=None, nets=()):
        self.label = label
        self.nets = []
        self.width_mm = None
        self.clearance_mm = None
        self.via_drill_mm = None
        self.via_pad_mm = None
        self.same_net_clearance_mm = None
        self.current_a = None
        self.voltage_v = None
        self.length_tolerance_mm = None
        for n in nets:
            self.add(n)

    def add(self, *nets):
        from .net import Net as _Net
        for n in nets:
            if isinstance(n, PinRef):
                n = n.net
            if not isinstance(n, _Net):
                raise TypeError(f"NetGroup.add: objet Net attendu, reçu {type(n).__name__}")
            if n not in self.nets:
                self.nets.append(n)
        _sync_group_to_board(self)
        return self

    def remove(self, net):
        if net in self.nets:
            self.nets.remove(net)
        _sync_group_to_board(self)
        return self

    def __iadd__(self, net):
        self.add(net)
        return self

    def __contains__(self, net):
        return net in self.nets

    def options(self):
        """Dictionnaire des consignes posées sur le groupe (None exclus)."""
        out = {}
        for key in ("width_mm", "clearance_mm", "via_drill_mm", "via_pad_mm",
                    "same_net_clearance_mm", "current_a", "voltage_v",
                    "length_tolerance_mm"):
            v = getattr(self, key, None)
            if v is not None:
                out[key] = float(v)
        return out

    def route(self, **kw):
        """Route tous les nets du groupe (board courante)."""
        from ..board.project import current_board
        brd = current_board()
        res = {}
        for n in self.nets:
            res[n.name] = brd.route(n, **kw)
        return res

    def waive(self, rule):
        from ..board.project import current_board
        brd = current_board()
        out = []
        for n in self.nets:
            out.append(brd.waive(Rule.of(rule), net=n))
        return out

    def __repr__(self):
        return f"{self.__class__.__name__}({self.label!r}, nets={[n.name for n in self.nets]})"


class NetClass(NetGroup):
    """Classe de nets nommée (équivalent net class KiCad) : objet, membres par
    objets, consignes posées dessus. `cls.add(vbus)` puis `vbus` hérite de la classe."""

    kind = "class"


class DiffPair(NetGroup):
    """Paire différentielle = objet : `usb = sch.diff_pair(dp, dm)` puis
    `usb.impedance = 90.0`, `usb.gap_mm = 0.15`, `usb.tolerance_mm = 0.25`."""

    kind = "diff_pair"

    def __init__(self, net_p, net_m, label=None):
        super().__init__(label=label, nets=(net_p, net_m))
        self.net_p = net_p
        self.net_m = net_m
        self.gap_mm = None          # espacement intra-paire
        self.impedance = None      # Z0 (ohm) -> width auto
        self.tolerance_mm = 0.25   # skew max intra-paire (DRC)

    @property
    def spacing_mm(self):
        return self.gap_mm

    @spacing_mm.setter
    def spacing_mm(self, v):
        self.gap_mm = None if v is None else float(v)

    def options(self):
        out = super().options()
        if self.gap_mm is not None:
            out["gap_mm"] = float(self.gap_mm)
        if self.tolerance_mm is not None:
            out["tolerance_mm"] = float(self.tolerance_mm)
        return out

    def route(self, **kw):
        """Route la paire (P puis M + length-matching trombone), board courante."""
        from ..board.project import current_board
        return current_board().route_diff_pair_object(self, **kw)


def _sync_group_to_board(group):
    try:
        from ..board.project import current_board
        current_board().sync_group_object(group)
    except Exception:
        pass
