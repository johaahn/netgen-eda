import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, Violation, ipc_rules, run_drc


def _o(p, name):
    """Lookup objet par nom hiérarchique (seul point d'entrée string des tests)."""
    return p.schematic.find(name)



def make_state(**board):
    state = BoardState()
    state.set_board(board.get("width_mm", 100), board.get("height_mm", 80),
                    layers=board.get("layers", 2),
                    ipc_class=board.get("ipc_class", "2"),
                    mask_swell_mm=board.get("mask_swell_mm", 0.1),
                    paste_shrink_pct=board.get("paste_shrink_pct", 0.0))
    return state


class TestStatePersistence(unittest.TestCase):
    def test_save_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board_state.json")
            state = make_state()
            state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 1})
            state.route_net("VCC", segments=[{"from": [0, 0], "to": [5, 0], "layer": "top"}], width_mm=0.5)
            state.save(path)
            loaded = BoardState(path)
            self.assertEqual(loaded.data["placement"]["R1"]["x"], 10)
            self.assertEqual(loaded.data["routing"]["nets"]["VCC"]["width_mm"], 0.5)
            self.assertEqual(loaded.data["board"]["ipc_class"], "2")

    def test_missing_file_starts_fresh(self):
        state = BoardState("/nonexistent/board_state.json")
        self.assertEqual(state.data["placement"], {})

    def test_checkpoint_restore(self):
        state = make_state()
        state.place("R1", 10, 10)
        state.checkpoint("v1")
        state.place("R1", 50, 50)
        state.place("C1", 20, 20)
        state.restore("v1")
        self.assertEqual(state.data["placement"]["R1"]["x"], 10)
        self.assertNotIn("C1", state.data["placement"])


class TestHistory(unittest.TestCase):
    def test_place_undo_restores_previous(self):
        state = make_state()
        state.place("R1", 10, 10)
        state.place("R1", 20, 20)
        entry = state.undo()
        self.assertEqual(entry["action"], "place")
        self.assertEqual(state.data["placement"]["R1"]["x"], 10)

    def test_undo_first_place_removes_component(self):
        state = make_state()
        state.place("R1", 10, 10)
        state.undo()
        self.assertNotIn("R1", state.data["placement"])

    def test_revert_to_seq(self):
        state = make_state()
        state.place("R1", 10, 10)
        state.place("C1", 20, 20)
        state.place("R1", 30, 30)
        first_place_seq = state.data["history"][1]["seq"]  # set_board = seq 1
        state.revert_to(first_place_seq + 1)  # garde set_board, R1@10 and C1@20
        self.assertEqual(state.data["placement"]["R1"]["x"], 10)
        self.assertEqual(state.data["placement"]["C1"]["x"], 20)
        self.assertEqual(len(state.data["history"]), first_place_seq + 1)

    def test_rotate_is_undoable(self):
        state = make_state()
        state.place("U1", 40, 40, rot=0, footprint={"w_mm": 10, "h_mm": 5})
        state.rotate("U1", 90)
        self.assertEqual(state.data["placement"]["U1"]["rot"], 90)
        state.undo()
        self.assertEqual(state.data["placement"]["U1"]["rot"], 0)

    def test_remove_segment_then_undo_restores_it(self):
        state = make_state()
        seg = {"from": [0, 0], "to": [5, 0], "layer": "top"}
        state.route_net("SIG", segments=[seg])
        removed = state.remove_segment("SIG", 0)
        self.assertEqual(removed, seg)
        self.assertEqual(state.data["routing"]["nets"]["SIG"]["segments"], [])
        state.undo()
        self.assertEqual(state.data["routing"]["nets"]["SIG"]["segments"], [seg])

    def test_remove_net_for_rerouting(self):
        state = make_state()
        state.route_net("SIG", segments=[{"from": [0, 0], "to": [5, 0]}])
        state.remove_net("SIG")
        self.assertNotIn("SIG", state.data["routing"]["nets"])
        state.route_net("SIG", segments=[{"from": [0, 0], "to": [5, 5], "layer": "bottom"}])
        state.undo()  # annule the new routing -> SIG absent
        self.assertNotIn("SIG", state.data["routing"]["nets"])
        state.undo()  # annule remove_net -> routing of origin restored
        self.assertEqual(
            state.data["routing"]["nets"]["SIG"]["segments"],
            [{"from": [0, 0], "to": [5, 0]}],
        )


class TestGeometricDRC(unittest.TestCase):
    def test_clean_placement_has_no_violation(self):
        state = make_state()
        state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 1})
        state.place("C1", 30, 30, footprint={"w_mm": 2, "h_mm": 1})
        self.assertEqual(run_drc(state), [])

    def test_overlap_detected(self):
        state = make_state()
        state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 4})
        state.place("C1", 11, 10, footprint={"w_mm": 4, "h_mm": 4})
        violations = run_drc(state)
        self.assertTrue(any(v.type == "overlap" for v in violations))

    def test_clearance_depends_on_ipc_class(self):
        # 0.15 mm between packages : OK in class 3 (0.10), KO in class 1 (0.25)
        def gap_violation(ipc_class):
            state = make_state(ipc_class=ipc_class)
            state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
            state.place("C1", 12.15, 10, footprint={"w_mm": 2, "h_mm": 2})
            return [v for v in run_drc(state) if v.rule == "component_clearance"]
        self.assertEqual(gap_violation("3"), [])
        self.assertEqual(len(gap_violation("1")), 1)

    def test_rotation_swaps_footprint(self):
        state = make_state()
        # rot=90 : footprint 10x2 -> bounding box 2x10 (x 39-41, y 35-45) ;
        # C1 in (43, 40) serait in overlap without the rotation
        state.place("U1", 40, 40, rot=90, footprint={"w_mm": 10, "h_mm": 2})
        state.place("C1", 43, 40, footprint={"w_mm": 2, "h_mm": 2})
        self.assertEqual(run_drc(state), [])

    def test_component_outside_board(self):
        state = make_state(width_mm=50, height_mm=50)
        state.place("R1", 49, 10, footprint={"w_mm": 4, "h_mm": 2})
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "board_outline" and v.ref == "R1" for v in violations))

    def test_keep_out(self):
        state = make_state()
        state.add_keep_out(40, 40, 60, 60, reason="antenne")
        state.place("C1", 50, 50, footprint={"w_mm": 2, "h_mm": 2})
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "keep_out" for v in violations))

    def test_trace_width_violation(self):
        state = make_state(ipc_class="3")  # min 0.10 mm
        state.route_net("SIG", segments=[{"from": [0, 0], "to": [5, 0], "width_mm": 0.05}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "min_trace_width" for v in violations))

    def test_via_drill_and_pad(self):
        state = make_state(ipc_class="2")  # drill 0.30, pad 0.60
        state.route_net("SIG", vias=[{"x": 5, "y": 5, "drill_mm": 0.2, "pad_mm": 0.4}])
        rules_found = {v.rule for v in run_drc(state)}
        self.assertIn("min_via_drill", rules_found)
        self.assertIn("min_via_pad", rules_found)

    def test_net_clearance_same_layer_only(self):
        seg_a = {"from": [0, 0], "to": [10, 0], "layer": "top", "width_mm": 0.2}
        seg_b = {"from": [0, 0.1], "to": [10, 0.1], "layer": "top", "width_mm": 0.2}
        state = make_state(ipc_class="2")
        state.route_net("A", segments=[seg_a])
        state.route_net("B", segments=[seg_b])
        self.assertTrue(any(v.rule == "net_clearance" for v in run_drc(state)))
        # on layers different : not of conflit
        state2 = make_state(ipc_class="2")
        state2.route_net("A", segments=[seg_a])
        state2.route_net("B", segments=[dict(seg_b, layer="bottom")])
        self.assertEqual(run_drc(state2), [])

    def test_waiver_suppresses_violation(self):
        state = make_state(ipc_class="1")
        state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
        state.place("C1", 12.15, 10, footprint={"w_mm": 2, "h_mm": 2})
        self.assertTrue(run_drc(state))
        state.waive("component_clearance")
        self.assertEqual(run_drc(state), [])

    def test_record_violations_roundtrip(self):
        state = make_state()
        state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 4})
        state.place("C1", 11, 10, footprint={"w_mm": 4, "h_mm": 4})
        violations = run_drc(state)
        state.record_violations(violations)
        self.assertEqual(len(state.data["drc"]["violations"]), len(violations))
        self.assertIsInstance(state.data["drc"]["violations"][0], dict)

    def test_unknown_ipc_class_raises(self):
        with self.assertRaises(KeyError):
            ipc_rules("9")


if __name__ == "__main__":
    unittest.main()


class TestArbitraryRotation(unittest.TestCase):
    def test_bbox_arbitrary_angle(self):
        import math
        from pcbc.board.drc import _bbox
        e = {"x": 10.0, "y": 10.0, "rot": 45, "footprint": {"w_mm": 10, "h_mm": 2}}
        x0, y0, x1, y1 = _bbox(e)
        exp = 10 * math.cos(math.radians(45)) + 2 * math.sin(math.radians(45))
        self.assertAlmostEqual(x1 - x0, exp)
        self.assertAlmostEqual(y1 - y0, exp)
        # multiples of 90° : behavior historique (exchange w/h to 90/270)
        e90 = {"x": 10.0, "y": 10.0, "rot": 90, "footprint": {"w_mm": 10, "h_mm": 2}}
        self.assertEqual(_bbox(e90), (9.0, 5.0, 11.0, 15.0))

    def test_pad_positions_arbitrary_angle(self):
        import math
        from pcbc.board.drc import _pad_positions
        e = {"x": 10.0, "y": 10.0, "rot": 90,
             "footprint": {"w_mm": 10, "h_mm": 2, "pads": [{"x": 5, "y": 0}]}}
        self.assertEqual(_pad_positions("R", e)[0]["x"], 10.0)
        self.assertEqual(_pad_positions("R", e)[0]["y"], 15.0)
        e45 = {"x": 0.0, "y": 0.0, "rot": 45,
               "footprint": {"w_mm": 10, "h_mm": 2, "pads": [{"x": 5, "y": 0}]}}
        p = _pad_positions("R", e45)[0]
        self.assertAlmostEqual(p["x"], 5 * math.cos(math.radians(45)))
        self.assertAlmostEqual(p["y"], 5 * math.sin(math.radians(45)))

    def test_obb_overlap_and_clearance(self):
        from pcbc.board.drc import _obb_overlap, _component_dist
        # deux boxes 6x2 horizontales which itself touchent : gap 0
        a = {"x": 10.0, "y": 10.0, "rot": 0, "footprint": {"w_mm": 6, "h_mm": 2}}
        b = {"x": 17.0, "y": 10.0, "rot": 0, "footprint": {"w_mm": 6, "h_mm": 2}}
        self.assertFalse(_obb_overlap(10, 10, 6, 2, 0, 17, 10, 6, 2, 0))
        self.assertEqual(_component_dist(a, b, 0.2), 1.0)  # gap 17-13-3... = 1.0
        # rotation 45° : same center -> overlap
        self.assertTrue(_obb_overlap(10, 10, 6, 2, 45, 10, 10, 6, 2, 0))
        # croix to 45° spread : not of overlap
        self.assertFalse(_obb_overlap(10, 10, 6, 2, 45, 20, 10, 6, 2, 0))

    def test_drc_arbitrary_rotation_no_false_overlap(self):
        # R1 rotated to 45° whose the AABB englobe C1, goal whose the OBB not the touche not
        state = make_state()
        state.place("R1", 20, 20, rot=45, footprint={"w_mm": 8, "h_mm": 2})
        state.place("C1", 24, 24, footprint={"w_mm": 1, "h_mm": 1})
        violations = [v for v in run_drc(state) if v.rule == "component_clearance"]
        self.assertEqual(violations, [])

    def test_polygon_centroid(self):
        from pcbc.board.geometry import polygon_centroid
        square = [[0, 0], [10, 0], [10, 10], [0, 10]]
        self.assertEqual(polygon_centroid(square), (5.0, 5.0))
        # L : 60x60 less the square haut-droite 30x30 -> centroid (25, 25)
        L = [[0, 0], [60, 0], [60, 30], [30, 30], [30, 60], [0, 60]]
        cx, cy = polygon_centroid(L)
        self.assertAlmostEqual(cx, 25.0)
        self.assertAlmostEqual(cy, 25.0)


class TestEdgeConnectorAndStats(unittest.TestCase):
    def test_preplace_edge_rectangle(self):
        state = make_state(width_mm=100, height_mm=80)
        state.preplace_edge("J1", t=0.25, footprint={"w_mm": 10, "h_mm": 4})
        e = state.data["placement"]["J1"]
        self.assertTrue(e["on_edge"])
        self.assertTrue(e["locked"])
        self.assertIn("J1", state.data["constraints"]["fixed_components"])
        # t=0.25 of perimeter (360 mm) -> edge haut (y=0), x=90 ; normale sortante -90°
        self.assertAlmostEqual(e["x"], 90.0)
        self.assertAlmostEqual(e["y"], 0.0)
        self.assertAlmostEqual(e["rot"] % 360, 270.0)
        # the connector of edge overlaps the outline : not of violation board_outline
        self.assertEqual([v for v in run_drc(state) if v.rule == "board_outline"], [])

    def test_preplace_edge_ring(self):
        import math
        C, R = 80.0, 76.0
        ring = [[C + R, C],
                {"arc": {"to": [C - R, C], "center": [C, C], "clockwise": True}},
                {"arc": {"to": [C + R, C], "center": [C, C], "clockwise": True}}]
        state = make_state(width_mm=160, height_mm=160)
        state.set_outline(ring)
        state.preplace_edge("J1", t=0.0, footprint={"w_mm": 11, "h_mm": 4})
        e = state.data["placement"]["J1"]
        self.assertAlmostEqual(e["x"], C + R, places=1)
        self.assertAlmostEqual(e["y"], C, places=1)
        self.assertAlmostEqual(abs(e["rot"]) % 360, 0.0, delta=3.0)  # normale ~ 0° (+x)
        # a component normal not tient not in the hole : placed out of cutout
        state.add_cutout([[C + 56 * math.cos(2 * math.pi * k / 36), C + 56 * math.sin(2 * math.pi * k / 36)]
                          for k in range(36)])
        state.place("R1", C, C, footprint={"w_mm": 2, "h_mm": 1})  # at the center = in the hole
        viol = [v for v in run_drc(state) if v.rule in ("board_outline", "cutout_clearance")]
        self.assertTrue(any(v.ref == "R1" for v in viol))

    def test_outline_point_at_square(self):
        from pcbc.board.geometry import outline_point_at
        board = {"width_mm": 10.0, "height_mm": 10.0, "outline": None, "cutouts": []}
        (x, y), n = outline_point_at(board, t=0.0)
        self.assertEqual((x, y), (0.0, 0.0))
        self.assertAlmostEqual(n, -90.0)  # edge haut, normale towards the haut (-y)
        (x, y), n = outline_point_at(board, t=0.5)
        self.assertEqual((x, y), (10.0, 10.0))  # corner bas-droite
        self.assertAlmostEqual(n, 0.0)  # edge droit, normale +x
        (x, y), n = outline_point_at(board, t=0.75)
        self.assertEqual((x, y), (0.0, 10.0))  # edge bas in x=0
        self.assertAlmostEqual(n, 90.0)

    def test_placement_stats_ring(self):
        import math
        from pcbc.board.placement import placement_stats
        C, R_OUT, R_IN = 80.0, 76.0, 56.0
        ring = [[C + R_OUT, C],
                {"arc": {"to": [C - R_OUT, C], "center": [C, C], "clockwise": True}},
                {"arc": {"to": [C + R_OUT, C], "center": [C, C], "clockwise": True}}]
        hole = [[C + R_IN * math.cos(2 * math.pi * k / 72), C + R_IN * math.sin(2 * math.pi * k / 72)]
                for k in range(72)]
        state = make_state(width_mm=160, height_mm=160)
        state.set_outline(ring)
        state.add_cutout(hole)
        state.place("D1", C + 66, C, footprint={"w_mm": 5, "h_mm": 5})
        s = placement_stats(state)
        expected = math.pi * (R_OUT ** 2 - R_IN ** 2)
        self.assertAlmostEqual(s["board_area_mm2"], expected, delta=expected * 0.1)
        self.assertAlmostEqual(s["footprint_area_mm2"], 25.0)
        self.assertAlmostEqual(s["density_pct"], 100.0 * 25.0 / s["board_area_mm2"])
        self.assertEqual(s["n_components"], 1)
        self.assertIsNone(s["min_component_gap_mm"])


class TestRender(unittest.TestCase):
    def test_render_svg_contains_elements(self):
        from pcbc.board import render_svg
        state = make_state(width_mm=50, height_mm=40)
        state.add_keep_out(30, 30, 40, 38)
        state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 1})
        state.route_net("VCC", segments=[{"from": [0, 0], "to": [8, 0], "layer": "top", "width_mm": 0.5}],
                        vias=[{"x": 8, "y": 0, "drill_mm": 0.3, "pad_mm": 0.6}])
        svg = render_svg(state)
        self.assertIn("<svg", svg)
        self.assertIn("R1", svg)
        self.assertIn("VCC", svg)
        self.assertIn("#ffcccc", svg)


class TestAgent(unittest.TestCase):
    def test_extract_patch_from_markdown(self):
        from pcbc.board import extract_patch
        raw = 'Here is the patch:\n```json\n{"ops": [{"op": "place", "ref": "R1", "x": 5, "y": 5}]}\n```'
        patch = extract_patch(raw)
        self.assertEqual(patch["ops"][0]["ref"], "R1")

    def test_apply_patch_places_and_logs(self):
        from pcbc.board import apply_patch
        state = make_state()
        apply_patch(state, {"ops": [{"op": "place", "ref": "R1", "x": 10, "y": 10, "rot": 90}]})
        self.assertEqual(state.data["placement"]["R1"]["rot"], 90)
        self.assertEqual(state.data["history"][-1]["action"], "place")

    def test_apply_patch_rejects_unknown_op(self):
        from pcbc.board import apply_patch
        state = make_state()
        with self.assertRaises(ValueError):
            apply_patch(state, {"ops": [{"op": "delete_everything"}]})

    def test_run_stage_with_fake_llm_fixes_violation(self):
        from pcbc.board import BoardAgent
        state = make_state(ipc_class="2")
        state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 4})
        state.place("C1", 11, 10, footprint={"w_mm": 4, "h_mm": 4})  # overlap
        responses = iter([
            '{"ops": [{"op": "move", "ref": "C1", "x": 30, "y": 30}]}',
        ])
        agent = BoardAgent(state, llm=lambda prompt: next(responses), max_iterations=3)
        violations = agent.run_stage("placement", checkpoint="placement_v1")
        self.assertEqual(violations, [])
        self.assertEqual(state.data["placement"]["C1"]["x"], 30)
        self.assertIn("placement_v1", state.data["checkpoints"])
        self.assertEqual(state.data["drc"]["violations"], [])

    def test_vision_check_requires_vision_llm(self):
        from pcbc.board import BoardAgent
        agent = BoardAgent(make_state(), llm=lambda p: "{}")
        with self.assertRaises(ValueError):
            agent.vision_check("/tmp/board.svg")

    def test_vision_check_renders_and_calls(self):
        import os
        import tempfile
        from pcbc.board import BoardAgent
        state = make_state()
        state.place("R1", 10, 10)
        seen = {}

        def vision(prompt, image_path):
            seen["prompt"] = prompt
            seen["exists"] = os.path.exists(image_path)
            return "OK"

        with tempfile.TemporaryDirectory() as d:
            agent = BoardAgent(state, llm=lambda p: "{}", vision_llm=vision)
            result = agent.vision_check(os.path.join(d, "board.svg"))
        self.assertEqual(result, "OK")
        self.assertTrue(seen["exists"])


def rlc_footprint():
    return {
        "w_mm": 4, "h_mm": 4,
        "pads": [
            {"net": "IN", "x": -1.5, "y": -1.0, "size_mm": 1.2},
            {"net": "OUT", "x": 1.5, "y": 1.0, "size_mm": 1.2},
        ],
    }


