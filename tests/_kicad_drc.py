"""Helpers communs pour les tests DRC portés de KiCad (qa/tests/pcbnew/drc).

Chaque cas KiCad charge un board de qa/data/pcbnew via KI_TEST::LoadBoard,
désactive des règles (RPT_SEVERITY_IGNORE), active la règle cible
(RPT_SEVERITY_ERROR), lance le DRC et compte les violations de la cible.

Ici : même board (téléchargé à la demande, voir fetch_kicad_drc_data.sh),
chargé par load_kicad_pcb, DRC lancé par run_drc (API unique, exigence R14),
puis filtrage par sévérité via DRCE_MAP. Les codes DRCE sans équivalent pcbc
sont marqués UNSUPPORTED et le test correspondant passe en xfail.
"""

import os
import subprocess
import unittest

from pcbc.board import load_kicad_pcb
from pcbc.board.drc import run_drc

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "kicad-drc")
MANIFEST = os.path.join(HERE, "data", "kicad-drc.manifest")
FETCH = os.path.join(HERE, "fetch_kicad_drc_data.sh")

# DRCE_* KiCad -> types de violation pcbc (Violation.rule). [] = non couvert.
DRCE_MAP = {
    "DRCE_CLEARANCE": ["net_clearance", "clearance"],
    "DRCE_SHORTING_ITEMS": ["net_clearance", "clearance"],
    "DRCE_TRACK_WIDTH": ["min_trace_width", "trace_width"],
    "DRCE_LINE_WIDTH": ["min_trace_width", "trace_width"],
    "DRCE_CONNECTION_WIDTH": ["min_trace_width", "trace_width"],
    "DRCE_HOLE_CLEARANCE": ["hole_clearance", "npth_clearance"],
    "DRCE_DRILLED_HOLES_TOO_CLOSE": ["hole_clearance", "npth_clearance"],
    "DRCE_DRILLED_HOLES_COLOCATED": ["hole_clearance", "npth_clearance"],
    "DRCE_ANNULAR_WIDTH": ["annular_ring"],
    "DRCE_HOLE_ASPECT_RATIO": ["aspect_ratio"],
    "DRCE_VIA_DIAMETER": ["min_via_pad", "via_pad"],
    "DRCE_DRILL_OUT_OF_RANGE": ["min_via_drill", "via_drill"],
    "DRCE_MICROVIA_SPANS_DIELECTRICS": ["via_type"],
    "DRCE_MICROVIA_STACK_NOT_FILLED": ["via_type"],
    "DRCE_MICROVIA_STACK_DEPTH": ["via_type"],
    "DRCE_MICROVIA_CROSSES_CORE": ["via_type"],
    "DRCE_MALFORMED_MICROVIA_STACK_SPAN": ["via_type"],
    "DRCE_SKEW_OUT_OF_RANGE": ["diff_pair_skew"],
    "DRCE_LENGTH_OUT_OF_RANGE": ["length_match", "length_range"],
    "DRCE_UNCONNECTED_ITEMS": ["unconnected", "unrouted"],
    "DRCE_INVALID_OUTLINE": ["board_outline"],
    "DRCE_COPPER_OUTSIDE_BOARD": ["board_outline"],
    "DRCE_EDGE_CLEARANCE": ["board_outline", "cutout_clearance"],
    "DRCE_SILK_CLEARANCE": ["silk_on_pad"],
    "DRCE_SILK_MASK_CLEARANCE": ["silk_on_pad"],
    "DRCE_SILK_EDGE_CLEARANCE": ["silk_on_pad"],
    "DRCE_OVERLAPPING_FOOTPRINTS": ["component_clearance", "overlap"],
    "DRCE_CREEPAGE": ["dielectric_withstand"],
    "DRCE_ALLOWED_ITEMS": ["keep_out", "routing_keep_out"],
    "DRCE_DANGLING_VIA": [],
    "DRCE_DANGLING_TRACK": [],
    "DRCE_NET_CHAIN_STUB_TOO_LONG": [],
    "DRCE_NET_CHAIN_RETURN_PATH_BREAK": [],
    "DRCE_NET_CHAIN_TUNING_PROFILES": [],
    "DRCE_MISSING_TUNING_PROFILE": [],
    "DRCE_COPPER_SLIVER": [],
    "DRCE_STARVED_THERMAL": [],
    "DRCE_ISOLATED_COPPER": [],
    "DRCE_SOLDERMASK_BRIDGE": [],
    "DRCE_MISSING_COURTYARD": [],
    "DRCE_MALFORMED_COURTYARD": [],
    "DRCE_TEXT_ON_EDGECUTS": [],
    "DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER": [],
    "DRCE_MIRRORED_TEXT_ON_FRONT_LAYER": [],
    "DRCE_TEXT_HEIGHT": [],
    "DRCE_TRACK_ON_POST_MACHINED_LAYER": [],
    "DRCE_TRACK_NOT_CENTERED_ON_VIA": [],
    "DRCE_LIB_FOOTPRINT_ISSUES": [],
    "DRCE_LIB_FOOTPRINT_MISMATCH": [],
    "DRCE_MISSING_FOOTPRINT": [],
    "DRCE_FOOTPRINT_TYPE_MISMATCH": [],
    "DRCE_SCHEMATIC_PARITY": [],
    "DRCE_SCHEMATIC_FIELDS_PARITY": [],
    "DRCE_PADSTACK": [],
    "DRCE_ASSERTION_FAILURE": [],
    "DRCE_GENERIC_WARNING": [],
    "DRCE_GENERIC_ERROR": [],
    "DRCE_UNRESOLVED_VARIABLE": [],
}

_fetched = False


def ensure_data():
    """Télécharge les boards manquants une seule fois par process."""
    global _fetched
    if not _fetched:
        if not os.path.isdir(DATA) or not os.listdir(DATA):
            subprocess.run(["sh", FETCH], check=False)
        _fetched = True


def board_path(name):
    """Résout un nom LoadBoard KiCad vers un fichier local (ou None)."""
    cands = [name + "/" + os.path.basename(name) + ".kicad_pcb",
             name + ".kicad_pcb",
             name if name.endswith(".kicad_pcb") else None]
    for c in cands:
        if c and os.path.isfile(os.path.join(DATA, c)):
            return os.path.join(DATA, c)
    return None


def load_board(name):
    ensure_data()
    p = board_path(name)
    if p is None:
        raise unittest.SkipTest("board KiCad non disponible: %s" % name)
    return load_kicad_pcb(p)


def drce_types(drce_list):
    types = []
    for d in drce_list:
        types.extend(DRCE_MAP.get(d, []))
    return sorted(set(types))


def run_drc_target(state, error_drce):
    """run_drc (API unique R14) puis filtrage sévérité façon KiCad :
    ne garde que les violations dont le type pcbc correspond à un DRCE
    passé en RPT_SEVERITY_ERROR."""
    violations = run_drc(state)
    types = drce_types(error_drce)
    if not types:
        return violations
    return [v for v in violations if getattr(v, "rule", getattr(v, "type", "")) in types]
