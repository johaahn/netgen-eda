"""P2 — Plans/zones avancés, équivalent pcbc de qa/tests/pcbnew/test_zone.cpp
et test_zone_filler.cpp de KiCad upstream.

pcbc n'a pas de "zone fill" vectoriel à la KiCad (les plans sont des régions
rectangulaires ou polygonales + antipads auto). On teste ici ce qui existe :
régions polygonales, superpositions, antipads multi-niveaux, connexion
pad-plan, undo.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, run_drc  # noqa: E402


def make_state(**board):
    state = BoardState()
    state.set_board(board.get("width_mm", 100), board.get("height_mm", 80),
                    layers=board.get("layers", 2),
                    ipc_class=board.get("ipc_class", "2"))
    return state


def pad_fp(net="GND"):
    return {"w_mm": 2, "h_mm": 2, "pads": [
        {"number": "1", "net": net, "x": 0, "y": 0, "size_mm": 1.0}]}


class TestZonePolygons(unittest.TestCase):
    """Régions polygonales : sommets dans le contour vs dehors (équivalent
    test_zone.cpp : validité géométrique de la zone)."""

    def test_triangle_inside_ok(self):
        state = make_state()
        state.set_board(50, 40, ipc_class="2")
        state.add_plane("P1", "GND", layer="bottom",
                        region={"polygon": [[5, 5], [45, 5], [5, 35]]})
        self.assertEqual(run_drc(state), [])

    def test_polygon_vertex_outside_detected(self):
        state = make_state()
        state.set_board(50, 40, ipc_class="2")
        state.add_plane("P1", "GND", layer="bottom",
                        region={"polygon": [[5, 5], [55, 5], [5, 35]]})
        v = run_drc(state)
        self.assertTrue(any(x.rule == "plane_outline" for x in v))

    def test_sector_polygon_ok(self):
        # secteur annulaire (anneau partiel) : tous les sommets dans le board
        import math
        cx, cy, r0, r1, a0, a1 = 50, 40, 10, 20, 0.0, math.pi / 2
        poly = ([(cx + r1 * math.cos(a0 + (a1 - a0) * i / 8),
                  cy + r1 * math.sin(a0 + (a1 - a0) * i / 8)) for i in range(9)]
                + [(cx + r0 * math.cos(a1 - (a1 - a0) * i / 8),
                    cy + r0 * math.sin(a1 - (a1 - a0) * i / 8)) for i in range(9)])
        state = make_state()
        state.add_plane("P1", "GND", layer="bottom", region={"polygon": poly})
        self.assertEqual(run_drc(state), [])

    def test_rect_region_default_is_whole_board(self):
        state = make_state()
        plane = state.add_plane("P1", "GND", layer="bottom")
        from pcbc.board.planes import region_of
        x0, y0, x1, y1 = region_of(plane, state.data["board"])
        self.assertEqual((x0, y0, x1, y1), (0.0, 0.0, 100.0, 80.0))


class TestZoneOverlapAndPriority(unittest.TestCase):
    """Superposition de plans (équivalent priorités de zones KiCad) : deux plans
    de nets différents sur la même couche ne doivent pas se chevaucher."""

    def test_overlap_different_nets_detected(self):
        state = make_state()
        state.add_plane("P1", "GND", layer="bottom",
                        region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
        state.add_plane("P2", "VCC", layer="bottom",
                        region={"x0": 25, "y0": 20, "x1": 60, "y1": 60})
        v = run_drc(state)
        self.assertTrue(any(x.rule == "plane_overlap" for x in v))

    def test_same_net_overlap_ok(self):
        state = make_state()
        state.add_plane("P1", "GND", layer="bottom",
                        region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
        state.add_plane("P2", "GND", layer="bottom",
                        region={"x0": 25, "y0": 20, "x1": 60, "y1": 60})
        self.assertEqual(run_drc(state), [])

    def test_disjoint_regions_ok(self):
        state = make_state()
        state.add_plane("P1", "GND", layer="bottom",
                        region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
        state.add_plane("P2", "VCC", layer="bottom",
                        region={"x0": 55, "y0": 45, "x1": 70, "y1": 60})
        self.assertEqual(run_drc(state), [])

    def test_different_layers_ok(self):
        state = make_state()
        state.set_board(100, 80, layers=4, ipc_class="2")
        state.add_plane("P1", "GND", layer="L2",
                        region={"x0": 0, "y0": 0, "x1": 50, "y1": 40})
        state.add_plane("P2", "VCC", layer="L3",
                        region={"x0": 0, "y0": 0, "x1": 60, "y1": 60})
        self.assertEqual(run_drc(state), [])

    def test_replace_plane_same_name_undoable(self):
        state = make_state()
        state.add_plane("P1", "GND", layer="bottom")
        state.add_plane("P1", "VCC", layer="bottom")  # remplace
        self.assertEqual(state.data["planes"]["P1"]["net"], "VCC")
        state.undo()
        self.assertEqual(state.data["planes"]["P1"]["net"], "GND")


class TestZoneAntipads(unittest.TestCase):
    """Antipads auto multi-niveaux (équivalent test_zone_filler.cpp : clearance
    de zone autour des vias/pads d'autres nets)."""

    def _antipad_radius(self, clearance_mm=None, pad_mm=0.6):
        state = make_state()
        state.set_board(40, 30, layers=4, ipc_class="2")
        kwargs = {"layer": "L2"}
        if clearance_mm is not None:
            kwargs["clearance_mm"] = clearance_mm
        state.add_plane("AGND", "GND", **kwargs)
        state.route_net("SIG", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": pad_mm}])
        run_drc(state)
        return state.data["planes"]["AGND"]["antipads"]

    def test_antipad_default_clearance(self):
        ap = self._antipad_radius()  # clearance par défaut des plans = 0.5 mm
        self.assertEqual(len(ap), 1)
        self.assertAlmostEqual(ap[0]["r"], 0.3 + 0.5, places=6)

    def test_antipad_custom_clearance(self):
        ap = self._antipad_radius(clearance_mm=0.8)
        self.assertAlmostEqual(ap[0]["r"], 0.3 + 0.8, places=6)

    def test_antipad_scales_with_pad(self):
        ap = self._antipad_radius(pad_mm=1.0)
        self.assertAlmostEqual(ap[0]["r"], 0.5 + 0.5, places=6)

    def test_same_net_via_no_antipad(self):
        state = make_state()
        state.set_board(40, 30, layers=4, ipc_class="2")
        state.add_plane("AGND", "GND", layer="L2")
        state.route_net("GND", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])
        run_drc(state)
        self.assertEqual(state.data["planes"]["AGND"]["antipads"], [])

    def test_multiple_vias_multiple_antipads(self):
        state = make_state()
        state.set_board(40, 30, layers=4, ipc_class="2")
        state.add_plane("AGND", "GND", layer="L2")
        state.route_net("SIG", vias=[{"x": 10, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6},
                                      {"x": 30, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])
        run_drc(state)
        self.assertEqual(len(state.data["planes"]["AGND"]["antipads"]), 2)


class TestPadPlaneConnection(unittest.TestCase):
    """Connexion pad-plan (équivalent thermal relief / îlots KiCad) : un pad
    dont le centre est dans la région du plan est connecté au net du plan."""

    def test_pad_inside_plane_connected(self):
        state = make_state()
        state.add_plane("P", "GND", layer="bottom")
        state.place("R1", 10, 10, footprint=pad_fp("GND"))
        self.assertEqual(run_drc(state, expected_nets=["GND"]), [])

    def test_pad_inside_polygon_connected(self):
        state = make_state()
        state.add_plane("P", "GND", layer="bottom",
                        region={"polygon": [[5, 5], [45, 5], [45, 35], [5, 35]]})
        state.place("R1", 20, 20, footprint=pad_fp("GND"))
        self.assertEqual(run_drc(state, expected_nets=["GND"]), [])

    def test_two_pads_same_net_not_linked_by_plane(self):
        # le plan relie chaque pad à son net, mais ne relie pas deux pads
        # entre eux : sans piste, net_connectivity
        state = make_state()
        state.add_plane("P", "GND", layer="bottom")
        state.place("R1", 10, 10, footprint=pad_fp("GND"))
        state.place("R2", 60, 60, footprint=pad_fp("GND"))
        v = run_drc(state, expected_nets=["GND"])
        self.assertTrue(any(x.rule == "net_connectivity" for x in v))
        # avec une piste entre les deux pads -> OK
        state.route_net("GND", segments=[{"from": [10, 10], "to": [60, 60],
                                           "layer": "top", "width_mm": 0.3}])
        self.assertEqual(run_drc(state, expected_nets=["GND"]), [])

    def test_plane_undo_restores(self):
        state = make_state()
        state.add_plane("P", "GND", layer="bottom")
        state.undo()
        self.assertEqual(state.data["planes"], {})


if __name__ == "__main__":
    unittest.main()