class TestConnectivity(unittest.TestCase):
    def test_connected_net_passes(self):
        state = make_state()
        state.place("R1", 10, 10, footprint=rlc_footprint())
        state.place("C1", 30, 10, footprint=rlc_footprint())
        state.route_net("IN", segments=[
            {"from": [8.5, 9], "to": [28.5, 9], "layer": "top"},
        ])
        state.route_net("OUT", segments=[
            {"from": [11.5, 11], "to": [31.5, 11], "layer": "top"},
        ])
        self.assertEqual(run_drc(state), [])

    def test_unconnected_pad_detected(self):
        state = make_state()
        state.place("R1", 10, 10, footprint=rlc_footprint())
        state.place("C1", 30, 10, footprint=rlc_footprint())
        state.route_net("IN", segments=[
            {"from": [8.5, 9], "to": [28.5, 9], "layer": "top"},
        ])
        # OUT not a no segment : its deux pads are no connected
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "net_connectivity" and v.net == "OUT" for v in violations))

    def test_via_connects_both_layers(self):
        state = make_state()
        state.place("R1", 10, 10, footprint=rlc_footprint())
        state.place("C1", 30, 10, footprint=rlc_footprint())
        state.route_net("IN", segments=[
            {"from": [8.5, 9], "to": [20, 9], "layer": "top"},
            {"from": [20, 9], "to": [24, 9], "layer": "bottom"},
            {"from": [24, 9], "to": [28.5, 9], "layer": "top"},
        ], vias=[
            {"x": 20, "y": 9, "drill_mm": 0.3, "pad_mm": 0.6},
            {"x": 24, "y": 9, "drill_mm": 0.3, "pad_mm": 0.6},
        ])
        state.route_net("OUT", segments=[
            {"from": [11.5, 11], "to": [31.5, 11], "layer": "top"},
        ])
        self.assertEqual(run_drc(state), [])

    def test_rotation_moves_pads(self):
        state = make_state()
        state.place("R1", 10, 10, rot=90, footprint=rlc_footprint())
        state.place("C1", 30, 10, footprint=rlc_footprint())
        # R1 rotated to 90° : pad IN in (11, 8.5), pad OUT in (9, 11.5)
        state.route_net("IN", segments=[
            {"from": [11, 8.5], "to": [28.5, 9], "layer": "top"},
        ])
        state.route_net("OUT", segments=[
            {"from": [9, 11.5], "to": [31.5, 11], "layer": "top"},
        ])
        self.assertEqual(run_drc(state), [])

    def test_expected_nets_unrouted(self):
        state = make_state()
        violations = run_drc(state, expected_nets=["VCC", "GND"])
        self.assertEqual(len([v for v in violations if v.rule == "net_routed"]), 2)


class TestNetClassRules(unittest.TestCase):
    def test_net_class_trace_width(self):
        from pcbc.board import clearance_between
        state = make_state(ipc_class="2")  # min 0.15
        state.add_net_class("power", trace_width_mm=0.5, clearance_mm=0.4)
        state.assign_net_class("VCC", "power")
        state.route_net("VCC", segments=[{"from": [0, 0], "to": [5, 0], "width_mm": 0.3}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "min_trace_width" and v.net == "VCC" for v in violations))
        self.assertEqual(clearance_between(state, "VCC", "SIG"), 0.4)

    def test_custom_clearance_rule(self):
        state = make_state(ipc_class="2")
        state.add_custom_rule("HV clearance", "clearance", 2.0, net_a="HV*", net_b=None)
        state.route_net("HV1", segments=[{"from": [0, 0], "to": [10, 0], "layer": "top"}])
        state.route_net("SIG", segments=[{"from": [0, 0.5], "to": [10, 0.5], "layer": "top"}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "net_clearance" and "2.0" in v.message for v in violations))

    def test_same_net_spacing(self):
        state = make_state(ipc_class="2")
        state.add_net_class("diff", same_net_clearance_mm=0.5)
        state.assign_net_class("CLK", "diff")
        state.route_net("CLK", segments=[
            {"from": [0, 0], "to": [10, 0], "layer": "top"},
            {"from": [0, 0.3], "to": [10, 0.3], "layer": "top"},
        ])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "same_net_clearance" for v in violations))

    def test_rules_are_undoable(self):
        state = make_state()
        state.add_net_class("power", trace_width_mm=0.5)
        state.assign_net_class("VCC", "power")
        state.add_custom_rule("r1", "clearance", 1.0, net_a="A", net_b="B")
        state.revert_to(1)  # annule all except set_board
        self.assertEqual(state.data["rules"]["net_classes"], {"default": {}})
        self.assertEqual(state.data["rules"]["net_class_of"], {})
        self.assertEqual(state.data["rules"]["custom_rules"], [])


class TestFanoutEscapeRouting(unittest.TestCase):
    """Escape routing : fanout dogbone pad -> via -> cible, and option pth_multilayer."""

    def _dense_conn_state(self, layers=4):
        state = make_state(width_mm=40, height_mm=20, layers=layers)
        pads1 = [{"number": str(i + 1), "net": "N0" if i == 0 else "X",
                  "x": i * 0.5, "y": 0, "size_mm": 0.4} for i in range(8)]
        state.place("J1", 5, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": pads1})
        state.place("J2", 35, 10, footprint={"w_mm": 2, "h_mm": 1,
                   "pads": [{"number": "1", "net": "N0", "x": 0, "y": 0, "size_mm": 1.0}]})
        return state

    def test_fanout_dogbone_places_via(self):
        from pcbc.board.router import _fanout_route
        state = self._dense_conn_state()
        a = {"ref": "J1", "x": 5.0, "y": 10.0, "layer": "top"}
        b = {"ref": "J2", "x": 35.0, "y": 10.0, "layer": "top"}
        ok = _fanout_route(state, a, b, "N0", 0.25, False, 3.0, None, 200000, 800, False)
        self.assertTrue(ok, "fanout dogbone devrait connect pad -> via -> cible")
        vias = state.data["routing"]["nets"]["N0"].get("vias", [])
        self.assertTrue(vias, "the fanout doit poser at less a via")
        # the via is close of pad of start (in the interstice), not in the middle of path
        d = min((v["x"] - a["x"]) ** 2 + (v["y"] - a["y"]) ** 2 for v in vias) ** 0.5
        self.assertLess(d, 5.0)

    def test_fanout_disabled_by_rule(self):
        from pcbc.board import connect_net
        state = self._dense_conn_state()
        state.data.setdefault("rules", {})["fanout"] = False
        # not of fanout : the filet remains routable in direct here, on checks juste
        # that the option is lue without error and route
        self.assertTrue(connect_net(state, "N0", grid_mm=0.25, max_attempts=2,
                                    time_budget_ms=500, fanout=False))

    def test_pth_multilayer_option(self):
        from pcbc.board.router import astar_route
        state = make_state(width_mm=40, height_mm=20, layers=4)
        # pad crossing (drill) on L1
        fp = {"w_mm": 2, "h_mm": 2, "pads": [
            {"number": "1", "net": "SIG", "x": 0, "y": 0, "size_mm": 1.0, "drill_mm": 0.4}]}
        state.place("J1", 10, 10, footprint=fp)
        state.place("R1", 30, 10, footprint={"w_mm": 2, "h_mm": 1,
                   "pads": [{"number": "1", "net": "SIG", "x": 0, "y": 0, "size_mm": 1.0}]})
        # arrival on a layer interne : without the option, the pad not is unblocked
        # that on L1 -> not of path direct from L3 ; with the option, via-in-pad
        r = astar_route(state, (10, 10), (30, 10), net="SIG", layer="L3",
                        goal_layer="L1", grid_mm=0.25, allow_via=True,
                        pth_multilayer=True)
        self.assertIsNotNone(r, "pth_multilayer doit allow of atteindre the pad PTH from L3")


class TestOccupancyGridCap(unittest.TestCase):
    """The grid of occupation Rust is plafonnee in number of cellules (anti-OOM)."""

    def test_occupancy_grid_clamped(self):
        from pcbc.board.placement import occupancy_grid_mm, MAX_OCCUPANCY_CELLS
        board = {"width_mm": 100.226, "height_mm": 55.0, "grid_mm": 0.001}
        g = occupancy_grid_mm(board)
        nx = board["width_mm"] / g + 1
        ny = board["height_mm"] / g + 1
        self.assertLessEqual(nx * ny, MAX_OCCUPANCY_CELLS)
        self.assertGreater(g, 0.001)  # 0.001 -> 5.5 G cellules, so remonte

    def test_prefill_grid_refuses_absurd_grid(self):
        import json as _json
        from pcbc.board.router_rust import pcbc_rust, HAS_RUST
        if not HAS_RUST:
            self.skipTest("extension Rust required")
        payload = _json.dumps({"width": 100.0, "height": 55.0, "grid": 0.0001,
                               "clearance": 0.2, "outline": [], "cutouts": [],
                               "npth_circles": [], "pad_circles": [], "keep_out": [],
                               "boxes": [], "refs": [], "board_uid": "t"})
        with self.assertRaises(Exception):
            pcbc_rust.prefill_grid(payload)


class TestRoutingScenarios(unittest.TestCase):
    """Petits scenarios of routing bout-in-bout."""

    def _two_pads(self, width=40, height=20, layers=2):
        state = make_state(width_mm=width, height_mm=height, layers=layers)
        fp = {"w_mm": 2, "h_mm": 1,
              "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                       {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
        state.place("R1", 5, height / 2, footprint=fp)
        state.place("R2", width - 5, height / 2, footprint=fp)
        return state

    def test_direct_link(self):
        from pcbc.board import connect_net
        state = self._two_pads()
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_perpendicular_net_between(self):
        from pcbc.board import connect_net
        state = self._two_pads()
        # mur vertical in the middle on top : SIG doit contourner
        state.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 12], "layer": "top", "width_mm": 0.2}])
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_layer_jump_when_both_signal_layers_blocked(self):
        from pcbc.board import connect_net
        state = self._two_pads(layers=4)  # 4L : signaux L1/L4, via towards L2/L3
        # bloque L1 and L4 in the middle : SIG doit sauter of layer
        state.route_net("BLK", segments=[{"from": [20, 0], "to": [20, 20], "layer": "L1", "width_mm": 0.2},
                                         {"from": [20, 0], "to": [20, 20], "layer": "L4", "width_mm": 0.2}])
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        vias = state.data["routing"]["nets"]["SIG"].get("vias", [])
        self.assertTrue(vias, "no via pose then that L1 and L4 are bloques")
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule not in ("same_net_clearance",)]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_s_shaped_board_4l(self):
        from pcbc.board import connect_net
        # S-shaped PCB : barre haute (y2-8) + connector droit (x28-38, y8-14) + barre basse (y14-20)
        outline = [[2, 2], [38, 2], [38, 20], [2, 20], [2, 14], [28, 14], [28, 8], [2, 8]]
        state = make_state(width_mm=40, height_mm=22, layers=4)
        state.set_outline(outline)
        fp = {"w_mm": 2, "h_mm": 1,
              "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                       {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
        state.place("R1", 6, 5, footprint=fp)    # branch haute (gauche)
        state.place("R2", 34, 17, footprint=fp)  # branch basse (droite) : the path passe by the connector droit
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
        self.assertFalse(errs, [str(v) for v in errs])


    def test_s_shaped_diff_pair(self):
        # pair differential S+/S- : 2 pads of each Side of a S-shaped PCB,
        # the pair doit parcourir the S for rejoindre the other Side (4L)
        from pcbc.board.router import route_diff_pair
        outline = [[2, 2], [38, 2], [38, 20], [2, 20], [2, 14], [28, 14], [28, 8], [2, 8]]
        state = make_state(width_mm=40, height_mm=22, layers=4)
        state.set_outline(outline)
        fp = {"w_mm": 2, "h_mm": 3,
              "pads": [{"number": "1", "net": "SP", "x": -0.5, "y": -1, "size_mm": 0.6},
                       {"number": "2", "net": "SM", "x": -0.5, "y": 1, "size_mm": 0.6}]}
        state.place("R1", 6, 5, footprint=fp)    # 2 pads in haut to gauche
        state.place("R2", 34, 17, footprint=fp)   # 2 pads in bas to droite
        state.diff_pair("DIFF", "SP", "SM", tolerance_mm=1.0, width_mm=0.3)
        self.assertTrue(route_diff_pair(state, "DIFF", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_diagonal_only_board_widths(self):
        # square whose the shape not autorise that a trace in diagonale (bande of 3 mm
        # of half-width) : 1 pad in haut to gauche, 1 in bas to droite, to width
        # 1x, 3x then 5x the grid
        import math
        from pcbc.board import connect_net
        d = 3.0 / math.sqrt(2)
        outline = [[5 - d, 5 + d], [25 - d, 25 + d], [25 + d, 25 - d], [5 + d, 5 - d]]
        for mult in (1, 3, 5):
            state = make_state(width_mm=30, height_mm=30, layers=2)
            state.set_outline(outline)
            state.data["board"]["grid_mm"] = 0.5
            fp = {"w_mm": 2, "h_mm": 2,
                  "pads": [{"number": "1", "net": "SIG", "x": 0, "y": 0, "size_mm": 1.5}]}  # 3 x 0.5 = 2N+1
            state.place("R1", 7, 7, footprint=fp)    # haut gauche
            state.place("R2", 23, 23, footprint=fp)  # bas droite
            state.net_options("SIG", width_mm=0.5 * mult)
            self.assertTrue(connect_net(state, "SIG", grid_mm=0.5), f"mult={mult}")
            segs = state.data["routing"]["nets"]["SIG"]["segments"]
            self.assertTrue(segs, f"mult={mult}")
            errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
            self.assertFalse(errs, f"mult={mult}: {[str(v) for v in errs]}")


class TestRouterComplexity(unittest.TestCase):
    """Essais illustrant the complexity of router (maze, grille, crossing, rip-up, keep-out, detour)."""

    def _two_pads(self, width=40, height=20, layers=2):
        state = make_state(width_mm=width, height_mm=height, layers=layers)
        fp = {"w_mm": 2, "h_mm": 1,
              "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                       {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
        state.place("R1", 5, height / 2, footprint=fp)
        state.place("R2", width - 5, height / 2, footprint=fp)
        return state

    def _assert_clean(self, state, net="SIG"):
        from pcbc.board import connect_net
        self.assertTrue(connect_net(state, net, grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_maze_single_passage(self):
        state = self._two_pads(width=60, height=30)
        # maze of murs BLK with a seule ouverture in y=15
        segs = []
        for x in (15, 30, 45):
            for (y0, y1) in ((0, 14), (16, 30)):
                segs.append({"from": [x, y0], "to": [x, y1], "layer": "top", "width_mm": 0.2})
        state.route_net("BLK", segments=segs)
        self._assert_clean(state)

    def test_dense_pad_grid_cross(self):
        # 3x3 pads, net in croix : center connected at 4 edges
        state = make_state(width_mm=30, height_mm=30)
        fp = {"w_mm": 1.6, "h_mm": 1.6,
              "pads": [{"number": "1", "net": "SIG", "x": 0, "y": 0, "size_mm": 0.8}]}
        pos = [(5, 5), (15, 5), (25, 5), (5, 15), (15, 15), (25, 15), (5, 25), (15, 25), (25, 25)]
        for i, (x, y) in enumerate(pos):
            state.place("R%d" % (i + 1), x, y, footprint=fp)
        # SIG connects the 4 milieux of edge at the center via nets dedicated simulated :
        # here a seul net SIG on 5 pads (center + 4 milieux)
        for i in (1, 3, 5, 7):
            state.data["placement"]["R%d" % (i + 1)]["footprint"]["pads"][0]["net"] = "SIG"
        state.data["placement"]["R5"]["footprint"]["pads"][0]["net"] = "SIG"
        from pcbc.board import connect_net
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))

    def test_crossing_nets_no_short(self):
        state = make_state(width_mm=40, height_mm=20)
        fp1 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "A", "x": -1, "y": 0, "size_mm": 1.0},
                                              {"number": "2", "net": "A", "x": 1, "y": 0, "size_mm": 1.0}]}
        fp2 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "B", "x": 0, "y": -1, "size_mm": 1.0},
                                              {"number": "2", "net": "B", "x": 0, "y": 1, "size_mm": 1.0}]}
        state.place("R1", 5, 10, footprint=fp1)
        state.place("R2", 35, 10, footprint=fp1)
        state.place("R3", 20, 4, footprint=fp2)
        state.place("R4", 20, 16, footprint=fp2)
        from pcbc.board import connect_net
        self.assertTrue(connect_net(state, "A", grid_mm=0.5))
        self.assertTrue(connect_net(state, "B", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_ripup_and_reroute(self):
        state = self._two_pads()
        from pcbc.board import connect_net
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        n0 = len(state.data["routing"]["nets"]["SIG"]["segments"])
        # rip-up : on efface SIG and on re-route by-dessus a mur BLK
        state.data["routing"]["nets"]["SIG"] = {"segments": [], "vias": []}
        state.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 18], "layer": "top", "width_mm": 0.2}])
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
        self.assertFalse(errs, [str(v) for v in errs])

    def test_isolated_pad_in_keepout_fails_cleanly(self):
        from pcbc.board import connect_net
        from pcbc.board.router import ROUTE_STATS
        state = self._two_pads()
        # keep-out circulaire around of pad of arrival : no path possible
        state.data["constraints"]["keep_out"].append({"x0": 33, "y0": 8, "x1": 37, "y1": 12})
        ROUTE_STATS["failed_nets"] = []
        self.assertFalse(connect_net(state, "SIG", grid_mm=0.5, max_attempts=3))
        self.assertTrue(any(n == "SIG" for n, _ in ROUTE_STATS["failed_nets"]))

    def test_detour_length_vs_straight(self):
        import math
        from pcbc.board import connect_net
        from pcbc.board.drc import net_length_mm
        state = self._two_pads(width=60, height=30)
        # mur haut : oblige a detour by the bas
        state.route_net("BLK", segments=[{"from": [10, 0], "to": [10, 20], "layer": "top", "width_mm": 0.2},
                                        {"from": [50, 10], "to": [50, 30], "layer": "top", "width_mm": 0.2}])
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        pads = [p for ref, e in state.data["placement"].items() for p in __import__("pcbc.board.drc", fromlist=["_pad_positions"])._pad_positions(ref, e) if p["net"] == "SIG"]
        straight = math.hypot(pads[0]["x"] - pads[1]["x"], pads[0]["y"] - pads[1]["y"])
        routed = net_length_mm(state, "SIG")
        self.assertGreaterEqual(routed, straight - 1e-6)


class TestRouter(unittest.TestCase):
    def _board(self):
        state = make_state(width_mm=30, height_mm=20, ipc_class="2")
        state.place("R1", 5, 10, footprint=rlc_footprint())
        state.place("C1", 25, 10, footprint=rlc_footprint())
        return state

    def test_astar_straight(self):
        from pcbc.board import astar_route
        state = self._board()
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)
        self.assertTrue(result["segments"])

    def test_astar_diagonal_single_segment(self):
        # 8 directions : a diagonale on the grid product A segment,
        # not a escalier of a segment by cellule
        from pcbc.board import astar_route
        state = self._board()
        result = astar_route(state, (5.0, 5.0), (15.0, 15.0), net="IN", grid_mm=0.25)
        self.assertIsNotNone(result)
        self.assertEqual(len(result["segments"]), 1)
        s = result["segments"][0]
        self.assertAlmostEqual(s["from"][0], 5.0)
        self.assertAlmostEqual(s["from"][1], 5.0)
        self.assertAlmostEqual(s["to"][0], 15.0)
        self.assertAlmostEqual(s["to"][1], 15.0)

    def test_astar_diagonal_no_corner_cutting(self):
        # mur vertical haut on the 2 layers : no diagonale not coupe the
        # corner of mur in crossing x=10 in the zone of mur (y>=6), the path
        # passe dessous
        from pcbc.board import astar_route
        state = self._board()
        for lay in ("top", "bottom"):
            state.route_net(f"BLK_{lay}", segments=[{"from": [10, 8], "to": [10, 20], "layer": lay, "width_mm": 0.2}])
        result = astar_route(state, (7.5, 10.5), (12.5, 9.5), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)
        for s in result["segments"]:
            ax, ay = s["from"]; bx, by = s["to"]
            if (ax - 10) * (bx - 10) < 0 and abs(ax - bx) > 1e-9 and abs(ay - by) > 1e-9:
                y_cross = ay + (10 - ax) * (by - ay) / (bx - ax)
                self.assertLess(y_cross, 6.0, f"diagonale coupant the corner of mur: {s}")

    def test_astar_detours_around_partial_wall(self):
        from pcbc.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[{"from": [15, 5], "to": [15, 15], "layer": "top", "width_mm": 0.2}])
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)

    def test_astar_uses_via_when_top_blocked(self):
        from pcbc.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[{"from": [15, 0], "to": [15, 20], "layer": "top", "width_mm": 0.2}])
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)
        self.assertTrue(result["vias"])

    def test_astar_returns_none_when_fully_blocked(self):
        from pcbc.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[
            {"from": [15, 0], "to": [15, 20], "layer": "top", "width_mm": 0.2},
            {"from": [15, 0], "to": [15, 20], "layer": "bottom", "width_mm": 0.2},
        ])
        self.assertIsNone(astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5))

    def test_connect_net_makes_drc_connectivity_clean(self):
        from pcbc.board import connect_net
        state = self._board()
        self.assertTrue(connect_net(state, "IN", grid_mm=0.5))
        self.assertTrue(connect_net(state, "OUT", grid_mm=0.5))
        violations = run_drc(state)
        self.assertFalse(any(v.rule == "net_connectivity" for v in violations))

    def test_connect_net_is_undoable(self):
        from pcbc.board import connect_net
        state = self._board()
        before = len(state.data["history"])
        connect_net(state, "IN", grid_mm=0.5)
        state.revert_to(before)
        self.assertEqual(state.data["routing"]["nets"].get("IN", {}).get("segments", []), [])


GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden", "board1")


def golden_state():
    state = make_state(width_mm=30, height_mm=20, ipc_class="2")
    state.place("R1", 5, 10, footprint=rlc_footprint())
    state.place("C1", 25, 10, footprint=rlc_footprint())
    state.route_net("IN", segments=[{"from": [3.5, 9], "to": [23.5, 9], "layer": "top", "width_mm": 0.3}])
    state.route_net("OUT", segments=[{"from": [6.5, 11], "to": [26.5, 11], "layer": "top", "width_mm": 0.3}])
    return state


class TestGerber(unittest.TestCase):
    def test_golden_files_match(self):
        from pcbc.board import write_gerber
        with tempfile.TemporaryDirectory() as d:
            write_gerber(golden_state(), d, check=False)
            for name in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr"):
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    produced = f.read()
                with open(os.path.join(GOLDEN_DIR, name), encoding="utf-8") as f:
                    expected = f.read()
                self.assertEqual(produced, expected, f"Gerber {name} different of golden")

    def test_export_is_deterministic(self):
        from pcbc.board import write_gerber
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            write_gerber(golden_state(), d1, check=False)
            write_gerber(golden_state(), d2, check=False)
            for name in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr"):
                with open(os.path.join(d1, name)) as a, open(os.path.join(d2, name)) as b:
                    self.assertEqual(a.read(), b.read())

    def test_check_refuses_dirty_board(self):
        from pcbc.board import write_gerber
        state = golden_state()
        state.place("C2", 5.5, 10, footprint=rlc_footprint())  # overlap
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                write_gerber(state, d, check=True)

    def test_bottom_layer_and_via_exported(self):
        from pcbc.board import write_gerber
        state = golden_state()
        state.route_net("IN", segments=[
            {"from": [3.5, 9], "to": [12, 9], "layer": "top", "width_mm": 0.3},
            {"from": [12, 9], "to": [23.5, 9], "layer": "bottom", "width_mm": 0.3},
        ], vias=[{"x": 12, "y": 9, "drill_mm": 0.3, "pad_mm": 0.6}])
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            with open(os.path.join(d, "B.Cu.gbr"), encoding="utf-8") as f:
                bottom = f.read()
            self.assertIn("X12000000Y9000000D03", bottom)  # flash of via
            self.assertIn("D01", bottom)  # trace bottom
            with open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8") as f:
                top = f.read()
            self.assertIn("X12000000Y9000000D03", top)  # via flashed also in top


class TestPlanesMCU(unittest.TestCase):
    """MCU in alim digitale + ADC + Chain of conditionnement analogique :
    each domaine a its plan propre (VDD / VDDA / AGND), without overlap."""

    def _board(self):
        state = make_state(width_mm=60, height_mm=40, ipc_class="2")
        state.add_plane("AGND", "GND", layer="bottom")  # ground plane pleine board
        state.add_plane("VDD", "VDD", layer="top",
                        region={"x0": 0, "y0": 20, "x1": 29.5, "y1": 40})
        state.add_plane("VDDA", "VDDA", layer="top",
                        region={"x0": 30.5, "y0": 20, "x1": 60, "y1": 40},
                        clearance_mm=0.5)
        mcu = {"w_mm": 10, "h_mm": 10, "pads": [
            {"net": "VDD", "x": -3, "y": -3, "size_mm": 1.0},
            {"net": "VDDA", "x": 3, "y": -3, "size_mm": 1.0},
            {"net": "GND", "x": 0, "y": 3, "size_mm": 1.0},
        ]}
        state.place("U1", 28, 30, layer="top", footprint=mcu)
        decoupling = {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": "VDD", "x": -0.5, "y": 0, "size_mm": 0.8},
            {"net": "GND", "x": 0.5, "y": 0, "size_mm": 0.8},
        ]}
        state.place("C1", 8, 25, layer="top", footprint=decoupling)
        # ADC + FEC (front-end analogique) on the plan VDDA
        adc = {"w_mm": 6, "h_mm": 6, "pads": [
            {"net": "VDDA", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0},
        ]}
        state.place("U2", 45, 30, layer="top", footprint=adc)
        state.place("U3", 52, 30, layer="top", footprint=adc)  # FEC
        # vias of descente towards the ground plane AGND (bottom) for each pad GND
        state.route_net("GND", vias=[
            {"x": 28, "y": 33, "drill_mm": 0.3, "pad_mm": 0.6},
            {"x": 8.5, "y": 25, "drill_mm": 0.3, "pad_mm": 0.6},
            {"x": 47, "y": 30, "drill_mm": 0.3, "pad_mm": 0.6},
            {"x": 54, "y": 30, "drill_mm": 0.3, "pad_mm": 0.6},
        ])
        return state

    def test_planes_follow_power_rails_and_connect_pads(self):
        state = self._board()
        # vias GND under the plans VDD/VDDA : anti-pads to provide (waive here)
        state.waive("plane_via_clearance")
        violations = run_drc(state, expected_nets=["VDD", "VDDA", "GND"])
        # VDD : pads of U1 and C1 connected via the plan VDD (no segment necessary)
        # VDDA : pads of U2 and U3 connected via the plan VDDA ; GND via AGND (bottom)
        self.assertEqual(violations, [], f"violations: {violations}")

    def test_overlapping_planes_detected(self):
        state = self._board()
        state.add_plane("VDD2", "VDD2", layer="top",
                        region={"x0": 25, "y0": 20, "x1": 35, "y1": 40})
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "plane_overlap" for v in violations))
        state.undo()
        self.assertFalse(any(v.rule == "plane_overlap" for v in run_drc(state)))

    def test_router_avoids_other_net_plane(self):
        from pcbc.board import astar_route
        state = self._board()
        # route a signal of (5,10) to (55,10) in top : doit happen under the plans
        # (the plans top couvrent y>=20, the route remains in y<20 -> not of via)
        result = astar_route(state, (5, 10), (55, 10), net="SIG", grid_mm=0.5)
        self.assertIsNotNone(result)
        for seg in result["segments"]:
            self.assertEqual(seg["layer"], "top")
            self.assertLess(max(seg["from"][1], seg["to"][1]), 20 - 0.2)


class TestPlanesUSBIsolation(unittest.TestCase):
    """Board with isolation USB (ADuM) : deux partitions isolated, each its
    ground plane propre ; the plans not doivent not itself chevaucher."""

    def _board(self):
        state = make_state(width_mm=60, height_mm=40, ipc_class="2")
        state.add_plane("GND", "GND", layer="bottom",
                        region={"x0": 0, "y0": 0, "x1": 28, "y1": 40})
        state.add_plane("GND_ISO", "GND_ISO", layer="bottom",
                        region={"x0": 32, "y0": 0, "x1": 60, "y1": 40}, clearance_mm=3.0)
        adum = {"w_mm": 8, "h_mm": 6, "pads": [
            {"net": "GND", "x": -3, "y": -2, "size_mm": 1.0},
            {"net": "GND_ISO", "x": 3, "y": -2, "size_mm": 1.0},
            {"net": "VDD", "x": -3, "y": 2, "size_mm": 1.0},
            {"net": "VDD_ISO", "x": 3, "y": 2, "size_mm": 1.0},
        ]}
        state.place("U1", 30, 20, layer="top", footprint=adum)  # ADuM on the barrier
        return state

    def test_isolated_partitions_clean(self):
        state = self._board()
        violations = run_drc(state)
        self.assertFalse(any(v.rule == "plane_overlap" for v in violations))

    def test_overlap_across_isolation_barrier_detected(self):
        state = self._board()
        # shifts the plan isolated on the barrier : overlap with the plan primaire
        state.add_plane("GND_ISO", "GND_ISO", layer="bottom",
                        region={"x0": 25, "y0": 0, "x1": 60, "y1": 40}, clearance_mm=3.0)
        violations = run_drc(state)
        overlaps = [v for v in violations if v.rule == "plane_overlap"]
        self.assertTrue(overlaps)
        self.assertIn("GND", overlaps[0].message)
        self.assertIn("GND_ISO", overlaps[0].message)


class TestAutoPlanes(unittest.TestCase):
    def test_auto_planes_from_schematic(self):
        from pcbc import Component, IO, IOType, new_schematic
        from pcbc.board import auto_planes
        from pcbc.components.passives import Resistor

        class USBConn(Component):
            ref_prefix = "J"

            def __init__(self):
                super().__init__(ios=[
                    IO("VBUS", IOType.POWER, number="1"),
                    IO("GND", IOType.GROUND, number="2"),
                    IO("D", IOType.PASSIVE, number="3"),
                ])

        sch = new_schematic("usb_test")
        j = USBConn()
        j.VBUS.set_power(5.0, plan="usb", current_limit=500)
        j.GND.set_power(0.0, plan="hand")
        j.VBUS = "VBUS"
        j.GND = "GND"
        r = Resistor()
        j.D = r.pin1
        r.pin2 = "SIG"

        state = make_state(width_mm=40, height_mm=30)
        created = auto_planes(state, sch, layer="bottom")
        nets = {p["net"] for p in created}
        self.assertEqual(nets, {"VBUS", "GND"})
        self.assertEqual(state.data["planes"]["usb"]["net"], "VBUS")
        self.assertEqual(state.data["planes"]["hand"]["net"], "GND")


class TestLengthMatching(unittest.TestCase):
    def test_length_match_violation_then_trombone_fixes(self):
        from pcbc.board import add_trombone, net_length_mm
        state = make_state(width_mm=40, height_mm=20, ipc_class="2")
        state.add_length_group("BUS", ["D0", "D1"], tolerance_mm=0.5)
        state.route_net("D0", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top"}])
        state.route_net("D1", segments=[{"from": [0, 8], "to": [16, 8], "layer": "top"}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "length_match" and v.net == "D0" for v in violations))
        l0, l1 = net_length_mm(state, "D0"), net_length_mm(state, "D1")
        add_trombone(state, "D0", l1 - l0, amplitude_mm=1.0)
        self.assertLess(abs(net_length_mm(state, "D0") - l1), 1.5)
        violations = run_drc(state)
        self.assertFalse(any(v.rule == "length_match" for v in violations))
        state.undo()  # undoable

    def test_equal_lengths_pass(self):
        state = make_state(width_mm=40, height_mm=20, ipc_class="2")
        state.add_length_group("BUS", ["A", "B"], tolerance_mm=0.5)
        for i, net in enumerate(("A", "B")):
            state.route_net(net, segments=[{"from": [0, 5 + i], "to": [10, 5 + i], "layer": "top"}])
        self.assertFalse(any(v.rule == "length_match" for v in run_drc(state)))


class TestImpedance(unittest.TestCase):
    def test_width_for_impedance_roundtrip(self):
        from pcbc.board import microstrip_impedance, width_for_impedance
        w = width_for_impedance(50.0, h_mm=1.6, er=4.5, t_mm=0.035)
        self.assertAlmostEqual(microstrip_impedance(w, 1.6, 4.5, 0.035), 50.0, places=1)

    def test_impedance_rule_violation(self):
        from pcbc.board import width_for_impedance
        state = make_state(width_mm=40, height_mm=20, ipc_class="2")
        state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 1.6, "t_mm": 0.035}
        state.add_impedance_rule("USB diff", 90.0, "USB*", tolerance_pct=10.0)
        w_ok = width_for_impedance(90.0, 1.6, 4.5, 0.035)
        state.route_net("USB_DP", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top", "width_mm": w_ok}])
        self.assertFalse(any(v.rule == "impedance_mismatch" for v in run_drc(state)))
        state.route_net("USB_DM", segments=[{"from": [0, 8], "to": [10, 8], "layer": "top", "width_mm": 0.2}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "impedance_mismatch" and v.net == "USB_DM" for v in violations))


class TestRoutingKeepOutAndPreplace(unittest.TestCase):
    def test_routing_keep_out_blocks_traces_not_components(self):
        from pcbc.board import astar_route
        state = make_state(width_mm=30, height_mm=20, ipc_class="2")
        state.add_routing_keep_out(12, 5, 18, 20, reason="zone analogique isolated")
        state.place("U1", 15, 10, footprint=rlc_footprint())  # component allowed
        state.route_net("SIG", segments=[{"from": [5, 10], "to": [25, 10], "layer": "top"}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "routing_keep_out" for v in violations))
        # the router the contourne (by the bas, y < 5)
        result = astar_route(state, (5, 10), (25, 10), net="SIG2", grid_mm=0.5)
        self.assertIsNotNone(result)
        for seg in result["segments"]:
            x0 = min(seg["from"][0], seg["to"][0]); x1 = max(seg["from"][0], seg["to"][0])
            y0 = min(seg["from"][1], seg["to"][1]); y1 = max(seg["from"][1], seg["to"][1])
            if seg["layer"] == "top":
                self.assertFalse(x0 < 18 - 0.2 and x1 > 12 + 0.2 and y0 > 5 - 0.2 and y1 < 20)

    def test_preplace_locks_component(self):
        state = make_state()
        state.preplace("J1", 5, 15, rot=90, footprint={"w_mm": 6, "h_mm": 6})
        self.assertTrue(state.data["placement"]["J1"]["locked"])
        self.assertIn("J1", state.data["constraints"]["fixed_components"])
        state.unlock("J1")
        self.assertFalse(state.data["placement"]["J1"]["locked"])
        state.undo()


class TestNetOptions(unittest.TestCase):
    def test_net_options_dispatch(self):
        state = make_state(width_mm=40, height_mm=20, ipc_class="2")
        state.net_options("USB_DP", width_mm=0.25, clearance_mm=0.5, impedance=90.0,
                          length_group="USB", plane="AGND")
        opts = state.data["rules"]["net_options"]["USB_DP"]
        self.assertEqual(opts["width_mm"], 0.25)
        self.assertEqual(opts["impedance"], 90.0)
        self.assertEqual(opts["length_group"], "USB")
        self.assertEqual(opts["plane"], "AGND")
        self.assertIn("AGND", state.data["planes"])
        self.assertTrue(any(g["name"] == "USB" and "USB_DP" in g["nets"]
                            for g in state.data["rules"]["length_groups"]))
        self.assertTrue(any(r.get("kind") == "impedance" and r.get("net_a") == "USB_DP"
                            for r in state.data["rules"]["custom_rules"]))
        # class_rules reflète the options
        from pcbc.board import class_rules
        self.assertEqual(class_rules(state, "USB_DP")["trace_width_mm"], 0.25)
        self.assertEqual(class_rules(state, "USB_DP")["clearance_mm"], 0.5)
        # undoable
        state.undo()

    def test_two_nets_same_length_group(self):
        state = make_state(width_mm=40, height_mm=20, ipc_class="2")
        state.net_options("D0", length_group="BUS")
        state.net_options("D1", length_group="BUS", tolerance_mm=0.5)
        groups = [g for g in state.data["rules"]["length_groups"] if g["name"] == "BUS"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(set(groups[0]["nets"]), {"D0", "D1"})


SAMPLE_KICAD_MOD = '''(footprint "R_0603_1608Metric" (version 20221018) (generator kicad)
  (layer "F.Cu")
  (attr through_hole)
  (fp_text reference "R1" (at 0 -1.5) (layer "F.SilkS"))
  (pad "1" smd rect (at -0.825 0) (size 0.875 0.95) (layers "F.Cu" "F.Mask"))
  (pad "2" smd rect (at 0.825 0) (size 0.875 0.95) (layers "F.Cu" "F.Mask"))
  (fp_poly (pts (xy -1.6 0.8) (xy 1.6 0.8) (xy 1.6 -0.8) (xy -1.6 -0.8)) (layer "F.CrtYd") (width 0.05))
)'''

SAMPLE_KICAD_SYM = '''(kicad_symbol_lib (version 20231120)
  (symbol "Resistor" (pin_numbers hide) (pin_names (offset 0))
    (property "Reference" "R" (at 0 -3))
    (symbol "Resistor_0_1"
      (pin passive line (at -5.08 0 0) (length 2.54) (name "~" ) (number "1"))
      (pin passive line (at 5.08 0 180) (length 2.54) (name "~") (number "2"))
    )
  )
)'''


class TestRoutePriority(unittest.TestCase):
    def test_priority_orders_route_all(self):
        from pcbc.board.project import BoardProject
        from pcbc import new_schematic, Component, IO, IOType

        class U(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                      IO("B", IOType.PASSIVE, number="2"),
                                      IO("C", IOType.PASSIVE, number="3")])

        sch = new_schematic("t")
        u = U(); u.A = "N_A"; u.B = "N_B"; u.C = "N_C"
        prj = BoardProject(sch, None, width_mm=60, height_mm=40,
                           auto_planes_from_schematic=False)
        pads = [{"name": "1", "net": "N_A", "x": 2, "y": -2, "size_mm": 0.6},
                {"name": "2", "net": "N_B", "x": 2, "y": 0, "size_mm": 0.6},
                {"name": "3", "net": "N_C", "x": 2, "y": 2, "size_mm": 0.6}]
        prj.state.place("U1", 10, 20, footprint={"w_mm": 4, "h_mm": 6, "pads": pads})
        pads_j = [dict(p, x=-p["x"]) for p in pads]
        prj.state.place("J1", 50, 20, footprint={"w_mm": 4, "h_mm": 6, "pads": pads_j})
        prj.priority(_o(prj, "N_C"), _o(prj, "N_A"))
        self.assertEqual(prj.state.data["rules"]["route_priority"], ["N_C", "N_A"])
        order = []
        import importlib as _il
        _pj = _il.import_module("pcbc.board.project")
        _orig = _pj.connect_net
        def _fake(state, net, **kw):
            order.append(net)
            return True
        _pj.connect_net = _fake
        try:
            prj.route_all(grid_mm=0.5)
        finally:
            _pj.connect_net = _orig
        self.assertEqual(order[:2], ["N_C", "N_A"])
        self.assertIn("N_B", order)


class TestFootprintPinChecks(unittest.TestCase):
    """check_footprint_matches_component : nb pads == nb pins, numéros/nets cohérents."""

    def _prj(self):
        from pcbc import new_schematic, Component, IO, IOType
        from pcbc.board.project import BoardProject

        class U(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                      IO("B", IOType.PASSIVE, number="2")])

        sch = new_schematic("fp_check")
        u = U(); u.A = "N_A"; u.B = "N_B"
        return BoardProject(sch, None, width_mm=60, height_mm=40,
                            auto_planes_from_schematic=False), u

    def test_ok_when_pads_match_pins(self):
        prj, u = self._prj()
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"number": "1", "x": -1, "y": 0, "size_mm": 1.0},
            {"number": "2", "x": 1, "y": 0, "size_mm": 1.0}]}
        prj.place(u, 10, 10, footprint=fp)  # ne doit pas lever
        pads = prj.state.data["placement"]["U1"]["footprint"]["pads"]
        self.assertEqual({p["net"] for p in pads}, {"N_A", "N_B"})

    def test_raises_when_pad_count_mismatch(self):
        prj, u = self._prj()
        fp = {"w_mm": 4, "h_mm": 2, "pads": [{"number": "1", "x": 0, "y": 0, "size_mm": 1.0}]}
        with self.assertRaises(ValueError):
            prj.place(u, 10, 10, footprint=fp)

    def test_raises_when_numbers_mismatch(self):
        prj, u = self._prj()
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"number": "1", "x": -1, "y": 0, "size_mm": 1.0},
            {"number": "9", "x": 1, "y": 0, "size_mm": 1.0}]}  # pin "2" sans pad
        with self.assertRaises(ValueError):
            prj.place(u, 10, 10, footprint=fp)

    def test_raises_when_net_names_mismatch(self):
        prj, u = self._prj()
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "N_A", "x": -1, "y": 0, "size_mm": 1.0},
            {"net": "N_X", "x": 1, "y": 0, "size_mm": 1.0}]}  # N_B sans pad
        with self.assertRaises(ValueError):
            prj.place(u, 10, 10, footprint=fp)


