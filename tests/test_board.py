import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda.board import BoardState, Violation, ipc_rules, run_drc


def make_state(**board):
    state = BoardState()
    state.set_board(board.get("width_mm", 100), board.get("height_mm", 80),
                    layers=board.get("layers", 2),
                    ipc_class=board.get("ipc_class", "2"))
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
        state.revert_to(first_place_seq + 1)  # garde set_board, R1@10 et C1@20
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
        state.undo()  # annule le nouveau routage -> SIG absent
        self.assertNotIn("SIG", state.data["routing"]["nets"])
        state.undo()  # annule remove_net -> routage d'origine restauré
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
        # 0.15 mm entre boîtiers : OK en classe 3 (0.10), KO en classe 1 (0.25)
        def gap_violation(ipc_class):
            state = make_state(ipc_class=ipc_class)
            state.place("R1", 10, 10, footprint={"w_mm": 2, "h_mm": 2})
            state.place("C1", 12.15, 10, footprint={"w_mm": 2, "h_mm": 2})
            return [v for v in run_drc(state) if v.rule == "component_clearance"]
        self.assertEqual(gap_violation("3"), [])
        self.assertEqual(len(gap_violation("1")), 1)

    def test_rotation_swaps_footprint(self):
        state = make_state()
        # rot=90 : empreinte 10x2 -> bounding box 2x10 (x 39-41, y 35-45) ;
        # C1 en (43, 40) serait en recouvrement sans la rotation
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
        # sur couches différentes : pas de conflit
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


class TestRender(unittest.TestCase):
    def test_render_svg_contains_elements(self):
        from netgen_eda.board import render_svg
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
        from netgen_eda.board import extract_patch
        raw = 'Voici le patch:\n```json\n{"ops": [{"op": "place", "ref": "R1", "x": 5, "y": 5}]}\n```'
        patch = extract_patch(raw)
        self.assertEqual(patch["ops"][0]["ref"], "R1")

    def test_apply_patch_places_and_logs(self):
        from netgen_eda.board import apply_patch
        state = make_state()
        apply_patch(state, {"ops": [{"op": "place", "ref": "R1", "x": 10, "y": 10, "rot": 90}]})
        self.assertEqual(state.data["placement"]["R1"]["rot"], 90)
        self.assertEqual(state.data["history"][-1]["action"], "place")

    def test_apply_patch_rejects_unknown_op(self):
        from netgen_eda.board import apply_patch
        state = make_state()
        with self.assertRaises(ValueError):
            apply_patch(state, {"ops": [{"op": "delete_everything"}]})

    def test_run_stage_with_fake_llm_fixes_violation(self):
        from netgen_eda.board import BoardAgent
        state = make_state(ipc_class="2")
        state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 4})
        state.place("C1", 11, 10, footprint={"w_mm": 4, "h_mm": 4})  # recouvrement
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
        from netgen_eda.board import BoardAgent
        agent = BoardAgent(make_state(), llm=lambda p: "{}")
        with self.assertRaises(ValueError):
            agent.vision_check("/tmp/board.svg")

    def test_vision_check_renders_and_calls(self):
        import os
        import tempfile
        from netgen_eda.board import BoardAgent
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
        # OUT n'a aucun segment : ses deux pads sont non reliés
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
        # R1 tourné à 90° : pad IN en (11, 8.5), pad OUT en (9, 11.5)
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
        from netgen_eda.board import clearance_between
        state = make_state(ipc_class="2")  # min 0.15
        state.add_net_class("power", trace_width_mm=0.5, clearance_mm=0.4)
        state.assign_net_class("VCC", "power")
        state.route_net("VCC", segments=[{"from": [0, 0], "to": [5, 0], "width_mm": 0.3}])
        violations = run_drc(state)
        self.assertTrue(any(v.rule == "min_trace_width" and v.net == "VCC" for v in violations))
        self.assertEqual(clearance_between(state, "VCC", "SIG"), 0.4)

    def test_custom_clearance_rule(self):
        state = make_state(ipc_class="2")
        state.add_custom_rule("HV clearance", "clearance", 2.0, net_a="HV*", net_b="*")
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
        state.revert_to(1)  # annule tout sauf set_board
        self.assertEqual(state.data["rules"]["net_classes"], {"default": {}})
        self.assertEqual(state.data["rules"]["net_class_of"], {})
        self.assertEqual(state.data["rules"]["custom_rules"], [])


