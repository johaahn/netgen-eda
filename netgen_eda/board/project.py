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

from .drc import run_drc
from .gerber_export import write_gerber
from .planes import auto_planes
from .router import connect_net
from .state import BoardState


class BoardProject:
    def __init__(self, schematic, path="board_state.json", width_mm=100, height_mm=80,
                 layers=2, ipc_class="2", auto_planes_from_schematic=True):
        self.schematic = schematic
        self.state = BoardState(path)
        if not self.state.data["history"]:
            self.state.set_board(width_mm, height_mm, layers=layers, ipc_class=ipc_class)
        self.expected_nets = sorted(
            {n.name for n in schematic.nets if n.name}
        )
        if auto_planes_from_schematic and not self.state.data["planes"]:
            auto_planes(self.state, schematic)

    def __getattr__(self, name):
        # délégation transparente vers BoardState (place, preplace, add_plane, ...)
        return getattr(self.state, name)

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

    def auto_place(self, footprints=None, **kw):
        from .placement import auto_place as _ap
        return _ap(self.state, self.schematic, footprints=footprints, **kw)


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