class TestKicadLib(unittest.TestCase):
    def test_parse_and_load_footprint(self):
        import tempfile, os
        from pcbc.board.kicad_lib import load_kicad_mod, load_kicad_sym_pins, footprint_for_component
        with tempfile.TemporaryDirectory() as d:
            mod = os.path.join(d, "R_0603_1608Metric.kicad_mod")
            sym = os.path.join(d, "device.kicad_sym")
            open(mod, "w").write(SAMPLE_KICAD_MOD)
            open(sym, "w").write(SAMPLE_KICAD_SYM)
            fp = load_kicad_mod(mod)
            self.assertAlmostEqual(fp["w_mm"], 3.2, places=2)
            self.assertAlmostEqual(fp["h_mm"], 1.6, places=2)
            self.assertEqual(len(fp["pads"]), 2)
            self.assertAlmostEqual(fp["pads"][0]["x"], -0.825, places=2)
            pins = load_kicad_sym_pins(sym, "Resistor")
            self.assertEqual(pins, {"1": "~", "2": "~"})
            fp2 = footprint_for_component(d, "R_0603_1608Metric", {"1": "SIG_IN", "2": "SIG_OUT"})
            self.assertEqual(fp2["pads"][0]["net"], "SIG_IN")

    def test_missing_footprint_raises(self):
        from pcbc.board.kicad_lib import kicad_footprint
        with self.assertRaises(FileNotFoundError):
            kicad_footprint("/nonexistent", "Nope")


class TestPlaneStrategy(unittest.TestCase):
    def test_strategy_4l(self):
        from pcbc.board import BoardState
        from pcbc.board.planes import apply_plane_strategy
        from pcbc import new_schematic, Component, IO, IOType

        class Reg(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("VOUT", IOType.POWER, number="1"),
                                      IO("GND", IOType.GROUND, number="2")])

        sch = new_schematic("strat")
        u = Reg()
        u.VOUT.set_power(3.3, plan="v3v3")
        u.GND.set_power(0.0, plan="hand")
        u.VOUT = "V3V3"
        u.GND = "GND"
        state = BoardState()
        state.set_board(80, 60, layers=4, ipc_class="2")
        planes = apply_plane_strategy(state, sch, stackup="4L")
        layers = {p["layer"] for p in planes}
        self.assertEqual(layers, {"L2", "L3"})
        self.assertEqual(state.data["board"]["signal_layers"], ["L1", "L4"])
        gnd = [p for p in planes if p["net"] == "GND"][0]
        self.assertEqual(gnd["layer"], "L2")
        v3v3 = [p for p in planes if p["net"] == "V3V3"][0]
        self.assertEqual(v3v3["layer"], "L3")
        self.assertEqual(run_drc(state), [])

    def test_strategy_2l_splits_power_regions(self):
        from pcbc.board import BoardState
        from pcbc.board.planes import apply_plane_strategy
        from pcbc import new_schematic, Component, IO, IOType

        class Reg2(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("VOUT", IOType.POWER, number="1"),
                                      IO("VIN", IOType.POWER, number="2"),
                                      IO("GND", IOType.GROUND, number="3")])

        sch = new_schematic("strat2l")
        u = Reg2()
        u.VOUT.set_power(3.3, plan="v3v3")
        u.VIN.set_power(5.0, plan="usb")
        u.GND.set_power(0.0, plan="hand")
        u.VOUT = "V3V3"; u.VIN = "VBUS"; u.GND = "GND"
        state = BoardState()
        state.set_board(80, 60, layers=2, ipc_class="2")
        planes = apply_plane_strategy(state, sch, stackup="2L")
        self.assertEqual(state.data["board"]["layers"], 2)
        gnd = [q for q in planes if q["net"] == "GND"][0]
        self.assertEqual(gnd["layer"], "bottom")
        pwrs = [q for q in planes if q["layer"] == "top"]
        self.assertEqual(len(pwrs), 2)
        self.assertFalse(any(v.rule == "plane_overlap" for v in run_drc(state)))


class TestDiffPair(unittest.TestCase):
    def test_diff_pair_declaration_routing_and_drc(self):
        from pcbc.board.drc import run_drc
        from pcbc.board.router import route_diff_pair, connect_net
        state = make_state(width_mm=60, height_mm=40)
        state.place("U1", 10, 20, footprint={"w_mm": 4, "h_mm": 4,
                   "pads": [{"name": "DP", "net": "USB_DP", "x": 2, "y": -2, "size_mm": 0.6},
                            {"name": "DM", "net": "USB_DM", "x": 2, "y": 2, "size_mm": 0.6}]})
        state.place("J1", 50, 20, footprint={"w_mm": 4, "h_mm": 4,
                   "pads": [{"name": "DP", "net": "USB_DP", "x": -2, "y": -2, "size_mm": 0.6},
                            {"name": "DM", "net": "USB_DM", "x": -2, "y": 2, "size_mm": 0.6}]})
        rule = state.diff_pair("USB", "USB_DP", "USB_DM", tolerance_mm=0.5,
                               width_mm=0.2, impedance=90.0)
        self.assertEqual(rule["nets"], ["USB_DP", "USB_DM"])
        # length group auto created
        groups = state.data["rules"]["length_groups"]
        self.assertTrue(any(g["name"] == "diff:USB" and set(g["nets"]) == {"USB_DP", "USB_DM"}
                            for g in groups))
        # routing of deux nets + length matching auto
        self.assertTrue(route_diff_pair(state, "USB", grid_mm=0.5))
        v = run_drc(state)
        self.assertFalse(any(x.rule in ("diff_pair_skew", "diff_pair_width",
                                        "net_connectivity") for x in v))
        # skew volontaire -> DRC the detecte
        state.route_net("USB_DM", segments=[{"from": [48, 22], "to": [12, 22], "layer": "top",
                                              "width_mm": 0.2},
                                             {"from": [30, 22], "to": [30, 10], "layer": "top",
                                              "width_mm": 0.2},
                                             {"from": [30, 10], "to": [12, 10], "layer": "top",
                                              "width_mm": 0.2}], width_mm=0.2)
        v = run_drc(state)
        self.assertTrue(any(x.rule == "diff_pair_skew" for x in v))
        # undoable : the rule disparait with undo
        n = len(state.data["history"])
        state.undo()
        # width identique exigee
        state2 = make_state(width_mm=60, height_mm=40)
        state2.diff_pair("P", "A", "B", width_mm=0.2)
        state2.net_options("B", width_mm=0.4)
        state2.route_net("A", segments=[{"from": [0, 0], "to": [10, 0], "layer": "top"}])
        state2.route_net("B", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top"}])
        v = run_drc(state2)
        self.assertTrue(any(x.rule == "diff_pair_width" for x in v))

    def test_route_all_handles_diff_pairs(self):
        from pcbc.board.project import BoardProject
        from pcbc.board.drc import run_drc, net_length_mm
        from pcbc import new_schematic, Component, IO, IOType

        class U(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("DP", IOType.PASSIVE, number="1"),
                                      IO("DM", IOType.PASSIVE, number="2")])

        sch = new_schematic("t")
        u = U(); u.DP = "USB_DP"; u.DM = "USB_DM"
        prj = BoardProject(sch, None, width_mm=60, height_mm=40,
                           auto_planes_from_schematic=False)
        prj.state.place("U1", 10, 20, footprint={"w_mm": 4, "h_mm": 4,
            "pads": [{"name": "1", "net": "USB_DP", "x": 2, "y": -2, "size_mm": 0.6},
                     {"name": "2", "net": "USB_DM", "x": 2, "y": 2, "size_mm": 0.6}]})
        prj.state.place("J1", 50, 20, footprint={"w_mm": 4, "h_mm": 4,
            "pads": [{"name": "1", "net": "USB_DP", "x": -2, "y": -2, "size_mm": 0.6},
                     {"name": "2", "net": "USB_DM", "x": -2, "y": 2, "size_mm": 0.6}]})
        prj.diff_pair(_o(prj, "USB_DP"), _o(prj, "USB_DM"), label="USB", tolerance_mm=0.5, width_mm=0.2)
        res = prj.route_all(grid_mm=0.5)
        self.assertTrue(res["USB"])
        errs = [x for x in run_drc(prj.state) if x.severity == "error"]
        self.assertFalse(errs)
        skew = abs(net_length_mm(prj.state, "USB_DP") - net_length_mm(prj.state, "USB_DM"))
        self.assertLessEqual(skew, 0.5 + 1e-9)

    def test_route_all_length_matches_groups_and_impedance_sets_width(self):
        from pcbc.board.project import BoardProject
        from pcbc.board.drc import run_drc, net_length_mm
        from pcbc import new_schematic, Component, IO, IOType

        class U(Component):
            ref_prefix = "U"
            def __init__(self):
                super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                      IO("B", IOType.PASSIVE, number="2")])

        sch = new_schematic("t")
        u = U(); u.A = "N1"; u.B = "N2"
        prj = BoardProject(sch, None, width_mm=80, height_mm=40,
                           auto_planes_from_schematic=False)
        prj.state.place("U1", 10, 30, footprint={"w_mm": 6, "h_mm": 4,
            "pads": [{"name": "1", "net": "N1", "x": 2, "y": -8, "size_mm": 0.6},
                     {"name": "2", "net": "N2", "x": 2, "y": 8, "size_mm": 0.6}]})
        prj.state.place("J1", 70, 30, footprint={"w_mm": 6, "h_mm": 4,
            "pads": [{"name": "1", "net": "N1", "x": -2, "y": -8, "size_mm": 0.6},
                     {"name": "2", "net": "N2", "x": -2, "y": 8, "size_mm": 0.6}]})
        prj.net_options(_o(prj, "N1"), length_group="BUS", tolerance_mm=0.5)
        prj.net_options(_o(prj, "N2"), length_group="BUS", tolerance_mm=0.5, impedance=50.0)
        # width auto calculee for Z0=50 : NOT of snap grille (2N+1) when a
        # regle of impedance applies — the width is imposee by Z0
        w = prj.state.data["rules"]["net_options"]["N2"]["width_mm"]
        from pcbc.board.impedance import width_for_impedance, stackup_of
        st = stackup_of(prj.state)
        self.assertAlmostEqual(w, width_for_impedance(50.0, st["h_mm"], st["er"], st["t_mm"]), places=6)
        self.assertAlmostEqual(w, 2.973, places=2)  # width Z0 exacte, no snappee
        # _g doit suivre the grid real of the board (default 0.05)
        res = prj.route_all(grid_mm=0.5)
        self.assertTrue(res["N1"] and res["N2"])
        errs = [x for x in run_drc(prj.state)
                if x.severity == "error" and x.rule in ("length_match", "impedance_mismatch",
                                                       "net_connectivity")]
        self.assertFalse(errs)
        skew = abs(net_length_mm(prj.state, "N1") - net_length_mm(prj.state, "N2"))
        self.assertLessEqual(skew, 0.5 + 1e-9)


class TestViaTypes(unittest.TestCase):
    def test_via_types_and_antipads(self):
        from pcbc.board import BoardState
        from pcbc.board.planes import apply_plane_strategy
        state = make_state(width_mm=40, height_mm=30)
        state.data["board"]["layers"] = 4
        state.data["board"]["signal_layers"] = ["L1", "L4"]
        state.add_plane("AGND", "GND", layer="L2")
        state.route_net("SIG", vias=[{"x": 20, "y": 15, "drill_mm": 0.2, "pad_mm": 0.4,
                                      "type": "blind", "from_layer": "L1", "to_layer": "L2"}])
        # via of a other net crossing the plan L2 -> anti-pad auto-generated, DRC clean
        v = run_drc(state)
        self.assertFalse(any(x.rule == "plane_via_clearance" and x.net == "SIG" for x in v))
        antipads = state.data["planes"]["AGND"]["antipads"]
        self.assertEqual(len(antipads), 1)
        self.assertGreaterEqual(antipads[0]["r"], 0.4 / 2 + 0.5 - 1e-9)
        # if on supprime the anti-pad of plan, the DRC doit the detect (error)
        state.data["planes"]["AGND"]["antipads"].clear()
        from pcbc.board import drc as drc_mod
        orig = drc_mod.sync_plane_antipads
        drc_mod.sync_plane_antipads = lambda s: None  # state tampered to the hand
        try:
            v = run_drc(state)
        finally:
            drc_mod.sync_plane_antipads = orig
        self.assertTrue(any(x.rule == "plane_via_clearance" and x.net == "SIG" for x in v))
        # via of same net that the plan : OK
        state.route_net("GND", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])
        v = run_drc(state)
        self.assertFalse(any(x.rule == "plane_via_clearance" and x.net == "GND" for x in v))
        # microvia on more of a layer -> refused
        state.route_net("SIG2", vias=[{"x": 10, "y": 10, "drill_mm": 0.1, "pad_mm": 0.2,
                                        "type": "micro", "from_layer": "L1", "to_layer": "L3"}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "via_type" and x.net == "SIG2" for x in v))


