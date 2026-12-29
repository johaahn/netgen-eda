"""Support des composants tournés avec une rotation en degrés (ex. 45°) :
pads non alignés sur la grille de routage, légitime et non plus une erreur DRC.

Couvre :
- `_pad_positions` : positions exactes (cos/sin) et AABB des pads rect
  pour une rotation quelconque ;
- DRC `pad_grid_alignment` / `pad_size_grid` : exemption des composants
  tournés en degrés, règle maintenue pour les rotations multiples of 90° ;
- `state.place` : offsets de pads NON snappés à la pose si rotation degré ;
- `preplace_edge(snap_rot=False)` : rotation exacte conservée ;
- routeur : connexion exacte d'un pad hors grille (moignon pad -> grille) ;
- export .kicad_pcb : pads écrits avec les offsets d'origine du footprint
  (la rotation du footprint s'applique une seule fois dans KiCad).
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from pcbc.board import BoardState, run_drc
from pcbc.board.drc import _pad_positions
from pcbc.board.kicad_pcb import write_kicad_pcb
from _rust_api import route_rust  # noqa: E402


def _fp_rect():
    return {"w_mm": 2.0, "h_mm": 1.0, "pads": [
        {"number": "1", "net": "A", "x": -0.5, "y": 0.0, "shape": "rect",
         "w_mm": 0.6, "h_mm": 0.3},
        {"number": "2", "net": "B", "x": 0.5, "y": 0.0, "shape": "rect",
         "w_mm": 0.6, "h_mm": 0.3}]}


class TestPadPositionsDegreeRotation(unittest.TestCase):
    def test_positions_rotated_exact(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.05)
        state.place("R1", 10, 10, rot=45, footprint=_fp_rect())
        pads = _pad_positions("R1", state.data["placement"]["R1"])
        r = math.radians(45)
        ex, ey = -0.5 * math.cos(r), -0.5 * math.sin(r)
        self.assertAlmostEqual(pads[0]["x"], 10 + ex)
        self.assertAlmostEqual(pads[0]["y"], 10 + ey)
        # pad hors grille (rotation 45°)
        g = 0.05
        self.assertGreater(abs(pads[0]["x"] / g - round(pads[0]["x"] / g)), 1e-6)

    def test_rect_pad_keeps_true_dims_with_rot(self):
        # _pad_positions garde les vraies dimensions w/h + la rotation : la
        # géométrie OBB est résolue côté DRC (Rust), pas ici.
        state = BoardState()
        state.set_board(40, 20, layers=2)  # pas de grille explicite : pas de snap de taille
        state.place("R1", 10, 10, rot=90, footprint=_fp_rect())
        pads = _pad_positions("R1", state.data["placement"]["R1"])
        self.assertAlmostEqual(pads[0]["w_mm"], 0.6)
        self.assertAlmostEqual(pads[0]["h_mm"], 0.3)
        self.assertAlmostEqual(pads[0]["rot"], 90.0)
        state.place("R2", 20, 10, rot=45, footprint=_fp_rect())
        pads = _pad_positions("R2", state.data["placement"]["R2"])
        self.assertAlmostEqual(pads[0]["w_mm"], 0.6)
        self.assertAlmostEqual(pads[0]["h_mm"], 0.3)
        self.assertAlmostEqual(pads[0]["rot"], 45.0)


class TestDrcDegreeRotation(unittest.TestCase):
    def test_pad_grid_alignment_exempts_degree_rotation(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.05)
        state.place("R1", 10, 10, rot=45, footprint=_fp_rect())  # pads hors grille
        v = [x for x in run_drc(state) if x.rule == "pad_grid_alignment"]
        self.assertEqual(v, [])

    def test_pad_grid_alignment_kept_for_90_deg_offgrid_footprint(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.05)
        fp = _fp_rect()
        # footprint non multiple of the grid, injecté tel quel (pas de snap)
        fp["pads"][0]["x"] = 0.512
        state.data["placement"]["R1"] = {"x": 10.0, "y": 10.0, "rot": 90,
                                         "layer": "top", "footprint": fp}
        v = [x for x in run_drc(state) if x.rule == "pad_grid_alignment"]
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0].severity, "error")

    def test_place_does_not_snap_offsets_on_degree_rotation(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.025)
        state.place("R1", 10, 10, rot=30, footprint=_fp_rect())
        pad = state.data["placement"]["R1"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], -0.5)  # offset conservé tel quel

    def test_place_snaps_offsets_on_90_deg(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.025)
        fp = _fp_rect()
        fp["pads"][0]["x"] = 0.512
        state.place("R1", 10, 10, rot=90, footprint=fp)
        pad = state.data["placement"]["R1"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], 0.525)  # ceil(0.512/0.025)*0.025

    def test_preplace_edge_snap_rot_false_keeps_exact_angle(self):
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.05)
        entry = state.preplace_edge("J1", t=0.25, rot=37.5, snap_rot=False,
                                    footprint={"w_mm": 4, "h_mm": 2, "pads": []})
        self.assertAlmostEqual(float(entry["rot"]) % 360, 37.5)
        entry = state.preplace_edge("J2", t=0.75, rot=37.5)  # default : snap 90°
        self.assertAlmostEqual(float(entry["rot"]) % 360, 0.0)


class TestRouterOffGridPad(unittest.TestCase):
    def test_connect_net_through_rotated_component(self):
        """Deux composants dont un tourné à 45° : le net est connecté
        (connectivité DRC OK) malgré les pads hors grille."""
        state = BoardState()
        state.set_board(30, 20, layers=2, grid_mm=0.05)
        fp_a = {"w_mm": 2, "h_mm": 1, "pads": [
            {"number": "1", "net": "SIG", "x": -0.5, "y": 0, "size_mm": 0.4},
            {"number": "2", "net": "SIG", "x": 0.5, "y": 0, "size_mm": 0.4}]}
        fp_b = {"w_mm": 2, "h_mm": 1, "pads": [
            {"number": "1", "net": "SIG", "x": -0.5, "y": 0, "size_mm": 0.4},
            {"number": "2", "net": "SIG", "x": 0.5, "y": 0, "size_mm": 0.4}]}
        state.place("R1", 8, 10, rot=0, footprint=fp_a)
        state.place("R2", 20, 10, rot=45, footprint=fp_b)  # pads hors grille
        res = route_rust(state, ["SIG"], grid_mm=0.05)
        self.assertTrue(res["SIG"]["ok"], res["SIG"])
        v = [x for x in run_drc(state, expected_nets=["SIG"])
             if x.rule == "net_connectivity" and x.severity == "error"]
        self.assertEqual(v, [])


class TestKicadExportDegreeRotation(unittest.TestCase):
    def test_footprint_pads_written_unrotated(self):
        """Export .kicad_pcb : pads avec offsets d'origine, rotation portée
        par `(at x y rot)` du footprint (pas de double rotation)."""
        state = BoardState()
        state.set_board(40, 20, layers=2, grid_mm=0.05)
        state.place("R1", 10, 10, rot=90, footprint=_fp_rect())
        content = write_kicad_pcb(state, None)
        self.assertIn("(at 10.000000 10.000000 90)", content)
        # pad 1 offset d'origine (-0.5, 0) — PAS pivoté (-0, -0.5)
        self.assertIn("(pad \"1\" smd rect (at -0.500000 0.000000)", content)
        # re-parse : la position absolue du pad = centre + R(90)·offset
        import re
        m = re.search(r'\(pad "1" smd rect \(at ([-\d.]+) ([-\d.]+)\)', content)
        px, py = float(m.group(1)), float(m.group(2))
        r = math.radians(90)
        absx, absy = 10 + px * math.cos(r) - py * math.sin(r), 10 + px * math.sin(r) + py * math.cos(r)
        pad = _pad_positions("R1", state.data["placement"]["R1"])[0]
        self.assertAlmostEqual(absx, pad["x"])
        self.assertAlmostEqual(absy, pad["y"])


if __name__ == "__main__":
    unittest.main()
