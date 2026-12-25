"""BoardProject : pont minimal entre le script de schéma et la carte.

Usage dans le script de conception (même fichier, contexte courant) :

    sch = new_schematic("rc")
    J1 = BNC(); R1 = Resistor0603_10k(); ...
    J1.signal = R1.pin1
    ...
    b = project(sch, "rc_board.json", width_mm=60, height_mm=40)
    b.preplace("J1", 5, 20, footprint=...)
    b.place("R1", 20, 20, footprint=...)
    b.route("SIG_IN"); b.route("SIG_OUT"); b.route("GND")
    b.check()                 # DRC complet (géométrie + continuité + nets attendus)
    write_netlist("rc.net")    # netlist
    b.gerber("gerber/")       # Gerber (refusé si DRC non clean)
"""

import os

from .drc import run_drc
from .gerber_export import write_gerber
from .planes import auto_planes
from .router import connect_net
from .state import BoardState

_KICAD_LIB_ROOT = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")


def set_kicad_lib_root(path):
    """Dossier racine des librairies d'empreintes KiCad (ex. clone de kicad-footprints)."""
    global _KICAD_LIB_ROOT
    _KICAD_LIB_ROOT = path


def kicad_lib_root():
    return _KICAD_LIB_ROOT


class BoardProject:
    def __init__(self, schematic, path="board_state.json", width_mm=100, height_mm=80,
                 layers=2, ipc_class="2", auto_planes_from_schematic=True):
        self.schematic = schematic
        self.state = BoardState(path)
        if not self.state.data["history"]:
            self.state.set_board(width_mm, height_mm, layers=layers, ipc_class=ipc_class)
        if auto_planes_from_schematic and not self.state.data["planes"]:
            auto_planes(self.state, schematic)

    @property
    def expected_nets(self):
        """Nets de la netlist (nommés à la volée si anonymes), calculés à la demande."""
        return sorted({self.resolve_net(n) for n in self.schematic.nets})

    def __getattr__(self, name):
        # délégation transparente vers BoardState (place, preplace, add_plane, ...)
        return getattr(self.state, name)

    # --- résolution des objets netlist (Component / Net / PinRef) ---

    def resolve_net(self, obj):
        """Accepte un nom (str), un Net ou un PinRef -> nom de net.

        Un net anonyme est nommé d'après sa première broche (ex. "J1.signal").
        """
        from ..core.net import Net, PinRef
        if isinstance(obj, str):
            return obj
        if isinstance(obj, PinRef):
            net = obj.net
        elif isinstance(obj, Net):
            net = obj
        else:
            raise TypeError(f"net attendu (str/Net/PinRef), reçu {type(obj).__name__}")
        if net is None:
            raise ValueError("broche non connectée")
        if net.name is None:
            p = net.pins[0]
            net.name = f"{p.component.designator}.{p.io.name}"
        return net.name

    def resolve_ref(self, obj):
        """Accepte un designator (str) ou un Component -> designator."""
        from ..core.component import Component
        return obj.designator if isinstance(obj, Component) else obj

    def _resolve_footprint(self, footprint):
        if footprint is None:
            return None
        import copy
        fp = copy.deepcopy(footprint)
        for pad in fp.get("pads", []):
            if pad.get("net") is not None and not isinstance(pad["net"], str):
                pad["net"] = self.resolve_net(pad["net"])
        return fp

    # --- wrappers qui résolvent les objets avant délégation ---

    def _footprint_for(self, ref, footprint):
        """Footprint explicite, ou chargée depuis la librairie KiCad du composant."""
        if footprint is not None:
            return self._resolve_footprint(footprint)
        from ..core.component import Component
        if isinstance(ref, Component) and getattr(ref, "footprint", None):
            from .kicad_lib import footprint_from_component
            raw = footprint_from_component(ref, kicad_lib_root())
            return self._resolve_footprint(raw)
        return None

    def place(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.place(self.resolve_ref(ref), x, y, rot=rot,
                                footprint=self._footprint_for(ref, footprint), **kw)

    def preplace(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.preplace(self.resolve_ref(ref), x, y, rot=rot,
                                    footprint=self._footprint_for(ref, footprint), **kw)

    def fix_component(self, ref, *a, **kw):
        return self.state.fix_component(self.resolve_ref(ref), *a, **kw)

    def net_options(self, net, **kw):
        return self.state.net_options(self.resolve_net(net), **kw)

    def route(self, net, grid_mm=0.1):
        return connect_net(self.state, self.resolve_net(net), grid_mm=grid_mm)

    def route_net(self, net, **kw):
        return self.state.route_net(self.resolve_net(net), **kw)

    def add_plane(self, name, net, **kw):
        return self.state.add_plane(name, self.resolve_net(net), **kw)

    def auto_place(self, footprints=None, **kw):
        from .placement import auto_place as _ap
        placed = self.state.data["placement"]
        fixed = self.state.data["constraints"]["fixed_components"]
        fps = {}
        for c in self.schematic.components:
            ref = c.designator
            if ref in placed or ref in fixed:
                continue  # déjà placé (ex. preplace)
            f = (footprints or {}).get(c, (footprints or {}).get(ref))
            if f or getattr(c, "footprint", None):
                fps[ref] = self._footprint_for(c, f)
        return _ap(self.state, self.schematic, footprints=fps or None, **kw)

    def route(self, net, grid_mm=0.1):
        """Route un net (A* + vias), journalisé."""
        return connect_net(self.state, net, grid_mm=grid_mm)

    def route_all(self, grid_mm=0.1, skip_plane_nets=True):
        """Route tous les nets de la netlist (sauf ceux servis par un plan)."""
        plane_nets = {p["net"] for p in self.state.data["planes"].values()}
        results = {}
        for net in self.expected_nets:
            if skip_plane_nets and net in plane_nets:
                continue
            results[net] = self.route(net, grid_mm=grid_mm)
        return results

    def check(self):
        """DRC complet ; retourne les violations et les stocke dans l'état."""
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        return violations

    def gerber(self, outdir, check=True):
        return write_gerber(self.state, outdir, check=check)


def project(schematic, path="board_state.json", **board_kwargs):
    return BoardProject(schematic, path=path, **board_kwargs)


_current = None


def board(path="board_state.json", **board_kwargs):
    """Crée (ou recharge) la carte du contexte courant (schéma courant).

    Aucun schéma en parallèle : comme `new_schematic()`/`display()`, on travaille
    sur le schéma courant. Les appels suivants (`preplace`, `auto_place`,
    `route_all`, `check`, `gerber`, ...) visent cette carte via le module.
    """
    global _current
    from ..core.schematic import current_schematic
    _current = BoardProject(current_schematic(), path=path, **board_kwargs)
    return _current


def current_board():
    if _current is None:
        raise RuntimeError("aucune carte courante : appelez d'abord board(...) après new_schematic(...)")
    return _current