class TestOutlineAndNPTH(unittest.TestCase):
    def test_default_outline_is_rectangle(self):
        from pcbc.board.geometry import outline_polygon
        state = make_state(width_mm=40, height_mm=30)
        self.assertEqual(outline_polygon(state.data["board"]),
                         [(0.0, 0.0), (40.0, 0.0), (40.0, 30.0), (0.0, 30.0)])

    def test_polygon_outline_drc(self):
        # board in "L" : the point (45, 45) is IN the box 50x50 goal OUT of polygon
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
        state.place("R1", 45, 45, footprint={"w_mm": 2, "h_mm": 2})
        v = run_drc(state)
        self.assertTrue(any(x.rule == "board_outline" and x.ref == "R1" for x in v))
        state.place("C1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
        v = run_drc(state)
        self.assertTrue(any(x.ref == "R1" and x.rule == "board_outline" for x in v))
        self.assertFalse(any(x.ref == "C1" and x.rule == "board_outline" for x in v))

    def test_segment_outside_polygon_detected(self):
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
        state.route_net("SIG", segments=[{"from": [5, 5], "to": [45, 45], "layer": "top"}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "board_outline" and x.net == "SIG" for x in v))

    def test_set_outline_undoable(self):
        state = make_state()
        state.set_outline([[0, 0], [10, 0], [10, 10], [0, 10]])
        self.assertEqual(len(state.data["board"]["outline"]), 4)
        state.undo()
        self.assertIsNone(state.data["board"]["outline"])

    def test_npth_circle_drc_clearance(self):
        state = make_state(width_mm=50, height_mm=50)
        state.add_npth(25, 25, diameter_mm=3.2)
        # trace passant in the hole -> violation npth_clearance
        state.route_net("SIG", segments=[{"from": [5, 25], "to": [45, 25], "layer": "top"}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "npth_clearance" and x.net == "SIG" for x in v))
        # trace loin of hole -> OK
        state2 = make_state(width_mm=50, height_mm=50)
        state2.add_npth(25, 25, diameter_mm=3.2)
        state2.route_net("SIG", segments=[{"from": [5, 5], "to": [20, 5], "layer": "top"}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule == "npth_clearance" for x in v2))

    def test_npth_slot_and_component(self):
        state = make_state(width_mm=50, height_mm=50)
        state.add_npth_slot(25, 25, width_mm=3.0, length_mm=10.0, angle=0)
        state.place("R1", 25, 25, footprint={"w_mm": 2, "h_mm": 2})
        v = run_drc(state)
        self.assertTrue(any(x.rule == "npth_clearance" and x.ref == "R1" for x in v))

    def test_npth_polygon_shape(self):
        state = make_state(width_mm=50, height_mm=50)
        state.add_npth(25, 25, shape={"type": "polygon",
                                      "points": [[-3, -2], [3, -2], [3, 2], [-3, 2]]})
        state.route_net("SIG", segments=[{"from": [24, 25], "to": [26, 25], "layer": "top"}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "npth_clearance" and x.net == "SIG" for x in v))

    def test_npth_undo_and_remove(self):
        state = make_state()
        state.add_npth(10, 10, diameter_mm=3.0)
        state.add_npth_slot(20, 20, width_mm=2.0, length_mm=6.0)
        self.assertEqual(len(state.data["board"]["npth"]), 2)
        state.undo()  # annule the slot
        self.assertEqual(len(state.data["board"]["npth"]), 1)
        state.remove_npth(0)
        self.assertEqual(state.data["board"]["npth"], [])
        state.undo()  # restaure the hole rond
        self.assertEqual(len(state.data["board"]["npth"]), 1)

    def test_npth_invalid_args(self):
        state = make_state()
        with self.assertRaises(ValueError):
            state.add_npth(5, 5)
        with self.assertRaises(ValueError):
            state.add_npth(5, 5, diameter_mm=-1)
        with self.assertRaises(ValueError):
            state.set_outline([[0, 0], [1, 1]])

    def test_gerber_polygon_outline_and_drill(self):
        from pcbc.board import write_gerber
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
        state.add_npth(10, 10, diameter_mm=3.2)
        state.add_npth_slot(40, 10, width_mm=2.0, length_mm=8.0, angle=90)
        state.route_net("SIG", segments=[{"from": [5, 5], "to": [20, 5], "layer": "top"}],
                        vias=[{"x": 20, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6}])
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=False)
            self.assertIn(os.path.join(d, "drill.drl"), files)
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
            # polygon closed : 6 vertices + return at start (before the regions NPTH)
            contour = edge.split("G36*")[0]
            self.assertEqual(contour.count("D01*"), 6)
            self.assertIn("X30000000Y30000000", edge)
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn("METRIC,TZ", drill)
            self.assertIn(";TYPE=PLATED", drill)
            self.assertIn(";TYPE=NON_PLATED", drill)
            self.assertIn("T01C0.300", drill)   # via PTH
            self.assertIn("C3.200", drill)        # NPTH rond
            self.assertIn("C2.000", drill)        # slot
            self.assertIn("G85", drill)          # slot in commande G85
            self.assertIn("X20.0000Y5.0000", drill)

    def test_gerber_default_rectangle_unchanged(self):
        from pcbc.board import write_gerber
        with tempfile.TemporaryDirectory() as d:
            write_gerber(golden_state(), d, check=False)
            with open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8") as f:
                produced = f.read()
            with open(os.path.join(GOLDEN_DIR, "Edge.Cuts.gbr"), encoding="utf-8") as f:
                self.assertEqual(produced, f.read())

    def test_render_svg_polygon_and_npth(self):
        from pcbc.board import render_svg
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
        state.add_npth(10, 10, diameter_mm=3.2)
        state.add_npth_slot(40, 10, width_mm=2.0, length_mm=8.0, angle=90)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.svg")
            render_svg(state, path)
            svg = open(path, encoding="utf-8").read()
        self.assertIn("<path d=\"M0.0,0.0", svg)
        self.assertIn("<circle", svg)
        self.assertIn("rotate(90.0", svg)

    def test_router_avoids_npth(self):
        from pcbc.board import connect_net
        state = make_state(width_mm=40, height_mm=20)
        state.add_npth(20, 10, diameter_mm=6.0)
        state.place("R1", 5, 10, footprint={"w_mm": 2, "h_mm": 1,
                                             "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                                                      {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]})
        state.place("R2", 35, 10, footprint={"w_mm": 2, "h_mm": 1,
                                             "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                                                      {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]})
        self.assertTrue(connect_net(state, "SIG"))
        v = run_drc(state)
        self.assertFalse(any(x.rule == "npth_clearance" for x in v), [str(x) for x in v])


class TestHaloRefcount(unittest.TestCase):
    def test_halo_8_directions_count_uncount(self):
        """Halo dynamique des pistes (refcount + masque de nets par pixel) : on
        pose 8 segments du net A en etoile dans les 8 directions au centre d'une
        board etroite -> le net B (mur A bloque) ne passe pas ; on retire les 8
        segments un par un -> B ne passe plus qu'apres le dernier (compteur a 0)."""
        from pcbc.board import connect_net
        from pcbc.board.placement import prefill_grid
        dirs = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]

        def fresh_state():
            state = make_state(width_mm=30, height_mm=8)
            fp = {"w_mm": 2, "h_mm": 1,
                  "pads": [{"net": "B", "x": -1, "y": 0, "size_mm": 1.0},
                           {"net": "B", "x": 1, "y": 0, "size_mm": 1.0}]}
            state.place("RB1", 2, 4, footprint=fp)
            state.place("RB2", 28, 4, footprint=fp)
            prefill_grid(state)
            return state

        # temoin : sans halo, B passe
        self.assertTrue(connect_net(fresh_state(), "B", time_budget_ms=300, max_attempts=4))

        import json as _json
        from pcbc.board.router_rust import pcbc_rust

        def halo_sum():
            return _json.loads(pcbc_rust.halo_info())["sum"]

        from pcbc.board.router_rust import pcbc_rust as _pr
        _pr.halo_clear()
        state = fresh_state()
        sum0 = halo_sum()
        self.assertEqual(sum0, 0)
        # 8 segments du net A en etoile au centre (15,4), rayon 10 mm, 8 directions,
        # sur les 2 couches
        segs = []
        for dx, dy in dirs:
            for layer in ("top", "bottom"):
                seg = {"from": [15 - 10 * dx, 4 - 10 * dy], "to": [15 + 10 * dx, 4 + 10 * dy],
                       "layer": layer, "width_mm": 0.2}
                state.add_segment("A", seg)
                segs.append(seg)
        self.assertGreater(halo_sum(), sum0)
        # on retire 15 segments sur 16 : refcount toujours > sum0
        for seg in segs[:15]:
            state.remove_segment("A", state.data["routing"]["nets"]["A"]["segments"].index(seg))
        self.assertGreater(halo_sum(), sum0)
        # le 16e : tous les refcounts de A retombent -> retour au niveau initial
        state.remove_segment("A", 0)
        self.assertEqual(halo_sum(), sum0)
        # et B repasse
        self.assertTrue(connect_net(state, "B", time_budget_ms=300, max_attempts=4))

    def test_halo_croisement_change_de_couche(self):
        """Croisement simple : le net B (vertical) croise le halo du net A
        (horizontal, top) -> B doit changer de couche (via) avant d'entrer dans
        le halo, passer dessous, puis revenir en top apres. Verif : B route,
        >= 2 vias, pas de net_clearance."""
        from pcbc.board import connect_net
        from pcbc.board.placement import prefill_grid
        state = make_state(width_mm=30, height_mm=8)
        fpB = {"w_mm": 1, "h_mm": 1,
               "pads": [{"net": "B", "x": 0, "y": 0, "size_mm": 1.0}]}
        state.place("RB1", 15, 1, footprint=fpB)  # pad B en (15,1)
        state.place("RB2", 15, 7, footprint=fpB)  # pad B en (15,7)
        prefill_grid(state)
        # mur A horizontal en travers, top uniquement
        state.add_segment("A", {"from": [5, 4], "to": [25, 4], "layer": "top", "width_mm": 0.2})
        self.assertTrue(connect_net(state, "B", time_budget_ms=300, max_attempts=4))
        vias = state.data["routing"]["nets"]["B"].get("vias", [])
        self.assertGreaterEqual(len(vias), 2, "B doit poser des vias pour changer de couche")
        v = run_drc(state)
        self.assertFalse(any(x.rule == "net_clearance" and x.severity == "error" for x in v),
                         [str(x) for x in v])
        v = run_drc(state)
        self.assertFalse(any(x.rule == "net_clearance" and x.severity == "error" for x in v),
                         [str(x) for x in v])


class TestExoticExtensions(unittest.TestCase):
    def test_arc_outline_drc_and_gerber(self):
        from pcbc.board import write_gerber
        state = make_state(width_mm=40, height_mm=40)
        # corner upper gauche in quart of circle concave (encoche), center (0,0) r=20
        state.set_outline([[20, 0], [40, 0], [40, 40], [0, 40], [0, 20],
                           {"arc": {"to": [20, 0], "center": [0, 0], "clockwise": True}}])
        state.place("R1", 5, 25, footprint={"w_mm": 2, "h_mm": 2})   # dedans (out of disque)
        v = run_drc(state)
        self.assertFalse(any(x.rule == "board_outline" for x in v), [str(x) for x in v])
        state.place("C1", 5, 5, footprint={"w_mm": 2, "h_mm": 2})    # in the encoche -> out board
        v = run_drc(state)
        self.assertTrue(any(x.rule == "board_outline" and x.ref == "C1" for x in v))
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
        self.assertIn("G02*", edge)  # arc CW
        self.assertIn("I", edge)     # center relatif I/J

    def test_cutout_drc_and_undo(self):
        state = make_state(width_mm=50, height_mm=50)
        state.add_cutout([[20, 20], [30, 20], [30, 30], [20, 30]])
        state.place("R1", 25, 25, footprint={"w_mm": 2, "h_mm": 2})  # in the Cutout
        v = run_drc(state)
        self.assertTrue(any(x.rule == "board_outline" and x.ref == "R1" for x in v))
        self.assertTrue(any(x.rule == "cutout_clearance" and x.ref == "R1" for x in v))
        state.undo()  # annule placement, not the Cutout
        state.remove_cutout(0)
        self.assertEqual(state.data["board"]["cutouts"], [])
        state.undo()
        self.assertEqual(len(state.data["board"]["cutouts"]), 1)

    def test_cutout_in_edge_cuts(self):
        from pcbc.board import write_gerber
        state = make_state(width_mm=50, height_mm=50)
        state.add_cutout([[20, 20], [30, 20], [30, 30], [20, 30]])
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
        self.assertIn("X20000000Y20000000", edge)
        self.assertEqual(edge.count("D02*"), 2)  # outline + Cutout

    def test_npth_flashed_in_edge_cuts(self):
        from pcbc.board import write_gerber
        state = make_state(width_mm=50, height_mm=50)
        state.add_npth(10, 10, diameter_mm=3.2)
        state.add_npth_slot(30, 30, width_mm=2.0, length_mm=8.0, angle=0)
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
        self.assertIn("D03*", edge)       # flash of hole rond
        self.assertIn("G36*", edge)     # region of slot
        self.assertIn("C,3.200000", edge)  # aperture of hole

    def test_ipc2581_export(self):
        import xml.etree.ElementTree as ET
        from pcbc.board import write_ipc2581
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[0, 0], [50, 0], [50, 30], {"arc": {"to": [30, 50], "center": [40, 40], "clockwise": True}}, [0, 50]])
        state.add_cutout([[40, 5], [45, 5], [45, 10], [40, 10]])
        state.add_npth(10, 10, diameter_mm=3.2)
        state.route_net("SIG", segments=[{"from": [5, 5], "to": [20, 5], "layer": "top"}],
                        vias=[{"x": 20, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6}])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.xml")
            write_ipc2581(state, path)
            tree = ET.parse(path)
        root = tree.getroot()
        self.assertEqual(root.tag, "IPC-2581")
        self.assertEqual(root.get("units"), "MM")
        profile = root.find("./Step/Profile")
        polys = profile.findall("Polygon")
        self.assertEqual(len(polys), 2)  # outer + cutout
        self.assertEqual(polys[0].get("role"), "Outer")
        self.assertIsNotNone(profile.find(".//Arc"))  # arc of outline
        tools = root.findall(".//DrillTool")
        plated = [t for t in tools if t.get("plated") == "Yes"]
        non_plated = [t for t in tools if t.get("plated") == "No"]
        self.assertEqual(len(plated), 1)
        self.assertEqual(plated[0].get("diameter_mm"), "0.3000")
        self.assertEqual(len(non_plated), 1)
        holes = root.findall(".//Drill/Hole")
        self.assertEqual(len(holes), 2)  # via PTH + NPTH
        self.assertTrue(any(h.get("plated") == "No" for h in holes))
        traces = root.findall(".//Layer[@name='F.Cu']/Feature/Trace")
        self.assertEqual(len(traces), 1)

    def test_router_avoids_cutout(self):
        from pcbc.board import connect_net
        state = make_state(width_mm=40, height_mm=20)
        state.add_cutout([[18, 4], [22, 4], [22, 16], [18, 16]])
        fp = {"w_mm": 2, "h_mm": 1,
              "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                       {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
        state.place("R1", 5, 10, footprint=fp)
        state.place("R2", 35, 10, footprint=fp)
        self.assertTrue(connect_net(state, "SIG"))
        v = run_drc(state)
        self.assertFalse(any(x.rule == "cutout_clearance" for x in v), [str(x) for x in v])


class TestFootprintDSL(unittest.TestCase):
    def test_builder_chainable_and_dict(self):
        from pcbc.board import Footprint, footprint
        fp = footprint(4.0, 2.0).pad("1", net="SIG", x=-2, y=0, size_mm=1.0) \
                               .pad("2", net="GND", x=2, y=0, shape="rect", w_mm=1.6, h_mm=0.8)
        self.assertIsInstance(fp, Footprint)
        d = fp.to_dict()
        self.assertEqual((d["w_mm"], d["h_mm"]), (4.0, 2.0))
        self.assertEqual(len(d["pads"]), 2)
        self.assertEqual(d["pads"][1]["shape"], "rect")
        with self.assertRaises(ValueError):
            footprint(-1, 2)
        with self.assertRaises(ValueError):
            footprint(2, 2).pad("1", shape="hex")
        with self.assertRaises(ValueError):
            footprint(2, 2).pad("1", shape="rect", w_mm=1)

    def test_place_accepts_footprint_object(self):
        from pcbc.board import footprint
        state = make_state()
        fp = footprint(4, 2).pad("1", x=-2, size_mm=1.0).pad("2", x=2, size_mm=1.0)
        state.place("R1", 10, 10, footprint=fp)
        self.assertEqual(state.data["placement"]["R1"]["footprint"]["w_mm"], 4.0)
        v = run_drc(state)
        self.assertEqual(v, [])
        state.undo()
        self.assertNotIn("R1", state.data["placement"])

    def test_rect_pad_in_gerber(self):
        from pcbc.board import footprint, write_gerber
        state = make_state(width_mm=30, height_mm=20)
        fp = footprint(4, 2).pad("1", net="A", x=-2, size_mm=1.0) \
                           .pad("2", net="B", x=2, shape="rect", w_mm=1.6, h_mm=0.8)
        state.place("U1", 15, 10, footprint=fp)
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            top = open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8").read()
        self.assertIn("R,1.600000X0.800000", top)  # aperture rect
        self.assertIn("C,1.000000", top)          # aperture ronde
        self.assertEqual(top.count("D03*"), 2)     # 2 flashs of pads


class TestKicadWrite(unittest.TestCase):
    def _lib(self):
        from pcbc.board import lib, footprint
        l = lib("mylib")
        l.add("Resistor0603", ref="R", value="Resistor",
              footprint="Resistor_SMD:R_0603_1608Metric",
              pins=[("1", "~", "passive"), ("2", "~", "passive")])
        l.add("MyConn", ref="J",
              pins=[("1", "SIG", "passive"), ("2", "GND", "power_in"), ("3", "NC", "nc")],
              fp=footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6, drill_mm=1.0)
                            .pad("2", x=0, y=0, shape="rect", w_mm=2.0, h_mm=1.0)
                            .pad("3", x=0, y=3, size_mm=1.6, drill_mm=1.0))
        return l

    def test_sym_structure_kicad8(self):
        from pcbc.board.kicad_write import write_kicad_sym
        from pcbc.board.kicad_lib import parse_sexpr, _find_all, _find
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mylib.kicad_sym")
            write_kicad_sym(self._lib().symbols, path)
            tree = parse_sexpr(open(path, encoding="utf-8").read())
        self.assertEqual(str(_find(tree, "version")[1]), "20231120")
        self.assertIsNotNone(_find(tree, "generator"))
        syms = _find_all(tree, "symbol")
        names = [str(s[1]).strip('"') for s in syms if isinstance(s[1], str)]
        self.assertIn("Resistor0603", names)
        self.assertIn("MyConn", names)
        conn = next(s for s in syms if str(s[1]).strip('"') == "MyConn")
        props = {str(p[1]).strip('"'): str(p[2]).strip('"') for p in _find_all(conn, "property")}
        self.assertEqual(props["Reference"], "J")
        self.assertEqual(props["Footprint"], "mylib:MyConn")
        pins = _find_all(conn, "pin")
        self.assertEqual(len(pins), 3)
        elec = [str(p[1]) for p in pins]
        self.assertEqual(elec, ["passive", "power_in", "no_connect"])
        self.assertIsNotNone(_find(pins[0], "name"))
        self.assertIsNotNone(_find(pins[0], "number"))
        self.assertIsNotNone(_find(pins[0], "at"))
        self.assertIsNotNone(_find(pins[0], "length"))
        unit = next(u for u in _find_all(conn, "symbol")
                    if str(u[1]).strip('"').endswith("_0_1"))
        self.assertIsNotNone(_find(unit, "rectangle"))  # unit graphique

    def test_roundtrip_with_kcadlib(self):
        from pcbc.board import kcadlib
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mylib.kicad_sym")
            self._lib().save(path)
            lib2 = kcadlib(path)
            self.assertIn("Resistor0603", lib2.symbols())
            R = lib2.get("Resistor0603", value="10k")
            self.assertEqual(R.ref_prefix, "R")
            self.assertEqual(R.footprint, "Resistor_SMD:R_0603_1608Metric")
            self.assertEqual(sorted(io.number for io in R._ios.values()), ["1", "2"])
            J = lib2.get("MyConn")
            self.assertEqual(J.footprint, "mylib:MyConn")

    def test_kicad_mod_structure_and_roundtrip(self):
        from pcbc.board.kicad_write import write_kicad_mod
        from pcbc.board.kicad_lib import parse_sexpr, load_kicad_mod, _find_all, _find
        from pcbc.board import footprint
        fp = footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6, drill_mm=1.0) \
                          .pad("2", x=0, y=0, shape="rect", w_mm=2.0, h_mm=1.0)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "MyConn.kicad_mod")
            write_kicad_mod(fp, "MyConn", path)
            tree = parse_sexpr(open(path, encoding="utf-8").read())
            self.assertEqual(str(_find(tree, "version")[1]), "20221018")
            pads = _find_all(tree, "pad")
            self.assertEqual(len(pads), 2)
            self.assertEqual(str(pads[0][2]).strip('"'), "thru_hole")
            self.assertIsNotNone(_find(pads[0], "drill"))
            self.assertEqual(str(pads[1][3]).strip('"'), "rect")
            self.assertIsNotNone(_find_all(tree, "fp_rect"))  # courtyard
            loaded = load_kicad_mod(path)
        self.assertAlmostEqual(loaded["w_mm"], 8.5)  # encombrement lu from the courtyard
        self.assertEqual(len(loaded["pads"]), 2)

    def test_tht_pad_drill_in_drill_file(self):
        from pcbc.board import lib, footprint, write_gerber
        state = make_state(width_mm=30, height_mm=20)
        fp = footprint(8, 4).pad("1", x=-2, size_mm=1.6, drill_mm=1.0).pad("2", x=2, size_mm=1.6, drill_mm=1.0)
        state.place("J1", 15, 10, footprint=fp)
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
        self.assertIn(";TYPE=PLATED", drill)
        self.assertIn("C1.000", drill)
        self.assertIn("X13.0000Y10.0000", drill)


class TestTraceReport(unittest.TestCase):
    def test_trace_report_fields_and_clearance(self):
        from pcbc.board import trace_report
        state = make_state(width_mm=40, height_mm=20)
        state.route_net("A", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top", "width_mm": 0.4}])
        state.route_net("B", segments=[{"from": [0, 7], "to": [10, 7], "layer": "top", "width_mm": 0.2}])
        state.route_net("C", segments=[{"from": [0, 5], "to": [10, 5], "layer": "bottom"}])
        rep = trace_report(state)
        self.assertEqual(len(rep), 3)
        ra = next(r for r in rep if r["net"] == "A")
        self.assertEqual(ra["length_mm"], 10.0)
        self.assertEqual(ra["width_mm"], 0.4)
        # B is to 2 mm of A on top, widths 0.4+0.2 -> clearance 2 - 0.3 = 1.7
        self.assertAlmostEqual(ra["clearance_min_mm"], 1.7, places=6)
        # C is on bottom : not of voisin foreign on its layer -> None
        rc = next(r for r in rep if r["net"] == "C")
        self.assertIsNone(rc["clearance_min_mm"])
        # sorted by net
        self.assertEqual([r["net"] for r in rep], ["A", "B", "C"])


class TestKicadPcbAndView(unittest.TestCase):
    def _state(self):
        from pcbc.board import footprint
        state = make_state(width_mm=50, height_mm=50)
        state.set_outline([[10, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50], [0, 10],
                           {"arc": {"to": [10, 0], "center": [0, 0], "clockwise": True}}])
        state.add_cutout([[38, 42], [46, 42], [46, 48], [38, 48]])
        state.add_npth(5, 45, diameter_mm=3.2)
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0).pad("2", net="GND", x=2, size_mm=1.0)
        state.place("R1", 10, 10, footprint=fp)
        state.place("R2", 30, 20, footprint=fp)
        state.add_plane("GND", "GND", layer="bottom")
        state.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 20], "layer": "top", "width_mm": 0.3}])
        state.route_net("GND", vias=[{"x": 12, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        return state

    def test_kicad_pcb_structure(self):
        from pcbc.board import write_kicad_pcb
        from pcbc.board.kicad_lib import parse_sexpr, _find_all, _find
        state = self._state()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "board.kicad_pcb")
            write_kicad_pcb(state, path)
            tree = parse_sexpr(open(path, encoding="utf-8").read())
        self.assertEqual(str(_find(tree, "version")[1]), "20241229")
        layers = [str(l[1]) for l in _find_all(_find(tree, "layers"), None) if False] or \
                 [str(x[1]).strip('"') for x in _find_all(_find(tree, "layers"), "") if isinstance(x, list)]
        layernames = [str(c[1]).strip('"') for c in _find(tree, "layers")[1:] if isinstance(c, list)]
        self.assertIn("F.Cu", layernames)
        self.assertIn("B.Cu", layernames)
        self.assertIn("Edge.Cuts", layernames)
        nets = _find_all(tree, "net")
        netnames = {str(n[2]).strip('"') for n in nets if len(n) > 2}
        self.assertIn("SIG", netnames)
        self.assertIn("GND", netnames)
        fps = _find_all(tree, "footprint")
        self.assertEqual(len(fps), 2)
        pads = _find_all(fps[0], "pad")
        self.assertEqual(len(pads), 2)
        self.assertIsNotNone(_find(pads[0], "net"))
        segs = _find_all(tree, "segment")
        self.assertEqual(len(segs), 1)
        self.assertIsNotNone(_find(segs[0], "width"))
        self.assertIsNotNone(_find(segs[0], "layer"))
        vias = _find_all(tree, "via")
        self.assertEqual(len(vias), 1)
        self.assertIsNotNone(_find(vias[0], "drill"))
        zones = _find_all(tree, "zone")
        self.assertEqual(len(zones), 1)
        self.assertIsNotNone(_find(zones[0], "polygon"))
        self.assertIsNotNone(_find_all(tree, "gr_line"))   # outline in rows
        self.assertIsNotNone(_find_all(tree, "gr_arc"))    # arc of outline
        self.assertIsNotNone(_find_all(tree, "gr_poly"))    # cutout
        self.assertIsNotNone(_find_all(tree, "gr_circle"))  # NPTH

    def test_gerbview_command(self):
        from pcbc.board import gerbview_command, view, write_gerber
        state = make_state(width_mm=20, height_mm=10)
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            cmd = gerbview_command(d)
            self.assertEqual(cmd[0], "gerbview")
            names = [os.path.basename(c) for c in cmd[1:]]
            self.assertEqual(names, ["F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"])
            # without gerbview installed -> None (fallback)
            import shutil
            if shutil.which("gerbview") is None:
                self.assertIsNone(view(d))
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                gerbview_command(d)


class TestPlaneStrategyMultiLayer(unittest.TestCase):
    def _state_with_rails(self, n=60):
        from pcbc.board import BoardState
        state = BoardState()
        state.set_board(n, 40, layers=2, ipc_class="2")
        state.add_plane("hand", "GND", layer="bottom")
        state.add_plane("vdd", "VDD", layer="bottom")
        state.add_plane("vdda", "VDDA", layer="bottom")
        state.data["planes"].clear()  # rails without plans initiaux
        state.data["planes"]["hand"] = {"net": "GND", "layer": "bottom", "antipads": []}
        state.data["planes"]["vdd"] = {"net": "VDD", "layer": "bottom", "antipads": []}
        state.data["planes"]["vdda"] = {"net": "VDDA", "layer": "bottom", "antipads": []}
        return state

    def test_layer_order_6l_8l(self):
        from pcbc.board.drc import layer_order
        from pcbc.board import BoardState
        s6 = BoardState(); s6.set_board(60, 40, layers=6)
        self.assertEqual(layer_order(s6), ["L1", "L2", "L3", "L4", "L5", "L6"])
        s8 = BoardState(); s8.set_board(60, 40, layers=8)
        self.assertEqual(layer_order(s8)[-1], "L8")

    def test_strategy_6l(self):
        from pcbc.board.planes import apply_plane_strategy
        from pcbc.board import run_drc
        state = self._state_with_rails()
        apply_plane_strategy(state, stackup="6L")
        for k in ("hand", "vdd", "vdda"):  # plans placeholder (rails) -> removed
            state.data["planes"].pop(k, None)
        self.assertEqual(state.data["board"]["layers"], 6)
        self.assertEqual(state.data["board"]["signal_layers"], ["L1", "L3", "L6"])
        planes = state.data["planes"]
        self.assertEqual(planes["AGND"]["layer"], "L2")
        self.assertEqual(planes["AGND2"]["layer"], "L5")
        pwr_layers = sorted(p["layer"] for p in planes.values() if p["net"] in ("VDD", "VDDA") and str(p["layer"]).startswith("L"))
        self.assertEqual(pwr_layers, ["L4", "L4"])
        self.assertFalse(any(v.rule == "plane_overlap" for v in run_drc(state)))

    def test_strategy_8l(self):
        from pcbc.board.planes import apply_plane_strategy
        from pcbc.board import run_drc
        state = self._state_with_rails()
        apply_plane_strategy(state, stackup="8L")
        for k in ("hand", "vdd", "vdda"):
            state.data["planes"].pop(k, None)
        self.assertEqual(state.data["board"]["layers"], 8)
        self.assertEqual(state.data["board"]["signal_layers"], ["L1", "L3", "L6", "L8"])
        planes = state.data["planes"]
        self.assertEqual(planes["AGND"]["layer"], "L2")
        self.assertEqual(planes["AGND2"]["layer"], "L7")
        pwr_layers = sorted(p["layer"] for p in planes.values() if p["net"] in ("VDD", "VDDA") and str(p["layer"]).startswith("L"))
        self.assertEqual(pwr_layers, ["L4", "L5"])  # VDD on L4, VDDA on L5
        self.assertFalse(any(v.rule == "plane_overlap" for v in run_drc(state)))

    def test_6l_pcb_export_inner_layers(self):
        from pcbc.board.planes import apply_plane_strategy
        from pcbc.board import write_kicad_pcb
        from pcbc.board.kicad_lib import parse_sexpr, _find, _find_all
        state = self._state_with_rails()
        apply_plane_strategy(state, stackup="6L")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "b.kicad_pcb")
            write_kicad_pcb(state, path)
            tree = parse_sexpr(open(path, encoding="utf-8").read())
        layernames = [str(c[1]).strip('"') for c in _find(tree, "layers")[1:] if isinstance(c, list)]
        for name in ("F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"):
            self.assertIn(name, layernames)


class TestTraceCurrent(unittest.TestCase):
    def test_width_for_current_amps(self):
        from pcbc.board import width_for_current_amps
        w1 = width_for_current_amps(1.0)
        w5 = width_for_current_amps(5.0)
        self.assertGreater(w5, w1)          # monotone in current
        self.assertLess(w1, width_for_current_amps(1.0, internal=True))  # interne = more large required
        self.assertLess(width_for_current_amps(1.0, delta_t_c=20), w1)  # dT more haut = more narrow required
        with self.assertRaises(ValueError):
            width_for_current_amps(0)

    def test_net_options_current_and_drc(self):
        state = make_state(width_mm=40, height_mm=20)
        state.net_options("VIN", current_a=3.0)
        self.assertEqual(state.data["rules"]["net_options"]["VIN"]["current_a"], 3.0)
        from pcbc.board import width_for_current_amps
        w_req = width_for_current_amps(3.0)
        # trace too narrow -> violation trace_ampacity
        state.route_net("VIN", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top",
                                          "width_mm": max(0.2, w_req / 2)}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "trace_ampacity" and x.net == "VIN" for x in v))
        # trace enough large -> OK
        state2 = make_state(width_mm=40, height_mm=20)
        state2.net_options("VIN", current_a=3.0)
        state2.route_net("VIN", segments=[{"from": [0, 5], "to": [10, 5], "layer": "top",
                                           "width_mm": w_req + 0.1}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule == "trace_ampacity" for x in v2))
        # undoable (2 undo : route_net then net_options)
        state2.undo()
        state2.undo()
        self.assertNotIn("VIN", state2.data["rules"]["net_options"])
        with self.assertRaises(ValueError):
            state2.net_options("X", current_a=-1)

    def test_inner_layer_needs_more_width(self):
        from pcbc.board import width_for_current_amps
        state = make_state(width_mm=40, height_mm=20)
        state.data["board"]["layers"] = 4
        state.net_options("PWR", current_a=2.0)
        w_ext = width_for_current_amps(2.0, internal=False)
        w_int = width_for_current_amps(2.0, internal=True)
        state.route_net("PWR", segments=[{"from": [0, 5], "to": [10, 5], "layer": "L2",
                                          "width_mm": w_ext + 0.05}])  # OK in externe, KO in interne
        v = run_drc(state)
        self.assertTrue(any(x.rule == "trace_ampacity" for x in v))
        self.assertGreater(w_int, w_ext)


