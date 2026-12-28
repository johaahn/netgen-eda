from .state import BoardState, STATE_VERSION
from .drc import (
    IPC_CLASSES,
    Violation,
    class_rules,
    clearance_between,
    ipc_rules,
    net_class_of,
    layer_index,
    layer_order,
    net_length_mm,
    run_drc,
    trace_report,
    width_for_current_amps,
    clearance_for_voltage,
    creepage_for_voltage,
    ipc_compliance_report,
    IPC_RULES,
    FR4_DIELECTRIC_STRENGTH_KV_MM,
    same_net_clearance,
    via_span,
)
from .render import render_svg, render_png, render_drawing_svg
from .step_export import write_step
from .router import add_trombone, astar_route, connect_net, profile_failed_nets
from .gerber_export import write_gerber
from .ipc2581 import write_ipc2581
from .footprint import Footprint, footprint
from .landpattern import land_pattern, land_pattern_2pin, land_pattern_ic, LAND_PATTERNS
from .kicad_write import ComponentLib, lib, write_kicad_sym, write_kicad_mod
from .kicad_pcb import write_kicad_pcb, load_kicad_pcb
from .view import gerber_files, gerbview_command, view
from .fab import fab_package, write_pnp_csv
from .impedance import microstrip_impedance, stackup_of, width_for_impedance
from .planes import apply_plane_strategy, auto_planes, in_region, region_of
from .core_schematic import power_plans
from .agent import BoardAgent, apply_patch, default_llm, extract_patch
from .project import BoardProject, board, current_board, project


def __getattr__(name):
    # Delegation towards the board of the context current : preplace(...), route_all(), ...
    return getattr(current_board(), name)
from .kicad_lib import (
    footprint_for_component,
    kicad_footprint,
    load_kicad_mod,
    load_kicad_sym_pins,
    parse_sexpr,
)
from .kicad_lib import KicadLib, kcadlib
