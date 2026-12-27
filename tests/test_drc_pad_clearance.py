"""Tests unitaires DRC net_clearance pad <-> trace of a other net."""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from pcbc import new_schematic, board
from pcbc.core.component import Component
from pcbc.core.io import IO, IOType
from pcbc.board.drc import run_drc


def _mk(path):
    if os.path.exists(path):
        os.remove(path)
    new_schematic("t")
    ng = board(path, width_mm=30, height_mm=30, layers=2, grid_mm=0.05,
               design_rules={"clearance_mm": 0.2, "trace_width_mm": 0.2,
                             "via_drill_mm": 0.3, "via_pad_mm": 0.6,
                             "max_aspect_ratio": 8.0})
    c = Component(ios=[IO("1", IOType.PASSIVE)])
    c.designator = "R1"
    ng.place(c, 10, 15, rot=0.0, footprint={"w_mm": 2, "h_mm": 1, "pads": [
        {"number": "1", "x": 0, "y": 0, "w_mm": 0.4, "h_mm": 0.4, "net": "A"}]})
    return ng


class TestPadSegClearance(unittest.TestCase):
    def test_pad_proche_piste_autre_net_echoue(self):
        ng = _mk("/tmp/t_drc1.json")
        # trace of B to 0.05 mm of center of pad A -> gap negative < 0.2 required
        ng.state.route_net("B", segments=[{"from": [5, 15.05], "to": [25, 15.05],
                                          "layer": "top", "width_mm": 0.2}], vias=[])
        v = [x for x in run_drc(ng.state) if x.rule == "net_clearance" and x.severity == "error"]
        self.assertTrue(v, "pad A to 0.05 mm of the trace B doit violer net_clearance")
        self.assertIn("pad of R1", v[0].message)

    def test_pad_loin_piste_autre_net_passe(self):
        ng = _mk("/tmp/t_drc2.json")
        # trace of B to 1.0 mm of pad A : gap = 1.0 - 0.2 (pad) - 0.1 (trace) = 0.7 > 0.2
        ng.state.route_net("B", segments=[{"from": [5, 16.0], "to": [25, 16.0],
                                          "layer": "top", "width_mm": 0.2}], vias=[])
        v = [x for x in run_drc(ng.state) if x.rule == "net_clearance" and x.severity == "error"]
        self.assertEqual(v, [])

    def test_piste_meme_net_passe(self):
        ng = _mk("/tmp/t_drc3.json")
        # trace of same net A passant on the pad : not of net_clearance
        ng.state.route_net("A", segments=[{"from": [5, 15.0], "to": [25, 15.0],
                                          "layer": "top", "width_mm": 0.2}], vias=[])
        v = [x for x in run_drc(ng.state) if x.rule == "net_clearance" and x.severity == "error"]
        self.assertEqual(v, [])


if __name__ == "__main__":
    unittest.main()