class TestVoltageIsolation(unittest.TestCase):
    def test_clearance_for_voltage(self):
        from pcbc.board import clearance_for_voltage
        self.assertAlmostEqual(clearance_for_voltage(0), 0.13, places=6)
        self.assertGreater(clearance_for_voltage(230), clearance_for_voltage(12))
        self.assertGreater(clearance_for_voltage(500), clearance_for_voltage(100))
        # altitude : less of pression -> more of isolation required
        self.assertGreater(clearance_for_voltage(230, pressure_hpa=700),
                           clearance_for_voltage(230, pressure_hpa=1013.25))
        with self.assertRaises(ValueError):
            clearance_for_voltage(100, pressure_hpa=0)

    def test_voltage_clearance_drc(self):
        # 230 V vs 5 V close -> violation voltage_clearance ; loin -> OK
        state = make_state(width_mm=60, height_mm=20)
        state.net_options("HV", voltage_v=230.0)
        state.net_options("LV", voltage_v=5.0)
        req = __import__("pcbc.board", fromlist=["clearance_for_voltage"]).clearance_for_voltage(225.0)
        state.route_net("HV", segments=[{"from": [0, 5], "to": [20, 5], "layer": "top", "width_mm": 0.3}])
        state.route_net("LV", segments=[{"from": [0, 5 + req - 0.1], "to": [20, 5 + req - 0.1], "layer": "top", "width_mm": 0.3}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "voltage_clearance" and {x.net} for x in v))
        state2 = make_state(width_mm=60, height_mm=40)
        state2.net_options("HV", voltage_v=230.0)
        state2.net_options("LV", voltage_v=5.0)
        state2.route_net("HV", segments=[{"from": [0, 5], "to": [20, 5], "layer": "top", "width_mm": 0.3}])
        state2.route_net("LV", segments=[{"from": [0, 30], "to": [20, 30], "layer": "top", "width_mm": 0.3}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule == "voltage_clearance" for x in v2))

    def test_ambient_pressure_option_worsens_isolation(self):
        from pcbc.board import clearance_for_voltage
        state = make_state(width_mm=60, height_mm=20, ambient_pressure_hpa=600) if False else make_state(width_mm=60, height_mm=20)
        state.data["board"]["ambient_pressure_hpa"] = 600.0  # altitude ~4000 m
        state.net_options("HV", voltage_v=230.0)
        state.net_options("LV", voltage_v=5.0)
        req = clearance_for_voltage(225.0, pressure_hpa=600.0)
        self.assertGreater(req, clearance_for_voltage(225.0, pressure_hpa=1013.25))
        gap = req - 0.05
        state.route_net("HV", segments=[{"from": [0, 5], "to": [20, 5], "layer": "top", "width_mm": 0.3}])
        state.route_net("LV", segments=[{"from": [0, 5 + gap], "to": [20, 5 + gap], "layer": "top", "width_mm": 0.3}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "voltage_clearance" for x in v))


class TestIPCStandards(unittest.TestCase):
    def test_ipc9592_hv_and_creepage(self):
        from pcbc.board import clearance_for_voltage, creepage_for_voltage
        # >500 V : 2.5 mm/kV at the level of of the mer
        self.assertAlmostEqual(clearance_for_voltage(1000.0), 2.5, places=6)
        # altitude : exposant 1.0 (stiffness of the air) -> x2 to ~500 hPa
        self.assertAlmostEqual(clearance_for_voltage(1000.0, pressure_hpa=506.6), 5.0, places=2)
        # creepage >= clearance, facteur Degree of pollution
        self.assertGreater(creepage_for_voltage(230, pollution_degree=3),
                           creepage_for_voltage(230, pollution_degree=1))
        self.assertGreaterEqual(creepage_for_voltage(230, 2), clearance_for_voltage(230))

    def test_ipc6012_annular_ring_and_aspect_ratio(self):
        # via pad 0.6 / drill 0.5 -> AR 0.05 < 0.10 (class 2) -> violation
        state = make_state(width_mm=40, height_mm=20)
        state.route_net("N", vias=[{"x": 10, "y": 10, "drill_mm": 0.5, "pad_mm": 0.6}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "annular_ring" for x in v))
        # via ok : pad 0.8 drill 0.3 -> AR 0.25 ; ratio 1.6/0.3 = 5.3 < 8 -> OK
        state2 = make_state(width_mm=40, height_mm=20)
        state2.route_net("N", vias=[{"x": 10, "y": 10, "drill_mm": 0.3, "pad_mm": 0.8}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule in ("annular_ring", "aspect_ratio") for x in v2))
        # aspect ratio : drill 0.15 -> 1.6/0.15 = 10.7 > 8 -> violation
        state3 = make_state(width_mm=40, height_mm=20)
        state3.route_net("N", vias=[{"x": 10, "y": 10, "drill_mm": 0.15, "pad_mm": 0.5}])
        v3 = run_drc(state3)
        self.assertTrue(any(x.rule == "aspect_ratio" for x in v3))

    def test_ipc7351_land_patterns(self):
        from pcbc.board import land_pattern, land_pattern_2pin
        fp = land_pattern("0603", nets=["A", "B"])
        d = fp.to_dict()
        self.assertEqual(len(d["pads"]), 2)
        self.assertAlmostEqual(d["pads"][0]["x"], -0.45, places=6)
        self.assertAlmostEqual(d["pads"][0]["w_mm"], 0.8 + 0.35 + 0.15, places=6)  # body/2 + toe + heel
        self.assertEqual({p["net"] for p in d["pads"]}, {"A", "B"})
        soic = land_pattern("SOIC-8")
        self.assertEqual(len(soic.to_dict()["pads"]), 8)
        qfn = land_pattern("QFN-16_3x3")
        self.assertEqual(len(qfn.to_dict()["pads"]), 17)  # 16 + thermal pad
        with self.assertRaises(ValueError):
            land_pattern("TQFP-999")
        # generic 2 pins
        fp2 = land_pattern_2pin(1.6, 0.8, 0.9)
        self.assertEqual(len(fp2.to_dict()["pads"]), 2)

    def test_land_pattern_in_gerber(self):
        from pcbc.board import land_pattern, write_gerber
        state = make_state(width_mm=30, height_mm=20)
        state.place("R1", 15, 10, footprint=land_pattern("0603", nets=["A", "B"]))
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            top = open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8").read()
        self.assertEqual(top.count("D03*"), 2)


class TestIPCIsolationFull(unittest.TestCase):
    def test_internal_clearance_no_pressure_derating(self):
        from pcbc.board import clearance_for_voltage
        # interne : ~2x more faible that externe
        self.assertLess(clearance_for_voltage(230, internal=True),
                        clearance_for_voltage(230, internal=False))
        # interne : NOT of downgrade in altitude (substrat, not of the air)
        self.assertAlmostEqual(clearance_for_voltage(230, pressure_hpa=500, internal=True),
                               clearance_for_voltage(230, pressure_hpa=1013.25, internal=True))
        # externe : downgraded in altitude
        self.assertGreater(clearance_for_voltage(230, pressure_hpa=500, internal=False),
                           clearance_for_voltage(230, pressure_hpa=1013.25, internal=False))

    def test_voltage_clearance_internal_layer(self):
        from pcbc.board import clearance_for_voltage
        state = make_state(width_mm=60, height_mm=30)
        state.data["board"]["layers"] = 4
        state.net_options("HV", voltage_v=230.0)
        state.net_options("LV", voltage_v=5.0)
        req_int = clearance_for_voltage(225.0, internal=True)
        # on L2 (interne) : espacement = req_int - 0.05 -> violation
        state.route_net("HV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L2", "width_mm": 0.3}])
        state.route_net("LV", segments=[{"from": [0, 10 + req_int - 0.05], "to": [20, 10 + req_int - 0.05], "layer": "L2", "width_mm": 0.3}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "voltage_clearance" for x in v))
        # enough spread -> OK
        state2 = make_state(width_mm=60, height_mm=40)
        state2.data["board"]["layers"] = 4
        state2.net_options("HV", voltage_v=230.0)
        state2.net_options("LV", voltage_v=5.0)
        state2.route_net("HV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L2", "width_mm": 0.3}])
        state2.route_net("LV", segments=[{"from": [0, 30], "to": [20, 30], "layer": "L2", "width_mm": 0.3}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule == "voltage_clearance" for x in v2))

    def test_dielectric_withstand_between_layers(self):
        # stackup h=0.1 mm ; 3000 V between layers different -> h_req = 3/10 = 0.3 mm -> violation
        state = make_state(width_mm=60, height_mm=30)
        state.data["board"]["layers"] = 4
        state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 0.1, "t_mm": 0.035}
        state.net_options("HV", voltage_v=3000.0)
        state.net_options("LV", voltage_v=0.0)
        state.route_net("HV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L1", "width_mm": 0.3}])
        state.route_net("LV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L2", "width_mm": 0.3}])
        v = run_drc(state)
        self.assertTrue(any(x.rule == "dielectric_withstand" for x in v), [str(x) for x in v])
        # prepreg suffisant -> OK
        state2 = make_state(width_mm=60, height_mm=30)
        state2.data["board"]["layers"] = 4
        state2.data["board"]["stackup"] = {"er": 4.5, "h_mm": 0.5, "t_mm": 0.035}
        state2.net_options("HV", voltage_v=3000.0)
        state2.net_options("LV", voltage_v=0.0)
        state2.route_net("HV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L1", "width_mm": 0.3}])
        state2.route_net("LV", segments=[{"from": [0, 10], "to": [20, 10], "layer": "L2", "width_mm": 0.3}])
        v2 = run_drc(state2)
        self.assertFalse(any(x.rule == "dielectric_withstand" for x in v2))

    def test_ipc_compliance_report(self):
        from pcbc.board import ipc_compliance_report
        state = make_state(width_mm=40, height_mm=20)
        rep = ipc_compliance_report(state)
        self.assertTrue(rep["compliant"])
        self.assertIn("voltage_clearance", rep["rules_checked"])
        state.net_options("HV", voltage_v=230.0)
        state.net_options("LV", voltage_v=5.0)
        state.route_net("HV", segments=[{"from": [0, 5], "to": [20, 5], "layer": "top", "width_mm": 0.3}])
        state.route_net("LV", segments=[{"from": [0, 5.2], "to": [20, 5.2], "layer": "top", "width_mm": 0.3}])
        rep2 = ipc_compliance_report(state)
        self.assertFalse(rep2["compliant"])
        self.assertIn("voltage_clearance", rep2["violations_by_rule"])
        self.assertGreater(rep2["n_errors"], 0)


