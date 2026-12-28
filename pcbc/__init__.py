from .core import (
    Component,
    DRCError,
    DiffPair,
    IO,
    IOType,
    Net,
    NetClass,
    NetGroup,
    PinRef,
    Rule,
    Schematic,
    current_schematic,
    new_schematic,
    register_library,
)


def display(format=None, check=True):
    return current_schematic().display(format=format, check=check)


def netlist(format=None):
    return current_schematic().netlist(format=format)


def write_netlist(path, format=None, check=True):
    return current_schematic().write_netlist(path, format=format, check=check)


def bom():
    return current_schematic().bom()


def display_bom():
    return current_schematic().display_bom()


def write_bom(path):
    return current_schematic().write_bom(path)


def power_analysis():
    return current_schematic().power_analysis()


def display_power():
    return current_schematic().display_power()


# --- DSL board at the level of root (contexte current, like display()/netlist()) ---
from .board.project import board as _board, current_board as _current_board
from .board.footprint import Footprint, footprint
from .board.landpattern import land_pattern, land_pattern_2pin, land_pattern_ic
from .board.kicad_write import ComponentLib, lib
from .board.kicad_pcb import write_kicad_pcb, load_kicad_pcb
from .board.view import gerber_files, gerbview_command, view
from .board.fab import fab_package, write_pnp_csv


def board(path="board_state.json", **board_kwargs):
    """Creates/recharge the board of schematic current (dernier created)."""
    return _board(path, **board_kwargs)


current_board = _current_board


def __getattr__(name):
    # Delegation towards the board courante : preplace(...), auto_place(...), route_all(),
    # check(), gerber(...), net_options(...), save(), checkpoint(...)...
    return getattr(_current_board(), name)

from .markers import STAGE_ORDER, design, placement, routing