class TestRouter(unittest.TestCase):
    def _board(self):
        state = make_state(width_mm=30, height_mm=20, ipc_class="2")
        state.place("R1", 5, 10, footprint=rlc_footprint())
        state.place("C1", 25, 10, footprint=rlc_footprint())
        return state

    def test_astar_straight(self):
        from netgen_eda.board import astar_route
        state = self._board()
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)
        self.assertTrue(result["segments"])

    def test_astar_detours_around_partial_wall(self):
        from netgen_eda.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[{"from": [15, 5], "to": [15, 15], "layer": "top", "width_mm": 0.2}])
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)

    def test_astar_uses_via_when_top_blocked(self):
        from netgen_eda.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[{"from": [15, 0], "to": [15, 20], "layer": "top", "width_mm": 0.2}])
        result = astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5)
        self.assertIsNotNone(result)
        self.assertTrue(result["vias"])

    def test_astar_returns_none_when_fully_blocked(self):
        from netgen_eda.board import astar_route
        state = self._board()
        state.route_net("BLK", segments=[
            {"from": [15, 0], "to": [15, 20], "layer": "top", "width_mm": 0.2},
            {"from": [15, 0], "to": [15, 20], "layer": "bottom", "width_mm": 0.2},
        ])
        self.assertIsNone(astar_route(state, (3.5, 9), (23.5, 9), net="IN", grid_mm=0.5))

    def test_connect_net_makes_drc_connectivity_clean(self):
        from netgen_eda.board import connect_net
        state = self._board()
        self.assertTrue(connect_net(state, "IN", grid_mm=0.5))
        self.assertTrue(connect_net(state, "OUT", grid_mm=0.5))
        violations = run_drc(state)
        self.assertFalse(any(v.rule == "net_connectivity" for v in violations))

    def test_connect_net_is_undoable(self):
        from netgen_eda.board import connect_net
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
        from netgen_eda.board import write_gerber
        with tempfile.TemporaryDirectory() as d:
            write_gerber(golden_state(), d, check=False)
            for name in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr"):
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    produced = f.read()
                with open(os.path.join(GOLDEN_DIR, name), encoding="utf-8") as f:
                    expected = f.read()
                self.assertEqual(produced, expected, f"Gerber {name} différent du golden")

    def test_export_is_deterministic(self):
        from netgen_eda.board import write_gerber
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            write_gerber(golden_state(), d1, check=False)
            write_gerber(golden_state(), d2, check=False)
            for name in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr"):
                with open(os.path.join(d1, name)) as a, open(os.path.join(d2, name)) as b:
                    self.assertEqual(a.read(), b.read())

    def test_check_refuses_dirty_board(self):
        from netgen_eda.board import write_gerber
        state = golden_state()
        state.place("C2", 5.5, 10, footprint=rlc_footprint())  # recouvrement
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                write_gerber(state, d, check=True)

    def test_bottom_layer_and_via_exported(self):
        from netgen_eda.board import write_gerber
        state = golden_state()
        state.route_net("IN", segments=[
            {"from": [3.5, 9], "to": [12, 9], "layer": "top", "width_mm": 0.3},
            {"from": [12, 9], "to": [23.5, 9], "layer": "bottom", "width_mm": 0.3},
        ], vias=[{"x": 12, "y": 9, "drill_mm": 0.3, "pad_mm": 0.6}])
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            with open(os.path.join(d, "B.Cu.gbr"), encoding="utf-8") as f:
                bottom = f.read()
            self.assertIn("X12000000Y9000000D03", bottom)  # flash du via
            self.assertIn("D01", bottom)  # piste bottom
            with open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8") as f:
                top = f.read()
            self.assertIn("X12000000Y9000000D03", top)  # via flashé aussi en top