class TestFabPackage(unittest.TestCase):
    def _state(self):
        from pcbc.board import footprint
        state = make_state(width_mm=40, height_mm=20)
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                             .pad("2", net="GND", x=2, size_mm=1.6, drill_mm=1.0)
        state.place("R1", 10, 10, footprint=fp)
        state.route_net("SIG", segments=[{"from": [8, 10], "to": [20, 10], "layer": "top", "width_mm": 0.3}],
                        vias=[{"x": 20, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        return state

    def test_fab_package_files(self):
        from pcbc.board import fab_package
        state = self._state()
        with tempfile.TemporaryDirectory() as d:
            files = fab_package(state, d)
            names = {os.path.basename(f) for f in files}
            for n in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl",
                      "F.Paste.gbr", "B.Paste.gbr", "F.Mask.gbr", "B.Mask.gbr",
                      "F.SilkS.gbr", "B.SilkS.gbr", "pnp.csv", "board.xml",
                      "board.kicad_pcb", "board.step", "drawing.svg", "README.txt"):
                self.assertIn(n, names)
            paste = open(os.path.join(d, "F.Paste.gbr"), encoding="utf-8").read()
            self.assertEqual(paste.count("D03*"), 1)   # seul the pad SMD (not the THT)
            mask = open(os.path.join(d, "F.Mask.gbr"), encoding="utf-8").read()
            self.assertEqual(mask.count("D03*"), 3)   # 2 pads R1 + 1 via
            silk = open(os.path.join(d, "F.SilkS.gbr"), encoding="utf-8").read()
            self.assertIn("D01*", silk)
            pnp = open(os.path.join(d, "pnp.csv"), encoding="utf-8").read()
            self.assertIn("R1;", pnp)
            self.assertIn("top", pnp)

    def test_fab_package_step_and_drawing(self):
        from pcbc.board import fab_package
        state = self._state()
        with tempfile.TemporaryDirectory() as d:
            fab_package(state, d)
            step = open(os.path.join(d, "board.step"), encoding="utf-8").read()
            self.assertIn("ISO-10303-21;", step)
            self.assertIn("FILE_SCHEMA(('AUTOMOTIVE_DESIGN", step)
            self.assertIn("MANIFOLD_SOLID_BREP('board'", step)      # solide carte
            self.assertIn("MANIFOLD_SOLID_BREP('R1'", step)          # boîtier composant
            self.assertIn("STYLED_ITEM", step)                       # couleurs façon KiCad
            self.assertIn("COLOUR_RGB('board_green'", step)
            self.assertIn("COLOUR_RGB('copper'", step)               # pistes en cuivre
            self.assertIn("MANIFOLD_SOLID_BREP('mask_top'", step)     # vernis
            self.assertIn("MANIFOLD_SOLID_BREP('trace_SIG'", step)   # piste top
            self.assertIn("MANIFOLD_SOLID_BREP('via_SIG'", step)      # via cuivre
            # carte + 2 masques + 1 piste + 1 via + R1
            self.assertEqual(step.count("CLOSED_SHELL"), 6)
            drawing = open(os.path.join(d, "drawing.svg"), encoding="utf-8").read()
            self.assertIn("<svg", drawing)
            self.assertIn("X = 40.00 mm", drawing)                    # cote X
            self.assertIn("Y = 20.00 mm", drawing)                    # cote Y
            self.assertIn("R1", drawing)

    def test_step_export_holes(self):
        from pcbc.board import write_step
        state = self._state()  # R1 a un pad THT drill 1.0 + 1 via drill 0.3
        state.add_npth(30, 15, shape={"type": "circle", "diameter_mm": 3.2})
        with tempfile.TemporaryDirectory() as d:
            p = write_step(state, os.path.join(d, "board.step"))
            step = open(p, encoding="utf-8").read()
            self.assertIn("MANIFOLD_SOLID_BREP('board'", step)
            # 3 trous traversants -> 3 jeux de parois (FACE_BOUND) dans le solide carte
            self.assertGreaterEqual(step.count("FACE_BOUND"), 3)

    def test_drawing_svg_dimensions(self):
        from pcbc.board import render_drawing_svg
        state = self._state()
        svg = render_drawing_svg(state, None)
        self.assertIn("X = 40.00 mm", svg)
        self.assertIn("Y = 20.00 mm", svg)

    def test_pnp_csv(self):
        from pcbc.board import write_pnp_csv
        state = self._state()
        content = write_pnp_csv(state, None)
        self.assertIn("Ref;Value;Footprint;X_mm;Y_mm;Rot;Side", content)
        self.assertIn("R1;", content)

    def test_step_sans_vernis(self):
        from pcbc.board import write_step
        state = self._state()
        with tempfile.TemporaryDirectory() as d:
            with_mask = open(write_step(state, os.path.join(d, "a.step")), encoding="utf-8").read()
            without = open(write_step(state, os.path.join(d, "b.step"), solder_mask=False),
                           encoding="utf-8").read()
            bare = open(write_step(state, os.path.join(d, "c.step"), traces=False, solder_mask=False),
                        encoding="utf-8").read()
        self.assertIn("mask_top", with_mask)
        self.assertNotIn("mask_top", without)          # sans vernis : cuivre apparent
        self.assertIn("trace_SIG", without)
        self.assertNotIn("trace_", bare)                # sans pistes
        self.assertLess(bare.count("MANIFOLD_SOLID_BREP"), without.count("MANIFOLD_SOLID_BREP"))


class TestMountingHole(unittest.TestCase):
    def _project(self):
        from pcbc import new_schematic
        from pcbc.components import MountingHole, Resistor
        from pcbc.board.project import BoardProject
        sch = new_schematic("mh")
        h1 = MountingHole(diameter_mm=3.2)                  # métallisé -> composant BOM
        h2 = MountingHole(diameter_mm=4.0, plated=False)   # NPTH -> placement seul
        r1 = Resistor(value="10k")
        p = BoardProject(sch, width_mm=40, height_mm=30)
        p.place(h1, 5, 5)
        p.place(h2, 35, 25)
        p.place(r1, 20, 15)
        return sch, p

    def test_plated_in_bom_npth_not(self):
        sch, _p = self._project()
        boms = {(g["class"], tuple(g["designators"])) for g in sch.bom()}
        self.assertIn(("MountingHole", ("H1",)), boms)   # métallisé : dans la BOM
        self.assertNotIn(("MountingHole", ("H2",)), boms)  # NPTH : hors BOM

    def test_drill_plated_vs_npth(self):
        _sch, p = self._project()
        with tempfile.TemporaryDirectory() as d:
            p.fab(d)
            drl = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            plated_part, npth_part = drl.split(";TYPE=NON_PLATED")
            self.assertIn("C3.200", plated_part)   # H1 métallisé -> PLATED
            self.assertIn("C4.000", npth_part)      # H2 non métallisé -> NON_PLATED
            step = open(os.path.join(d, "board.step"), encoding="utf-8").read()
            self.assertIn("MANIFOLD_SOLID_BREP('H1'", step)
            self.assertIn("MANIFOLD_SOLID_BREP('H2'", step)
            pnp = open(os.path.join(d, "pnp.csv"), encoding="utf-8").read()
            self.assertIn("H1;", pnp)              # les deux au placement
            self.assertIn("H2;", pnp)


class TestFabContentExhaustive(unittest.TestCase):
    """Contenu effectif of chaque fichier of the package fab, élément par élément :
    pistes (toutes couches), pads, vias, trous PTH/NPTH, cutout, plan, masque,
    pâte, sérigraphie, drill, STEP, IPC-2581, kicad_pcb, pnp, dessin coté."""

    def _state(self):
        from pcbc.board import footprint
        state = make_state(width_mm=60, height_mm=40, layers=4,
                           mask_swell_mm=0.1, paste_shrink_pct=10.0)
        fp_smd = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0, mask_opening_mm=1.5) \
                                .pad("2", net="GND", x=2, size_mm=1.0)
        fp_tht = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.2, drill_mm=0.8) \
                                .pad("2", net="GND", x=2, size_mm=1.6, drill_mm=1.0)
        state.place("R1", 10, 10, footprint=fp_smd)          # SMD, top
        state.place("J1", 30, 10, footprint=fp_tht)          # THT, top
        state.route_net("SIG", width_mm=0.3, segments=[
            {"from": [8, 10], "to": [20, 10], "layer": "L1", "width_mm": 0.3},
            {"from": [20, 10], "to": [28, 10], "layer": "L2", "width_mm": 0.25},
            {"from": [28, 10], "to": [32, 10], "layer": "L4", "width_mm": 0.4},
        ], vias=[{"x": 20, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6},
                 {"x": 28, "y": 10, "drill_mm": 0.4, "pad_mm": 0.8}])
        state.route_net("GND", segments=[
            {"from": [5, 20], "to": [40, 20], "layer": "L3", "width_mm": 0.5}])
        state.add_plane("PGND", "GND", layer="L2")
        state.add_npth(50, 30, diameter_mm=3.2)
        state.add_npth_slot(50, 10, width_mm=2.0, length_mm=8.0, angle=90)
        state.add_cutout([[40, 25], [50, 25], [50, 35], [40, 35]])
        state.add_silk_text("DEMO", 5, 35, size=2.0)
        state.add_mask_opening(45, 5, 50, 9)
        state.add_mask_keepout(0, 0, 5, 5)
        state.add_paste_keepout(0, 30, 5, 40)
        return state

    def _fab(self, state):
        from pcbc.board import fab_package
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        fab_package(state, d)
        return {n: open(os.path.join(d, n), encoding="utf-8").read()
                for n in os.listdir(d)}, d

    def test_gerber_copper_layers(self):
        f, _d = self._fab(self._state())
        # --- F.Cu = L1 : pads R1/J1 + piste L1 + vias ---
        top = f["F.Cu.gbr"]
        self.assertIn("%TF.FileFunction,Copper,L1,Top*%", top)
        self.assertIn("C,1.000000", top)                    # pads R1 (size 1.0)
        self.assertIn("C,1.200000", top)                    # pad THT J1.1 (1.2)
        self.assertIn("C,1.600000", top)                    # pad THT J1.2 (1.6)
        self.assertIn("X8000000Y10000000D03*", top)        # flash pad R1.1
        self.assertIn("X12000000Y10000000D03*", top)       # flash pad R1.2
        self.assertIn("X28000000Y10000000D03*", top)       # flash pad J1.1
        self.assertIn("X32000000Y10000000D03*", top)       # flash pad J1.2
        self.assertIn("C,0.300000", top)                    # aperture piste 0.3
        self.assertIn("X8000000Y10000000D02*X20000000Y10000000D01*", top)   # piste L1
        self.assertIn("X20000000Y10000000D03*", top)       # flash via 0.6
        self.assertIn("X28000000Y10000000D03*", top)       # flash via 0.8
        self.assertNotIn("X40000000Y20000000D01*", top)    # piste L3 pas sur F.Cu
        # --- In1.Cu = L2 : piste L2 + vias + plan PGND ---
        in1 = f["In1.Cu.gbr"]
        self.assertIn("%TF.FileFunction,Copper,L2,Inner*%", in1)
        self.assertIn("X20000000Y10000000D02*X28000000Y10000000D01*", in1)   # piste L2 0.25
        self.assertIn("C,0.250000", in1)
        self.assertIn("G36*", in1)                          # région plan GND
        self.assertIn("G37*", in1)
        self.assertIn("X20000000Y10000000D03*", in1)       # via flashée aussi en interne
        # --- In2.Cu = L3 : piste GND ---
        in2 = f["In2.Cu.gbr"]
        self.assertIn("%TF.FileFunction,Copper,L3,Inner*%", in2)
        self.assertIn("X5000000Y20000000D02*X40000000Y20000000D01*", in2)
        self.assertIn("C,0.500000", in2)
        # --- B.Cu = L4 : piste L4 + pads THT + vias ---
        bot = f["B.Cu.gbr"]
        self.assertIn("%TF.FileFunction,Copper,L4,Bot*%", bot)
        self.assertIn("X28000000Y10000000D02*X32000000Y10000000D01*", bot)
        self.assertIn("C,0.400000", bot)
        self.assertIn("X28000000Y10000000D03*", bot)       # pad J1.2 aussi en bottom (THT)
        self.assertNotIn("In0.Cu.gbr", f)                   # pas de In0
        self.assertNotIn("In3.Cu.gbr", f)                   # L4 -> B.Cu, pas In3

    def test_gerber_edge_drill(self):
        f, _d = self._fab(self._state())
        edge = f["Edge.Cuts.gbr"]
        self.assertIn("%TF.FileFunction,Profile,NP*%", edge)
        self.assertIn("X0Y0D02*", edge)                     # coin outline 60x40
        self.assertIn("X60000000Y40000000", edge)
        self.assertIn("X40000000Y25000000", edge)          # cutout
        self.assertIn("X50000000Y30000000D03*", edge)       # flash NPTH rond
        self.assertIn("C,3.200000", edge)
        self.assertIn("G36*", edge)                          # région slot NPTH
        drl = f["drill.drl"]
        self.assertIn("M48", drl)
        self.assertIn("METRIC,TZ", drl)
        self.assertIn(";TYPE=PLATED", drl)
        self.assertIn("T01C0.300", drl)                     # via 0.3
        self.assertIn("T02C0.400", drl)                     # via 0.4
        self.assertIn("T03C0.800", drl)                     # pad THT J1.1
        self.assertIn("T04C1.000", drl)                     # pad THT J1.2
        self.assertIn("X20.0000Y10.0000", drl)
        self.assertIn("X28.0000Y10.0000", drl)               # pad J1.1 (x=30-2)
        self.assertIn("X32.0000Y10.0000", drl)               # pad J1.2 (x=30+2)
        self.assertIn(";TYPE=NON_PLATED", drl)
        self.assertIn("C3.200", drl)                        # NPTH rond
        self.assertIn("C2.000", drl)                        # slot
        self.assertIn("G85", drl)                           # slot en G85
        self.assertIn("M30", drl)

    def test_gerber_mask_paste_silk(self):
        f, _d = self._fab(self._state())
        mask = f["F.Mask.gbr"]
        self.assertIn("%TF.FileFunction,SolderMask,Top*%", mask)
        self.assertIn("C,1.500000", mask)                   # pad R1.1 mask_opening_mm explicite
        self.assertIn("C,1.200000", mask)                   # pad R1.2 : 1.0 + 2*0.1
        self.assertIn("C,1.400000", mask)                   # pad J1.1 : 1.2 + 2*0.1
        self.assertIn("C,1.800000", mask)                   # pad J1.2 : 1.6 + 2*0.1
        self.assertIn("C,0.800000", mask)                   # via : 0.6 + 2*0.1
        self.assertIn("C,1.000000", mask)                   # via : 0.8 + 2*0.1
        self.assertIn("G36*", mask)                         # zone mask_opening forcée
        self.assertIn("%LPC*%", mask)                       # zone mask_keep_out (clear)
        bmask = f["B.Mask.gbr"]
        self.assertIn("%TF.FileFunction,SolderMask,Bot*%", bmask)
        self.assertIn("C,0.800000", bmask)                   # vias ouvertes des 2 côtés
        paste = f["F.Paste.gbr"]
        self.assertIn("%TF.FileFunction,Paste,Top*%", paste)
        self.assertIn("C,0.900000", paste)                  # pad SMD 1.0 - 10% shrink
        self.assertIn("X8000000Y10000000D03*", paste)
        self.assertNotIn("X28000000Y10000000D03*", paste)  # pads THT J1 PAS en pâte
        self.assertNotIn("X32000000Y10000000D03*", paste)
        self.assertIn("%LPC*%", paste)                      # paste_keep_out
        bpaste = f["B.Paste.gbr"]
        self.assertNotIn("D03*", bpaste)                     # aucun pad SMD bottom
        silk = f["F.SilkS.gbr"]
        self.assertIn("%TF.FileFunction,Legend,Top*%", silk)
        self.assertIn("G04 DEMO*", silk)                    # texte sérigraphié
        self.assertIn("X8000000Y9000000", silk)              # courtyard R1 (4x2 en 10,10)
        self.assertIn("X28000000Y9000000", silk)             # courtyard J1

    def test_pnp_drawing_step(self):
        f, _d = self._fab(self._state())
        pnp = f["pnp.csv"]
        self.assertTrue(pnp.startswith("Ref;Value;Footprint;X_mm;Y_mm;Rot;Side;MPNs"))
        self.assertIn("R1;", pnp)
        self.assertIn("J1;", pnp)
        self.assertIn("10.000", pnp)                        # X R1
        self.assertIn(";top;", pnp)                        # side
        drawing = f["drawing.svg"]
        self.assertIn("X = 60.00 mm", drawing)
        self.assertIn("Y = 40.00 mm", drawing)
        self.assertIn("R1", drawing)
        self.assertIn("J1", drawing)
        step = f["board.step"]
        self.assertIn("MANIFOLD_SOLID_BREP('board'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('mask_top'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('mask_bottom'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('trace_SIG'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('via_SIG'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('R1'", step)
        self.assertIn("MANIFOLD_SOLID_BREP('J1'", step)
        self.assertIn("COLOUR_RGB('copper'", step)
        # cavités : 2 vias + 1 pad THT + NPTH rond + slot + cutout = 5 trous
        self.assertGreaterEqual(step.count("FACE_BOUND"), 5)

    def test_ipc2581_kicad_gerber_files_order(self):
        import xml.etree.ElementTree as ET
        from pcbc.board import gerber_files
        f, d = self._fab(self._state())
        xml = f["board.xml"]
        root = ET.fromstring(xml)                           # XML valide
        for cu in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):      # toutes les couches cuivre
            self.assertIn(f'<Layer name="{cu}"', xml)
        self.assertIn('<Trace net="SIG" x1="20.0000" y1="10.0000" x2="28.0000" y2="10.0000" width="0.2500"/>', xml)  # piste L2
        self.assertIn('diameter_mm="1.0000" plated="Yes"', xml)   # pad THT J1.2 en PLATED
        self.assertIn('<Hole tool="T04" x="32.0000" y="10.0000" plated="Yes"/>', xml)
        self.assertIn("<Drill>", xml)
        self.assertIn("<Tools>", xml)
        kpcb = f["board.kicad_pcb"]
        for name in ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu"):
            self.assertIn(f'"{name}"', kpcb)                # stackup complet
        self.assertIn('(segment (start 8.000000 10.000000) (end 20.000000 10.000000) (width 0.300000) (layer "F.Cu")', kpcb)  # piste L1
        self.assertIn('(segment (start 20.000000 10.000000) (end 28.000000 10.000000) (width 0.250000) (layer "In1.Cu")', kpcb)  # piste L2
        self.assertIn("(via (at 20.000000 10.000000)", kpcb)     # via
        self.assertIn('(pad "2" thru_hole circle (at 2.000000 0.000000) (size 1.600000 1.600000) (drill 1.000000)', kpcb)  # pad THT
        names = [os.path.basename(p) for p in gerber_files(d)]
        self.assertEqual(names, ["F.Cu.gbr", "In1.Cu.gbr", "In2.Cu.gbr", "B.Cu.gbr",
                                 "Edge.Cuts.gbr", "drill.drl"])


class TestFabContentExhaustive2(unittest.TestCase):
    """Compléments de couverture : carte 2L, composant bottom, pad rect,
    pad exposé (mask=False), composant tourné, contour polygonal custom,
    6L, NPTH de pad dans IPC-2581, déterminisme du package."""

    def _fab(self, state):
        from pcbc.board import fab_package
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        fab_package(state, d)
        return {n: open(os.path.join(d, n), encoding="utf-8").read()
                for n in os.listdir(d)}, d

    def test_2l_full_content(self):
        from pcbc.board import footprint
        state = make_state(width_mm=30, height_mm=20, layers=2, mask_swell_mm=0.1)
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                             .pad("2", net="GND", x=2, size_mm=1.0)
        state.place("R1", 10, 10, footprint=fp)
        state.route_net("SIG", segments=[{"from": [8, 10], "to": [15, 10], "layer": "top", "width_mm": 0.3}],
                        vias=[{"x": 15, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        f, d = self._fab(state)
        self.assertEqual(sorted(f), sorted([
            "F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl",
            "F.Paste.gbr", "B.Paste.gbr", "F.Mask.gbr", "B.Mask.gbr",
            "F.SilkS.gbr", "B.SilkS.gbr", "pnp.csv", "board.xml",
            "board.kicad_pcb", "board.step", "drawing.svg", "README.txt"]))
        self.assertNotIn("In1.Cu.gbr", f)                       # pas de couche interne en 2L
        self.assertIn("%TF.FileFunction,Copper,L1,Top*%", f["F.Cu.gbr"])
        self.assertIn("%TF.FileFunction,Copper,L2,Bot*%", f["B.Cu.gbr"])
        self.assertIn("X = 30.00 mm", f["drawing.svg"])
        self.assertIn("Y = 20.00 mm", f["drawing.svg"])
        self.assertIn('<Layer name="F.Cu"', f["board.xml"])
        self.assertNotIn("In1.Cu", f["board.xml"])

    def test_bottom_component(self):
        from pcbc.board import footprint
        state = make_state(width_mm=30, height_mm=20)
        fp = footprint(3, 2).pad("1", net="SIG", x=-1, size_mm=0.8) \
                             .pad("2", net="GND", x=1, size_mm=0.8)
        state.place("U1", 15, 10, footprint=fp, layer="bottom")
        f, _d = self._fab(state)
        # pads du composant bottom : en B.Cu, PAS en F.Cu
        self.assertIn("X14000000Y10000000D03*", f["B.Cu.gbr"])
        self.assertNotIn("X14000000Y10000000D03*", f["F.Cu.gbr"])
        # pâte et masque du côté bottom
        self.assertIn("X14000000Y10000000D03*", f["B.Paste.gbr"])
        self.assertNotIn("D03*", f["F.Paste.gbr"])
        self.assertIn("C,1.000000", f["B.Mask.gbr"])            # 0.8 + 2*0.1
        self.assertNotIn("D03*", f["F.Mask.gbr"])
        # sérigraphie bottom (courtyard)
        self.assertIn("X13500000Y9000000", f["B.SilkS.gbr"])
        self.assertNotIn("X13500000Y9000000", f["F.SilkS.gbr"])
        # pnp : side bottom
        self.assertIn("U1;", f["pnp.csv"])
        self.assertIn(";bottom;", f["pnp.csv"])
        # STEP : boîtier sous la carte (z négatif présent)
        step = f["board.step"]
        self.assertIn("MANIFOLD_SOLID_BREP('U1'", step)
        self.assertRegex(step, r"CARTESIAN_POINT\('',\([^)]*,-\d")

    def test_rect_pad_and_mask_exposed(self):
        from pcbc.board import footprint
        state = make_state(width_mm=30, height_mm=20, mask_swell_mm=0.1, paste_shrink_pct=10.0)
        fp = footprint(6, 3).pad("1", net="SIG", x=-2, shape="rect", w_mm=2.0, h_mm=1.0) \
                             .pad("2", net="GND", x=2, size_mm=1.0, mask=False)
        state.place("U1", 15, 10, footprint=fp)
        f, _d = self._fab(state)
        top = f["F.Cu.gbr"]
        self.assertIn("R,2.000000X1.000000", top)               # aperture rect
        self.assertIn("X13000000Y10000000D03*", top)
        paste = f["F.Paste.gbr"]
        self.assertIn("R,1.800000X0.900000", paste)             # rect 2.0x1.0 - 10%
        mask = f["F.Mask.gbr"]
        self.assertIn("C,2.200000", mask)                       # pad rect : w 2.0 + 2*0.1
        self.assertIn("C,1.400000", mask)                       # pad exposé : 1.0 + 2*0.1 + 0.2
        xml = f["board.xml"]
        self.assertIn('<Rect width="2.0000" height="1.0000"/>', xml)

    def test_rotated_component(self):
        from pcbc.board import footprint
        state = make_state(width_mm=30, height_mm=20)
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                             .pad("2", net="GND", x=2, size_mm=1.0)
        state.place("R1", 10, 10, rot=90, footprint=fp)
        f, _d = self._fab(state)
        # pad 1 (-2,0) tourné de 90° -> (10, 8) ; pad 2 -> (10, 12)
        self.assertIn("X10000000Y8000000D03*", f["F.Cu.gbr"])
        self.assertIn("X10000000Y12000000D03*", f["F.Cu.gbr"])
        self.assertIn("10.000", f["pnp.csv"])
        self.assertIn(";90;", f["pnp.csv"])

    def test_custom_outline_6l_and_npth_pad_ipc(self):
        from pcbc.board import footprint
        state = make_state(width_mm=50, height_mm=50, layers=6)
        state.set_outline([[0, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50]])
        fp = footprint(5, 5).pad("1", x=0, y=0, size_mm=4.2, drill_mm=4.0, plated=False)
        state.place("H1", 10, 40, footprint=fp)               # trou de fixation NPTH
        state.route_net("SIG", segments=[
            {"from": [5, 5], "to": [20, 5], "layer": "L1", "width_mm": 0.3},
            {"from": [20, 5], "to": [25, 5], "layer": "L3", "width_mm": 0.25},
        ], vias=[{"x": 20, "y": 5, "drill_mm": 0.3, "pad_mm": 0.6}])
        f, d = self._fab(state)
        from pcbc.board import gerber_files
        names = [os.path.basename(p) for p in gerber_files(d)]
        self.assertEqual(names, ["F.Cu.gbr", "In1.Cu.gbr", "In2.Cu.gbr", "In3.Cu.gbr",
                                 "In4.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"])
        self.assertIn("%TF.FileFunction,Copper,L3,Inner*%", f["In2.Cu.gbr"])  # L3 -> In2
        self.assertIn("X20000000Y5000000D02*X25000000Y5000000D01*", f["In2.Cu.gbr"])
        edge = f["Edge.Cuts.gbr"]
        self.assertIn("X30000000Y30000000", edge)               # contour en L
        drawing = f["drawing.svg"]
        self.assertIn("X = 50.00 mm", drawing)                   # cotes = bbox du contour
        self.assertIn("Y = 50.00 mm", drawing)
        drl = f["drill.drl"]
        plated_part, npth_part = drl.split(";TYPE=NON_PLATED")
        self.assertIn("C0.300", plated_part)                    # via
        self.assertIn("C4.000", npth_part)                      # pad plated=False -> NPTH
        self.assertIn("X10.0000Y40.0000", npth_part)
        xml = f["board.xml"]
        self.assertIn('diameter_mm="4.0000" plated="No"', xml)  # NPTH de pad en IPC
        self.assertIn('<Hole tool=', xml)
        step = f["board.step"]
        self.assertIn("MANIFOLD_SOLID_BREP('H1'", step)

    def test_fab_package_deterministic(self):
        from pcbc.board import fab_package
        state = make_state(width_mm=30, height_mm=20)
        state.route_net("SIG", segments=[{"from": [5, 5], "to": [20, 5], "layer": "top"}])
        d1 = tempfile.mkdtemp()
        d2 = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d1, ignore_errors=True))
        self.addCleanup(lambda: __import__("shutil").rmtree(d2, ignore_errors=True))
        fab_package(state, d1)
        fab_package(state, d2)
        self.assertEqual(sorted(os.listdir(d1)), sorted(os.listdir(d2)))
        for n in os.listdir(d1):
            self.assertEqual(open(os.path.join(d1, n), "rb").read(),
                             open(os.path.join(d2, n), "rb").read(), n)


class TestFabContentExhaustive3(unittest.TestCase):
    """Dernier complément : vias borgnes, plans + antipads en Gerber, 8L,
    primitives sérigraphie, pnp MPN + datasheet BOM, package vide,
    STEP sans composants, PNG valide, gerbview sur dossier vide."""

    def _fab(self, state):
        from pcbc.board import fab_package
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        fab_package(state, d)
        return {n: open(os.path.join(d, n), encoding="utf-8").read()
                for n in os.listdir(d)}, d

    def test_blind_via_and_plane_antipad(self):
        from pcbc.board import footprint
        state = make_state(width_mm=40, height_mm=30, layers=4)
        state.add_plane("AGND", "GND", layer="L2")
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                               .pad("2", net="GND", x=2, size_mm=1.6, drill_mm=1.0)
        state.place("J1", 10, 10, footprint=fp)
        state.route_net("SIG", segments=[{"from": [8, 10], "to": [20, 10], "layer": "L1", "width_mm": 0.3}],
                        vias=[{"x": 20, "y": 10, "drill_mm": 0.2, "pad_mm": 0.4,
                               "type": "blind", "from_layer": "L1", "to_layer": "L2"}])
        f, _d = self._fab(state)
        in1 = f["In1.Cu.gbr"]                                   # L2 : plan + antipads
        self.assertIn("G36*", in1)                               # région du plan AGND
        self.assertIn("%LPC*%", in1)                            # antipad via borgne (clear)
        self.assertIn("D03*", in1)                               # flash antipad
        kpcb = f["board.kicad_pcb"]
        self.assertIn('(via (at 20.000000 10.000000) (size 0.400000) (drill 0.200000) (layers "F.Cu" "In1.Cu")', kpcb)  # via borgne L1->L2
        self.assertIn('(zone (net 1) (net_name "GND") (layer "In1.Cu")', kpcb)  # plan en zone
        drl = f["drill.drl"]
        self.assertIn("T01C0.200", drl)                          # via borgne listée PLATED
        self.assertIn("T02C1.000", drl)                          # pad THT
        xml = f["board.xml"]
        self.assertIn('diameter_mm="0.2000" plated="Yes"', xml)

    def test_8l_gerber_naming(self):
        state = make_state(width_mm=80, height_mm=60, layers=8)
        state.route_net("SIG", segments=[
            {"from": [5, 5], "to": [20, 5], "layer": "L1", "width_mm": 0.3},
            {"from": [20, 5], "to": [30, 5], "layer": "L8", "width_mm": 0.4},
        ])
        f, d = self._fab(state)
        from pcbc.board import gerber_files
        names = [os.path.basename(p) for p in gerber_files(d)]
        self.assertEqual(names, ["F.Cu.gbr"] + [f"In{i}.Cu.gbr" for i in range(1, 7)]
                         + ["B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"])
        self.assertIn("%TF.FileFunction,Copper,L1,Top*%", f["F.Cu.gbr"])
        self.assertIn("%TF.FileFunction,Copper,L8,Bot*%", f["B.Cu.gbr"])
        self.assertIn("%TF.FileFunction,Copper,L5,Inner*%", f["In4.Cu.gbr"])   # L5 -> In4
        self.assertIn("X20000000Y5000000D02*X30000000Y5000000D01*", f["B.Cu.gbr"])  # piste L8 en B.Cu

    def test_silk_primitives(self):
        state = make_state(width_mm=40, height_mm=30)
        state.add_silk_text("REV A", 5, 5, size=1.5)
        state.data["board"].setdefault("silk", []).extend([
            {"kind": "line", "layer": "top", "x0": 1, "y0": 1, "x1": 10, "y1": 1},
            {"kind": "rect", "layer": "top", "x0": 20, "y0": 20, "x1": 25, "y1": 25},
            {"kind": "logo", "layer": "top", "x": 30, "y": 10,
             "polys": [[[0, 0], [5, 0], [5, 5], [0, 5]]]},
        ])
        f, _d = self._fab(state)
        silk = f["F.SilkS.gbr"]
        self.assertIn("G04 REV A*", silk)                        # texte
        self.assertIn("X1000000Y1000000D02*", silk)              # ligne
        self.assertIn("X10000000Y1000000D01*", silk)
        self.assertIn("X20000000Y20000000D02*", silk)            # rect
        self.assertIn("X25000000Y25000000D01*", silk)
        self.assertIn("G36*", silk)                              # logo en région
        self.assertIn("G37*", silk)

    def test_pnp_mpn_and_bom_datasheet_in_fab(self):
        from pcbc import new_schematic
        from pcbc.components import Resistor
        from pcbc.board.project import BoardProject
        sch = new_schematic("fab_ds")
        r1 = Resistor(value="10k", tol="1%", footprint="R_0603",
                      mpns=["ERA3AHD103V"], datasheet="https://www.example.com/era3ahd103v.pdf")
        p = BoardProject(sch, width_mm=40, height_mm=30)
        p.place(r1, 10, 10)
        with tempfile.TemporaryDirectory() as d:
            p.fab(d)
            pnp = open(os.path.join(d, "pnp.csv"), encoding="utf-8").read()
            bom = open(os.path.join(d, "bom.csv"), encoding="utf-8").read()
        self.assertIn("ERA3AHD103V", pnp)                       # MPN en colonne pnp
        self.assertIn("https://www.example.com/era3ahd103v.pdf", bom)  # datasheet en BOM
        self.assertIn("datasheet", bom.splitlines()[0])

    def test_empty_board_fab(self):
        f, _d = self._fab(make_state(width_mm=20, height_mm=10))
        self.assertIn("M48", f["drill.drl"])
        self.assertIn("M30", f["drill.drl"])
        self.assertNotIn("D03*", f["F.Cu.gbr"])                   # pas de pads
        self.assertNotIn("D01*", f["F.Cu.gbr"])                 # pas de pistes
        self.assertIn("MANIFOLD_SOLID_BREP('board'", f["board.step"])
        self.assertNotIn("MANIFOLD_SOLID_BREP('R", f["board.step"])
        self.assertIn("X = 20.00 mm", f["drawing.svg"])

    def test_step_without_components(self):
        from pcbc.board import footprint, write_step
        state = make_state(width_mm=30, height_mm=20)
        state.place("R1", 10, 10, footprint=footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0))
        with tempfile.TemporaryDirectory() as d:
            step = open(write_step(state, os.path.join(d, "s.step"), include_components=False),
                        encoding="utf-8").read()
        self.assertIn("MANIFOLD_SOLID_BREP('board'", step)
        self.assertNotIn("MANIFOLD_SOLID_BREP('R1'", step)

    def test_render_png_valid(self):
        from pcbc.board import render_png
        state = make_state(width_mm=20, height_mm=10)
        with tempfile.TemporaryDirectory() as d:
            p = render_png(state, os.path.join(d, "b.png"), scale=10.0)
            data = open(p, "rb").read()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(int.from_bytes(data[16:20], "big"), 200)   # width 20mm * 10
        self.assertEqual(int.from_bytes(data[20:24], "big"), 100)   # height 10mm * 10

    def test_gerbview_empty_dir(self):
        from pcbc.board import gerbview_command
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                gerbview_command(d)


class TestMaskSilkPasteOptions(unittest.TestCase):
    def _state(self):
        from pcbc.board import footprint
        state = make_state(width_mm=40, height_mm=20, mask_swell_mm=0.2, paste_shrink_pct=10.0)
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                             .pad("2", net="TP", x=2, size_mm=1.6, mask=False)
        state.place("R1", 10, 10, footprint=fp)
        state.add_silk_text("REV A", 5, 18, size=1.5)
        state.add_silk_rect(1, 1, 5, 4)
        state.add_mask_opening(30, 15, 35, 19)
        state.add_mask_keepout(20, 15, 25, 19)
        state.add_paste_keepout(15, 5, 20, 8)
        return state

    def test_options_stored_and_undoable(self):
        state = self._state()
        self.assertEqual(state.data["board"]["mask_swell_mm"], 0.2)
        self.assertEqual(len(state.data["board"]["silk"]), 2)
        self.assertEqual(len(state.data["constraints"]["mask_openings"]), 1)
        state.undo()  # retire paste_keepout
        self.assertEqual(state.data["constraints"]["paste_keep_out"], [])

    def test_mask_gerber_swell_exposed_openings_keepout(self):
        from pcbc.board.fab import _mask_gerber
        state = self._state()
        mask = _mask_gerber(state, "top")
        self.assertIn("C,1.400000", mask)   # pad 1.0 + 2*0.2
        self.assertIn("C,2.200000", mask)   # pad exposed 1.6 + 2*0.2 + 0.2
        self.assertIn("G36*", mask)          # mask_opening region
        self.assertIn("%LPC*%", mask)        # mask_keepout in clear

    def test_paste_shrink_and_keepout(self):
        from pcbc.board.fab import _paste_gerber
        state = self._state()
        paste = _paste_gerber(state, "top")
        self.assertIn("C,0.900000", paste)   # 1.0 * 0.9 (shrink 10%)
        self.assertIn("C,1.440000", paste)   # 1.6 * 0.9
        self.assertIn("%LPC*%", paste)       # paste_keepout

    def test_silk_gerber_text_and_rect(self):
        from pcbc.board.fab import _silkscreen_gerber
        state = self._state()
        silk = _silkscreen_gerber(state, "top")
        self.assertIn("G04 REV A*", silk)
        self.assertIn("D01*", silk)

    def test_silk_on_pad_warning(self):
        state = make_state(width_mm=40, height_mm=20)
        from pcbc.board import footprint
        state.place("R1", 10, 10, footprint=footprint(4, 2).pad("1", net="A", x=-2, size_mm=1.0))
        state.add_silk_text("X", 7.5, 9.5, size=2.0)  # box (7.5,9.5)-(8.7,11.5) overlaps the pad (8,10)
        v = run_drc(state)
        self.assertTrue(any(x.rule == "silk_on_pad" and x.severity == "warning" for x in v))
        self.assertFalse(any(x.rule == "silk_on_pad" and x.severity == "error" for x in v))


SVG_DEMO = '''<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" viewBox="0 0 20 10">
<rect x="1" y="1" width="4" height="4"/>
<path d="M10 1 L14 5 L10 9 Z"/>
<g transform="translate(16,2)"><circle cx="0" cy="0" r="2"/></g>
<text x="1" y="9">hello</text>
</svg>'''


class TestSvgLogo(unittest.TestCase):
    def test_parse_subset_and_warnings(self):
        from pcbc.board.logo import svg_to_polygons
        polys, warnings = svg_to_polygons(SVG_DEMO)
        self.assertEqual(len(polys), 3)          # rect + path + circle
        self.assertTrue(any("<text>" in w for w in warnings))
        rect = polys[0]
        self.assertEqual(len(rect), 4)
        # y inverted : rect y=1..5 in SVG -> 9..5 mm
        ys = sorted(pt[1] for pt in rect)
        self.assertAlmostEqual(ys[0], 5.0)
        self.assertAlmostEqual(ys[-1], 9.0)

    def test_width_mm_scaling(self):
        from pcbc.board.logo import svg_to_polygons
        polys, _ = svg_to_polygons(SVG_DEMO, width_mm=40)
        xs = [pt[0] for p in polys for pt in p]
        self.assertAlmostEqual(max(xs) - min(xs), 34.0)  # (18-1) * 2

    def test_add_logo_gerber_and_undo(self):
        from pcbc.board.fab import _silkscreen_gerber
        state = make_state(width_mm=60, height_mm=40)
        entry, warnings = state.add_logo(SVG_DEMO, 5, 5, width_mm=20)
        self.assertEqual(len(state.data["board"]["silk"]), 1)
        silk = _silkscreen_gerber(state, "top")
        self.assertIn("G36*", silk)
        self.assertIn("G37*", silk)
        state.undo()
        self.assertEqual(state.data["board"]["silk"], [])

    def test_logo_on_pad_warning_precise(self):
        from pcbc.board import footprint
        state = make_state(width_mm=60, height_mm=40)
        state.place("R1", 10, 10, footprint=footprint(4, 2).pad("1", net="A", x=-2, size_mm=1.0))
        # triangle whose the bbox overlaps the pad goal not the polygon lui-same
        tri_far = '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" viewBox="0 0 10 10"><path d="M0 0 L10 0 L0 1 Z"/></svg>'
        state.add_logo(tri_far, 7.0, 9.0)  # bbox touche (7.5..8.5, 9.5..10.5) goal not the triangle
        v = run_drc(state)
        self.assertFalse(any(x.rule == "silk_on_pad" for x in v))
        # triangle which couvre really the pad (8,10)
        tri_hit = '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" viewBox="0 0 10 10"><path d="M0 0 L10 10 L0 10 Z"/></svg>'
        state.add_logo(tri_hit, 7.0, 9.0)
        v = run_drc(state)
        self.assertTrue(any(x.rule == "silk_on_pad" and x.severity == "warning" for x in v))


class TestPadGridAlignment(unittest.TestCase):
    def test_pad_off_grid_warns_and_aligned_ok(self):
        state = make_state(width_mm=100, height_mm=80)
        state.data["board"]["grid_mm"] = 0.1
        fp_ok = {"w_mm": 4, "h_mm": 2, "pads": [{"net": "A", "x": -0.5, "y": 0, "size_mm": 0.4},
                                                 {"net": "B", "x": 0.5, "y": 0, "size_mm": 0.4}]}
        state.place("R1", 10.0, 10.0, rot=0, footprint=fp_ok)
        self.assertEqual([v for v in run_drc(state) if v.rule == "pad_grid_alignment"], [])
        # pad shifted of 0.05 mm (not a multiple of 0.1) : to the pose, the offset
        # is snapped at CEIL -> -0.5 mm, the pad colle to the grid (more of error)
        fp_off = {"w_mm": 4, "h_mm": 2, "pads": [{"net": "A", "x": -0.55, "y": 0, "size_mm": 0.4}]}
        state.place("R2", 20.0, 10.0, rot=0, footprint=fp_off)
        pad = state.data["placement"]["R2"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], -0.5)  # ceil(-5.5 g) = -5 g
        viol = [v for v in run_drc(state) if v.rule == "pad_grid_alignment"]
        self.assertEqual(viol, [])
        # injection manuelle of a pad off grid (out snap of place) -> no-go error
        state.data["placement"]["R2"]["footprint"]["pads"][0]["x"] = -0.55
        viol = [v for v in run_drc(state) if v.rule == "pad_grid_alignment"]
        self.assertEqual(len(viol), 1)
        self.assertEqual(viol[0].ref, "R2")
        self.assertEqual(viol[0].severity, "error")  # no-go, not a warning
        # rotation 90° : the offsets remain on the grid if the center y is
        state.place("R3", 30.5, 10.5, rot=90, footprint=fp_ok)
        self.assertEqual([v for v in run_drc(state) if v.rule == "pad_grid_alignment" and v.ref == "R3"], [])



class TestGridFromComponentGcd(unittest.TestCase):
    def test_grid_is_gcd_of_pad_offsets_and_divisor_override(self):
        from pcbc.board.placement import compute_grid_from_pitches, prefill_grid
        state = make_state(width_mm=30, height_mm=20)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "A", "x": -0.5, "y": 0, "size_mm": 0.4},
            {"net": "B", "x": 0.5, "y": 0, "size_mm": 0.4}]}
        state.place("R1", 10, 10, footprint=fp)
        fp2 = {"w_mm": 3.2, "h_mm": 1.6, "pads": [  # 0603 : offsets ±0.95
            {"net": "A", "x": -0.95, "y": 0, "size_mm": 0.8},
            {"net": "B", "x": 0.95, "y": 0, "size_mm": 0.8}]}
        state.place("C1", 20, 10, footprint=fp2)
        self.assertAlmostEqual(compute_grid_from_pitches(state), 0.05)  # GCD(0.5, 0.95)
        prefill_grid(state)
        self.assertAlmostEqual(state.data["board"]["grid_mm"], 0.05)  # placed by prefill (GCD)
        # override more end (divisor of GCD) : accepted
        prefill_grid(state, grid_mm=0.025)
        self.assertAlmostEqual(state.data["board"]["grid_mm"], 0.05)  # board unchanged (0.025 = param, not Stored)
        # no-multiple (0.07) : pads fall off grid -> no-go DRC error
        state.data["board"]["grid_mm"] = 0.07
        viol = [v for v in run_drc(state) if v.rule == "pad_grid_alignment"]
        self.assertTrue(viol)
        self.assertEqual(viol[0].severity, "error")



class TestTraceWidthGrid(unittest.TestCase):
    def test_trace_width_must_be_multiple_of_grid(self):
        state = make_state(width_mm=30, height_mm=20)
        state.data["board"]["grid_mm"] = 0.1
        from pcbc.board.drc import run_drc, ipc_rules
        # not of net routed -> nothing to check
        self.assertEqual([v for v in run_drc(state) if v.rule == "trace_width_grid"], [])
        # width placed no multiple of the grid -> no-go
        state.data["routing"]["nets"]["SIG"] = {"segments": [], "vias": [], "width_mm": 0.15}
        viol = [v for v in run_drc(state) if v.rule == "trace_width_grid"]
        self.assertEqual(len(viol), 1)
        self.assertEqual(viol[0].severity, "error")


class TestGoldenGrid25um(unittest.TestCase):
    """Golden rule revised : grille fixe 0,025 mm (adjustable), snap CEIL of pads
    (floor->ceil to the peinture, 2N+1 garanti), width of trace at ceil + impair."""

    def test_operator_grid_25um(self):
        from pcbc.board.geometry import board_grid_mm
        self.assertEqual(board_grid_mm({}), 0.05)               # placeholder by default
        self.assertEqual(board_grid_mm({"grid_mm": 0.025}), 0.025)  # grille fixe 25 um (operator)

    def test_snap_width_ceil_odd(self):
        from pcbc.board.geometry import snap_width_2n1
        self.assertAlmostEqual(snap_width_2n1(0.2, 0.025), 0.225)   # ceil(8)=8 pair -> 9 (2N+1)
        self.assertAlmostEqual(snap_width_2n1(2.973, 0.05), 3.05)   # ceil(59.46)=60 -> 61
        self.assertAlmostEqual(snap_width_2n1(0.2, 0.05, 0.21), 0.25)  # never under the min

    def test_pad_offset_snapped_ceil_and_painted_floor_ceil(self):
        import math
        from pcbc.board.geometry import snap_pad_offset_ceil
        from pcbc.board import BoardState, run_drc
        g = 0.025
        # offset 0,635 mm = 25,4 g -> ceil = 26 g = 0,650 mm
        self.assertAlmostEqual(snap_pad_offset_ceil(0.635, g), 0.650)
        # pose : the reference colle to the grid, the pad also (ceil of the offset)
        state = BoardState()
        state.set_board(40, 20, layers=2, ipc_class="2", grid_mm=g)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": 0.635, "y": 0, "size_mm": 0.3},
            {"net": "SIG", "x": 2.0, "y": 0, "size_mm": 0.3}]}
        state.place("R1", 5, 10, footprint=fp)
        pad = state.data["placement"]["R1"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], 0.650)  # ceil(25,4 g)
        # the pad peint of floor to ceil of its edges = 2N+1 cellules (impair) :
        # edges to 0,650 ± 0,15 = 0,500 / 0,800 mm -> 20 g .. 32 g -> 13 cellules
        h = 0.3 / 2 / g
        cells = math.ceil(0.650 / g + h) - math.floor(0.650 / g - h) + 1
        self.assertEqual(cells % 2, 1)
        # DRC : pad well on the grid (not of pad_grid_alignment)
        state.place("R2", 30, 10, footprint=dict(fp))
        self.assertEqual([v for v in run_drc(state) if v.rule == "pad_grid_alignment"], [])

    def test_place_snaps_pad_size_to_odd_when_operator_grid(self):
        from pcbc.board import BoardState, run_drc
        # grille placed explicitly (operator) -> sizes of pad snapped ceil+impair
        state = BoardState()
        state.set_board(40, 20, layers=2, ipc_class="2", grid_mm=0.025)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": 0.635, "y": 0, "size_mm": 0.3},
            {"net": "SIG", "x": 2.0, "y": 0, "size_mm": 0.3}]}
        state.place("R1", 5, 10, footprint=fp)
        pad = state.data["placement"]["R1"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], 0.650)          # offset ceil
        self.assertAlmostEqual(pad["size_mm"], 0.325)    # ceil(0.3/0.025)=12 pair -> 13 = 2N+1
        # no error pad_size_grid (footprint conforme by construction)
        self.assertEqual([v for v in run_drc(state) if v.rule == "pad_size_grid"], [])
        # injection manuelle of a size pair -> error (error of fabrication)
        state.data["placement"]["R1"]["footprint"]["pads"][0]["size_mm"] = 0.3
        v = [x for x in run_drc(state) if x.rule == "pad_size_grid"]
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0].severity, "error")
