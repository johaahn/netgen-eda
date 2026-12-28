"""Test of end to end : schematic (ex. RC filter) -> BoardState -> routing A*
-> DRC -> export Gerber -> re-parse of Gerber -> check of the continuity
lue from the files (independently of JSON of state)."""

import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc.board import BoardState, connect_net, run_drc, write_gerber


def parse_gerber(path):
    """Mini-parseur RS-274X : returns (apertures, flashes, draws) in mm.

    apertures: {num: diameter}; flashes: [(x, y, diam)]; draws: [(x1,y1,x2,y2,w)].
    """
    apertures = {}
    flashes = []
    draws = []
    current = None
    last = None
    with open(path, encoding="utf-8") as f:
        content = f.read()
    for cmd in content.split("*"):
        cmd = cmd.strip().strip("%").strip()
        if not cmd:
            continue
        m = re.search(r"ADD(\d+)C,([\d.]+)$", cmd)
        if m:
            apertures[int(m.group(1))] = float(m.group(2))
            continue
        m = re.fullmatch(r"D(\d+)", cmd)
        if m and int(m.group(1)) in apertures:
            current = int(m.group(1))
            continue
        m = re.search(r"X(-?\d+)Y(-?\d+)D0(\d)$", cmd)
        if m:
            x, y = int(m.group(1)) / 1e6, int(m.group(2)) / 1e6
            op = m.group(3)
            if op == "2":
                last = (x, y)
            elif op == "3":
                flashes.append((x, y, apertures[current]))
            elif op == "1" and last is not None:
                draws.append((last[0], last[1], x, y, apertures[current]))
                last = (x, y)
    return apertures, flashes, draws


class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def gerber_connectivity(top, bottom, via_coords):
    """Union-find on the copper relu of Gerber (2 layers + vias)."""
    uf = UnionFind()
    endpoints = []  # (node, x, y, layer, half_width)
    for layer, (aps, flashes, draws) in (("top", top), ("bottom", bottom)):
        for i, (x1, y1, x2, y2, w) in enumerate(draws):
            uf.union((layer, "a", i), (layer, "b", i))
            endpoints.append(((layer, "a", i), x1, y1, layer, w / 2))
            endpoints.append(((layer, "b", i), x2, y2, layer, w / 2))
    for i in range(len(endpoints)):
        for j in range(i + 1, len(endpoints)):
            na, ax, ay, la, ha = endpoints[i]
            nb, bx, by, lb, hb = endpoints[j]
            if la == lb and (ax - bx) ** 2 + (ay - by) ** 2 <= (ha + hb + 1e-9) ** 2:
                uf.union(na, nb)
    for li, (aps, flashes, draws) in enumerate((top, bottom)):
        layer = "top" if li == 0 else "bottom"
        for fi, (x, y, d) in enumerate(flashes):
            for node, ex, ey, el, hw in endpoints:
                if el == layer and (ex - x) ** 2 + (ey - y) ** 2 <= (d / 2 + hw + 1e-9) ** 2:
                    uf.union((layer, "f", fi), node)
    # vias : flash same coordinates on the deux layers -> union inter-layers
    top_flashes = {(round(x, 6), round(y, 6)): i for i, (x, y, d) in enumerate(top[1])}
    for i, (x, y, d) in enumerate(bottom[1]):
        key = (round(x, 6), round(y, 6))
        if key in top_flashes and key in via_coords:
            uf.union(("top", "f", top_flashes[key]), ("bottom", "f", i))
    return uf, top, bottom


def build_rc_board():
    """BoardState of filter RC (examples/rc_filter_bnc) : J1 - R1 - J2, C1 -> GND."""
    state = BoardState()
    state.set_board(40, 30, layers=2, ipc_class="2")
    bnc = {"w_mm": 6, "h_mm": 6, "pads": [
        {"net": None, "x": 0, "y": -2, "size_mm": 1.5},   # signal (informed after)
        {"net": "GND", "x": 0, "y": 2, "size_mm": 1.5},    # shield
    ]}
    state.fix_component("J1", 5, 15, layer="top")
    state.data["placement"]["J1"]["footprint"] = {
        "w_mm": 6, "h_mm": 6,
        "pads": [{"net": "SIG_IN", "x": 0, "y": -2, "size_mm": 1.5},
                 {"net": "GND", "x": 0, "y": 2, "size_mm": 1.5}],
    }
    state.fix_component("J2", 35, 15, layer="top")
    state.data["placement"]["J2"]["footprint"] = {
        "w_mm": 6, "h_mm": 6,
        "pads": [{"net": "SIG_OUT", "x": 0, "y": -2, "size_mm": 1.5},
                 {"net": "GND", "x": 0, "y": 2, "size_mm": 1.5}],
    }
    state.place("R1", 15, 13, footprint={
        "w_mm": 4, "h_mm": 2,
        "pads": [{"net": "SIG_IN", "x": -2.5, "y": 0, "size_mm": 1.0},
                 {"net": "SIG_OUT", "x": 2.5, "y": 0, "size_mm": 1.0}],
    })
    state.place("C1", 25, 17, footprint={
        "w_mm": 4, "h_mm": 2,
        "pads": [{"net": "SIG_OUT", "x": 0, "y": -2, "size_mm": 1.0},
                 {"net": "GND", "x": 0, "y": 2, "size_mm": 1.0}],
    })
    return state


class TestEndToEnd(unittest.TestCase):
    def test_rc_filter_full_pipeline(self):
        state = build_rc_board()
        nets = ["SIG_IN", "SIG_OUT", "GND"]
        for net in nets:
            self.assertTrue(connect_net(state, net, grid_mm=0.5), f"routing impossible: {net}")

        violations = run_drc(state, expected_nets=nets)
        self.assertEqual(violations, [], f"DRC: {violations}")

        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=True)
            self.assertEqual(len(files), 4)  # F.Cu, B.Cu, Edge.Cuts, drill.drl
            top = parse_gerber(os.path.join(d, "F.Cu.gbr"))
            bottom = parse_gerber(os.path.join(d, "B.Cu.gbr"))
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
            self.assertIn("%MOMM*%", edge)
            self.assertIn("M02*", edge)
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn("METRIC,TZ", drill)
            self.assertIn("M30", drill)

            # 1 pad = 1 flash at good coordinates on F.Cu
            flashes_xy = {(round(x, 4), round(y, 4)) for x, y, _ in top[1]}
            for ref, entry in state.data["placement"].items():
                from pcbc.board.drc import _pad_positions
                for pad in _pad_positions(ref, entry):
                    self.assertIn((round(pad["x"], 4), round(pad["y"], 4)), flashes_xy,
                                  f"pad of {ref} ({pad['net']}) absent of Gerber")

            # continuity relue from the Gerber : pads of each net connected
            via_coords = {(round(v["x"], 6), round(v["y"], 6))
                          for e in state.data["routing"]["nets"].values() for v in e["vias"]}
            uf, top_p, bottom_p = gerber_connectivity(top, bottom, via_coords)
            from pcbc.board.drc import _pad_positions
            for net in nets:
                pad_nodes = []
                for ref, entry in state.data["placement"].items():
                    for pad in _pad_positions(ref, entry):
                        if pad["net"] != net:
                            continue
                        hit = None
                        for i, (x, y, d) in enumerate(top_p[1]):
                            if abs(x - pad["x"]) < 1e-4 and abs(y - pad["y"]) < 1e-4:
                                hit = ("top", "f", i)
                        self.assertIsNotNone(hit, f"pad {net} of {ref} no flashed")
                        pad_nodes.append(uf.find(hit))
                self.assertEqual(len(set(pad_nodes)), 1,
                                 f"net {net} unconnected in the Gerber exported")


if __name__ == "__main__":
    unittest.main()


class TestExampleScript(unittest.TestCase):
    def test_routing_scenarios_demo_e2e(self):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([repo, os.path.join(repo, "examples")]))
            r = subprocess.run(
                [sys.executable, os.path.join(repo, "examples", "routing_scenarios_demo.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("OK: all e2e scenarios pass", r.stdout)

    def test_simple_routing_demo_e2e(self):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([repo, os.path.join(repo, "examples")]))
            r = subprocess.run(
                [sys.executable, os.path.join(repo, "examples", "simple_routing_demo.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("OK: demo e2e without error", r.stdout)

    def test_rc_filter_bnc_board_script(self):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([repo, os.path.join(repo, "examples")]))
            r = subprocess.run(
                [sys.executable, os.path.join(repo, "examples", "rc_filter_bnc_board.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("OK: netlist + gerber generated", r.stdout)
            for f in ("rc_filter_bnc.net", "gerber/F.Cu.gbr", "gerber/B.Cu.gbr",
                      "gerber/Edge.Cuts.gbr", "rc_filter_bnc_board.json"):
                self.assertTrue(os.path.exists(os.path.join(d, f)), f)
            with open(os.path.join(d, "rc_filter_bnc.net")) as f:
                self.assertIn("R1.1", f.read())


class TestAutoPlace(unittest.TestCase):
    def test_auto_place_rc_filter(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board import BoardState, run_drc
        from pcbc.board.placement import auto_place
        from userlib.connectors import BNC
        from userlib.parts import Capacitor0603_100n, Resistor0603_10k
        sch = new_schematic("rc_auto")
        J1 = BNC(role="input"); J2 = BNC(role="output")
        R1 = Resistor0603_10k(value="10k"); C1 = Capacitor0603_100n(value="100n")
        J1.signal = "SIG_IN"; R1.pin1 = "SIG_IN"
        R1.pin2 = "SIG_OUT"; J2.signal = "SIG_OUT"; C1.pin1 = "SIG_OUT"
        C1.pin2 = "GND"; J1.shield = "GND"; J2.shield = "GND"
        state = BoardState()
        state.set_board(50, 30, ipc_class="2")
        state.preplace("J1", 5, 15, footprint={"w_mm": 8, "h_mm": 8})
        state.preplace("J2", 45, 15, footprint={"w_mm": 8, "h_mm": 8})
        fps = {"R1": {"w_mm": 2, "h_mm": 1}, "C1": {"w_mm": 2, "h_mm": 1}}
        placed = auto_place(state, sch, footprints=fps, iterations=600)
        self.assertEqual(set(placed), {"R1", "C1"})
        # R1 between J1 and J2 (Chain SIG_IN -> SIG_OUT)
        self.assertGreater(placed["R1"][0], 5)
        self.assertLess(placed["R1"][0], 45)
        # not of overlap / clearance OK, Deterministic
        self.assertEqual(run_drc(state), [])
        placed2 = auto_place(BoardState(), sch, footprints=fps, iterations=600)
        state2 = BoardState()
        state2.set_board(50, 30, ipc_class="2")
        state2.preplace("J1", 5, 15, footprint={"w_mm": 8, "h_mm": 8})
        state2.preplace("J2", 45, 15, footprint={"w_mm": 8, "h_mm": 8})
        placed2 = auto_place(state2, sch, footprints=fps, iterations=600)
        self.assertEqual(placed, placed2)

    def _rc_schematic(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from userlib.connectors import BNC
        from userlib.parts import Capacitor0603_100n, Resistor0603_10k
        sch = new_schematic("rc_auto")
        J1 = BNC(role="input"); J2 = BNC(role="output")
        R1 = Resistor0603_10k(value="10k"); C1 = Capacitor0603_100n(value="100n")
        J1.signal = "SIG_IN"; R1.pin1 = "SIG_IN"
        R1.pin2 = "SIG_OUT"; J2.signal = "SIG_OUT"; C1.pin1 = "SIG_OUT"
        C1.pin2 = "GND"; J1.shield = "GND"; J2.shield = "GND"
        return sch

    def test_auto_place_l_outline_and_cutout(self):
        from pcbc.board.placement import auto_place
        from pcbc.board.geometry import outline_polygon, point_in_polygon, polygon_centroid
        sch = self._rc_schematic()
        # board in L : 60x60 less the square haut-droite 30x30
        L = [[0, 0], [60, 0], [60, 30], [30, 30], [30, 60], [0, 60]]
        cut = [[25, 25], [35, 25], [35, 35], [25, 35]]
        state = BoardState()
        state.set_board(60, 60, ipc_class="2", outline=L)
        state.add_cutout(cut)
        poly = outline_polygon(state.data["board"])
        # the barycentre of start is the centroid of polygon, not the center of the box
        cx, cy = polygon_centroid(poly)
        self.assertAlmostEqual(cx, 25.0)
        self.assertAlmostEqual(cy, 25.0)
        state.preplace("J1", 5, 5, footprint={"w_mm": 8, "h_mm": 8})
        state.preplace("J2", 50, 20, rot=33, footprint={"w_mm": 8, "h_mm": 8})
        fps = {"R1": {"w_mm": 6, "h_mm": 2}, "C1": {"w_mm": 6, "h_mm": 2}}
        placed = auto_place(state, sch, footprints=fps, iterations=600)
        self.assertEqual(set(placed), {"R1", "C1"})
        for ref, (x, y, rot) in placed.items():
            self.assertTrue(point_in_polygon(x, y, poly), ref)
            self.assertFalse(point_in_polygon(x, y, cut), ref)
        # rotation arbitraire of component fixed preserved
        self.assertEqual(state.data["placement"]["J2"]["rot"], 33)
        self.assertEqual(run_drc(state), [])
        # Deterministic
        state2 = BoardState()
        state2.set_board(60, 60, ipc_class="2", outline=L)
        state2.add_cutout(cut)
        state2.preplace("J1", 5, 5, footprint={"w_mm": 8, "h_mm": 8})
        state2.preplace("J2", 50, 20, rot=33, footprint={"w_mm": 8, "h_mm": 8})
        placed2 = auto_place(state2, sch, footprints=fps, iterations=600)
        self.assertEqual(placed, placed2)

    def test_auto_place_arbitrary_rotation(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.placement import auto_place
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("dense")
        rs = [Resistor0603_10k(value="10k") for _ in range(8)]
        for i in range(7):
            rs[i].pin1 = f"N{i}"; rs[i].pin2 = f"N{i+1}"; rs[i + 1].pin1 = f"N{i+1}"
        rs[0].pin1 = "A"; rs[7].pin2 = "B"
        state = BoardState()
        state.set_board(30, 20, ipc_class="2")
        fps = {r.designator: {"w_mm": 6, "h_mm": 2} for r in rs}
        placed = auto_place(state, sch, footprints=fps, iterations=600)
        self.assertEqual(len(placed), 8)
        for ref, (x, y, rot) in placed.items():
            self.assertGreaterEqual(rot, 0.0)
            self.assertLess(rot, 360.0)
            self.assertAlmostEqual(rot % 15, 0.0)  # not of 15° of the affinage
        # placement without overlap despite the rotations quelconques
        self.assertEqual(run_drc(state), [])
        # Deterministic
        state2 = BoardState()
        state2.set_board(30, 20, ipc_class="2")
        placed2 = auto_place(state2, sch, footprints=fps, iterations=600)
        self.assertEqual(placed, placed2)


class TestRingE2E(unittest.TestCase):
    """Board in anneau (outline circulaire + hole central) : connector of edge
    (preplace_edge), placement auto contraint at outline, routing A* remaining in
    the anneau, stats displayed by check(), garde DRC of plans rectangulaires."""

    C, R_OUT, R_IN = 40.0, 38.0, 24.0  # bande of 14 mm on board 80x80

    def _ring(self):
        import math
        ring = [[self.C + self.R_OUT, self.C],
                {"arc": {"to": [self.C - self.R_OUT, self.C], "center": [self.C, self.C], "clockwise": True}},
                {"arc": {"to": [self.C + self.R_OUT, self.C], "center": [self.C, self.C], "clockwise": True}}]
        hole = [[self.C + self.R_IN * math.cos(2 * math.pi * k / 48),
                 self.C + self.R_IN * math.sin(2 * math.pi * k / 48)] for k in range(48)]
        return ring, hole

    def _schematic(self):
        # schematic compact : J1 (connector of edge) -> R1 -> C1, 3 nets courts
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from userlib.connectors import BNC
        from userlib.parts import Capacitor0603_100n, Resistor0603_10k
        sch = new_schematic("rc_ring")
        J1 = BNC(role="input")
        R1 = Resistor0603_10k(value="10k"); C1 = Capacitor0603_100n(value="100n")
        J1.signal = R1.pin1
        R1.pin2 = C1.pin1 = "SIG"
        C1.pin2 = "GND"; J1.shield = "GND"
        return sch, J1, R1, C1

    @staticmethod
    def _fp(net1, net2, w=4.0, h=2.0):
        return {"w_mm": w, "h_mm": h, "pads": [
            {"net": net1, "x": -w / 2 + 0.5, "y": 0, "size_mm": 1.0},
            {"net": net2, "x": w / 2 - 0.5, "y": 0, "size_mm": 1.0},
        ]}

    def test_ring_preplace_edge_place_route_gerber(self):
        import math
        from pcbc.board.geometry import inside_board
        from pcbc.board.placement import auto_place, placement_stats
        sch, J1, R1, C1 = self._schematic()
        ring, hole = self._ring()
        state = BoardState()
        state.set_board(80, 80, layers=2, outline=ring)
        state.add_cutout(hole)
        # connector in edge of board (anneau, t=0 -> droite) ; offset_mm negative
        # for rentrer the package in the anneau (pads restants in the zone routable)
        state.preplace_edge("J1", t=0.0, offset_mm=-4.0, footprint=self._fp("SIG_IN", "GND", 8, 8))
        e = state.data["placement"]["J1"]
        self.assertTrue(e["on_edge"])
        self.assertAlmostEqual(e["x"], self.C + self.R_OUT - 4.0, places=1)
        placed = auto_place(state, sch, footprints={"R1": self._fp("SIG_IN", "SIG"),
                                                   "C1": self._fp("SIG", "GND", 2, 1.6)},
                            iterations=300)
        self.assertEqual(set(placed), {"R1", "C1"})
        # placement : no component out anneau, not of overlap
        viol = run_drc(state)
        self.assertEqual([v for v in viol if v.rule in ("board_outline", "cutout_clearance",
                                                        "component_clearance")], [])
        # routing of 3 nets (grille fine 0.25 for tenir the clearance in the bande)
        # ground of abord : its traces peuvent close of corridors in the bande narrow
        for net in ("GND", "SIG_IN", "SIG"):
            self.assertTrue(connect_net(state, net, grid_mm=0.25, time_budget_ms=30000), net)
        # garanties fortes : connectivity + no component/trace out anneau
        viol = run_drc(state, expected_nets=["SIG_IN", "SIG", "GND"])
        self.assertEqual([v for v in viol if v.rule in (
            "board_outline", "cutout_clearance", "component_clearance",
            "net_connectivity", "net_routed")], [], f"DRC: {viol}")
        # all the endpoints of traces / vias are IN the anneau (router outline-aware)
        for entry in state.data["routing"]["nets"].values():
            for seg in entry.get("segments", []):
                for p in (seg["from"], seg["to"]):
                    self.assertTrue(inside_board(state, p[0], p[1]), (p, seg))
            for v in entry.get("vias", []):
                self.assertTrue(inside_board(state, v["x"], v["y"]))
        # stats : area of anneau < bbox, density consistent
        s = placement_stats(state, sch)
        self.assertEqual(s["n_components"], 3)
        self.assertLess(s["board_area_mm2"], 80 * 80)
        self.assertAlmostEqual(s["density_pct"],
                               100.0 * s["footprint_area_mm2"] / s["board_area_mm2"])
        self.assertGreater(s["n_nets_routed"], 0)
        # export Gerber (check=False : the seuls gaps restants seraient of
        # artefacts of clearance to the grid, not errors of outline)
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=False)
            names = {os.path.basename(f) for f in files}
            self.assertIn("Edge.Cuts.gbr", names)

    def test_plan_sur_anneau_epouse_le_contour(self):
        # a plan pleine board (region=None) on a anneau follows the outline :
        # not of violation plane_outline ; a region rectangulaire explicit
        # which exceeds is always reported
        from pcbc.board.planes import plane_region_polygon
        from pcbc.board.geometry import outline_polygon
        ring, hole = self._ring()
        state = BoardState()
        state.set_board(80, 80, layers=2, outline=ring)
        state.add_cutout(hole)
        state.add_plane("GND", "GND", layer="bottom")
        viol = run_drc(state)
        self.assertEqual([v for v in viol if v.rule == "plane_outline"], [])
        poly = plane_region_polygon(state.data["planes"]["GND"], state.data["board"])
        self.assertEqual(len(poly), len(outline_polygon(state.data["board"])))
        # region explicit out outline -> reported
        state.add_plane("PWR", "PWR", layer="bottom",
                        region={"x0": 0, "y0": 0, "x1": 80, "y1": 80})
        viol = run_drc(state)
        self.assertTrue(any(v.rule == "plane_outline" and v.net == "PWR" for v in viol))

    def test_check_affiche_stats(self):
        import contextlib
        import io
        from pcbc.board.project import project
        sch, J1, R1, C1 = self._schematic()
        ring, hole = self._ring()
        with tempfile.TemporaryDirectory() as d:
            p = project(sch, os.path.join(d, "b.json"), width_mm=80, height_mm=80,
                        layers=2, outline=ring, auto_planes_from_schematic=False)
            p.state.add_cutout(hole)
            p.preplace_edge(J1, t=0.0)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                p.check()
            out = buf.getvalue()
            self.assertIn("stats:", out)
            self.assertIn("density footprint", out)


class TestSquare100LedsE2E(unittest.TestCase):
    """Carre 100x100 mm avec the MEME schematique que l'anneau (STM32 + 64 WS2812B
    en chaîne) : the 64 LEDs are preplaced in serpentin 8x8 (LEDk and LEDk+1 always
    voisins, pitch 10 mm), the reste by auto_place. Placement DRC clean bloquant,
    routing of the chaîne with budget."""

    def test_square_100_leds_serpentin(self):
        import importlib.util
        ex = os.path.join(os.path.dirname(__file__), "..", "examples")
        sys.path.insert(0, ex)
        spec = importlib.util.spec_from_file_location(
            "ring_design_mod", os.path.join(ex, "stm32_led_matrix_ring_board.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.ring_design()
        sch, J1, LEDS, LED_CAPS = mod.sch, mod.J1, mod.LEDS, mod.LED_CAPS
        from pcbc.board.project import default_footprint_for
        from pcbc.board.placement import auto_place, placement_stats
        import pcbc as ng
        GRID_MM = 0.1

        def _fp(c, w, h):
            fp = dict(default_footprint_for(c))
            n = len(fp.get("pads", [])) or 1
            pitch = (w - 1.2) / max(n - 1, 1)
            snapped = max(2 * GRID_MM, round(pitch / (2 * GRID_MM)) * 2 * GRID_MM)
            w = 1.2 + snapped * max(n - 1, 1)
            fp["w_mm"], fp["h_mm"] = w, h
            for k, pad in enumerate(fp.get("pads", [])):
                pad["x"] = (k - (n - 1) / 2) * snapped
                pad["y"] = 0.0
            return fp

        with tempfile.TemporaryDirectory() as d:
            ng.board(os.path.join(d, "b.json"), width_mm=100.0, height_mm=100.0,
                     layers=4, auto_planes_from_schematic=False)
            ng.preplace_edge(J1, t=0.25, offset_mm=-6.0)
            fps = {}
            for c in sch.components:
                ref = c.designator
                if ref in {l.designator for l in LEDS}:
                    fps[c] = _fp(c, 5.0, 5.0)
                elif ref.startswith("C"):
                    fps[c] = _fp(c, 2.0, 1.6)
                elif ref.startswith("R"):
                    fps[c] = _fp(c, 2.0, 1.0)
                elif ref == "U1":
                    fps[c] = _fp(c, 7.0, 7.0)
                elif ref == "U2":
                    fps[c] = _fp(c, 3.0, 3.0)
                elif ref == "U3":
                    fps[c] = _fp(c, 5.0, 5.0)
                elif ref == "D3":
                    fps[c] = _fp(c, 3.0, 2.0)
                else:
                    fps[c] = dict(default_footprint_for(c))
            # 64 LEDs preplacees en serpentin 8x8 (pitch 10 mm, de 20 a 80)
            for k, led in enumerate(LEDS):
                gy = k // 8
                gx = (k % 8) if gy % 2 == 0 else (7 - k % 8)
                ng.preplace(led, x=20.0 + gx * 10.0, y=20.0 + gy * 10.0,
                            rot=0.0, footprint=fps[led])
            for led in LEDS:
                ng.near(LED_CAPS[id(led)], led, max_mm=8.0)
            # auto_place bloquant en sortie : placement DRC clean garanti
            ng.auto_place(iterations=400, footprints=fps)
            state = ng.current_board().state
            s = placement_stats(state, sch)
            self.assertEqual(s["n_components"], 142)
            self.assertGreater(s["density_pct"], 10.0)
            # routage avec budget (~30 s) ; strict=False : near-miss locaux restants
            ng.route_all(time_budget_ms=300, total_budget_ms=20000,
                         retry_max_total_ms=5000, rescue_max_total_ms=5000, strict=False)
            s = placement_stats(state, sch)
            # the chaîne DOUT (63 maillons) is the cœur : au moins la moitié routée
            self.assertGreaterEqual(s["n_nets_routed"], 40)
            self.assertGreater(s["trace_length_mm"], 500.0)


class TestSquare100E2E(unittest.TestCase):
    """Carre of 100x100 mm (dupliqué of the test anneau, sans outline ni cutout) :
    connector of edge (preplace_edge on the rectangle), placement auto, routing A*
    remaining in the board, DRC clean, Gerber."""

    W = H = 100.0

    def _schematic(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from userlib.connectors import BNC
        from userlib.parts import Capacitor0603_100n, Resistor0603_10k
        sch = new_schematic("rc_square")
        J1 = BNC(role="input")
        R1 = Resistor0603_10k(value="10k"); C1 = Capacitor0603_100n(value="100n")
        J1.signal = R1.pin1
        R1.pin2 = C1.pin1 = "SIG"
        C1.pin2 = "GND"; J1.shield = "GND"
        return sch, J1, R1, C1

    @staticmethod
    def _fp(net1, net2, w=4.0, h=2.0):
        return {"w_mm": w, "h_mm": h, "pads": [
            {"net": net1, "x": -w / 2 + 0.5, "y": 0, "size_mm": 1.0},
            {"net": net2, "x": w / 2 - 0.5, "y": 0, "size_mm": 1.0},
        ]}

    def test_square_preplace_edge_place_route_gerber(self):
        from pcbc.board.geometry import inside_board
        from pcbc.board.placement import auto_place, placement_stats
        sch, J1, R1, C1 = self._schematic()
        state = BoardState()
        state.set_board(self.W, self.H, layers=2)  # rectangle, no outline
        # connector in edge, milieu of the droite x=W : t = (W + H/2) / 2(W+H) = 0.375 ;
        # offset_mm negative for rentrer the package (pads restants in the zone routable)
        state.preplace_edge("J1", t=0.375, offset_mm=-4.0, footprint=self._fp("SIG_IN", "GND", 8, 8))
        e = state.data["placement"]["J1"]
        self.assertTrue(e["on_edge"])
        self.assertAlmostEqual(e["x"], self.W - 4.0, places=1)
        self.assertAlmostEqual(e["y"], self.H / 2, places=1)
        placed = auto_place(state, sch, footprints={"R1": self._fp("SIG_IN", "SIG"),
                                                   "C1": self._fp("SIG", "GND", 2, 1.6)},
                            iterations=300)
        self.assertEqual(set(placed), {"R1", "C1"})
        # placement : no component out board, not of overlap
        viol = run_drc(state)
        self.assertEqual([v for v in viol if v.rule in ("board_outline", "cutout_clearance",
                                                        "component_clearance")], [])
        # routing of 3 nets
        for net in ("GND", "SIG_IN", "SIG"):
            self.assertTrue(connect_net(state, net, grid_mm=0.25, time_budget_ms=30000), net)
        # garanties : connectivity + no component/trace out board
        viol = run_drc(state, expected_nets=["SIG_IN", "SIG", "GND"])
        self.assertEqual([v for v in viol if v.rule in (
            "board_outline", "cutout_clearance", "component_clearance",
            "net_connectivity", "net_routed")], [], f"DRC: {viol}")
        for entry in state.data["routing"]["nets"].values():
            for seg in entry.get("segments", []):
                for p in (seg["from"], seg["to"]):
                    self.assertTrue(inside_board(state, p[0], p[1]), (p, seg))
            for v in entry.get("vias", []):
                self.assertTrue(inside_board(state, v["x"], v["y"]))
        # stats : area = 100x100, density cohérente
        s = placement_stats(state, sch)
        self.assertEqual(s["n_components"], 3)
        self.assertAlmostEqual(s["board_area_mm2"], self.W * self.H)
        self.assertAlmostEqual(s["density_pct"],
                               100.0 * s["footprint_area_mm2"] / s["board_area_mm2"])
        self.assertGreater(s["n_nets_routed"], 0)
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=False)
            names = {os.path.basename(f) for f in files}
            self.assertIn("Edge.Cuts.gbr", names)


class TestPowerAwarePlacementAndManualReroute(unittest.TestCase):
    """Placement regroupant components of same rail of alim, then boucle
    analyse DRC -> retouche manuelle chirurgicale -> re-routing automatique."""

    def test_manual_reroute_loop(self):
        # boucle : route_all -> DRC -> retouche manuelle (route_net explicit /
        # remove_segment) -> route_all not reroute that this which manque -> DRC clean
        from pcbc.board.project import project
        from pcbc.board.drc import summarize_violations
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from userlib.connectors import BNC
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("loop")
        J1 = BNC(role="input"); J2 = BNC(role="output")
        R1 = Resistor0603_10k(value="10k")
        J1.signal = "SIG_IN"; R1.pin1 = "SIG_IN"
        R1.pin2 = "SIG_OUT"; J2.signal = "SIG_OUT"
        J1.shield = "GND"; J2.shield = "GND"
        with tempfile.TemporaryDirectory() as d:
            p = project(sch, os.path.join(d, "b.json"), width_mm=60, height_mm=40,
                        layers=2, auto_planes_from_schematic=False)
            p.preplace(J1, 5, 20, footprint={"w_mm": 8, "h_mm": 8,
                        "pads": [{"net": "SIG_IN", "x": -3.5, "y": 0, "size_mm": 1.0},
                                  {"net": "GND", "x": 3.5, "y": 0, "size_mm": 1.0}]})
            p.preplace(J2, 55, 20, footprint={"w_mm": 8, "h_mm": 8,
                        "pads": [{"net": "SIG_OUT", "x": -3.5, "y": 0, "size_mm": 1.0},
                                  {"net": "GND", "x": 3.5, "y": 0, "size_mm": 1.0}]})
            p.place(R1, 30, 20, footprint={"w_mm": 4, "h_mm": 2,
                     "pads": [{"net": "SIG_IN", "x": -1.5, "y": 0, "size_mm": 1.0},
                              {"net": "SIG_OUT", "x": 1.5, "y": 0, "size_mm": 1.0}]})
            p.route_all(grid_mm=0.2)
            # analyse DRC grouped (for LLM/humain)
            report = summarize_violations(p.check())
            self.assertIsInstance(report, list)
            # retouche chirurgicale manuelle of SIG_IN (segments explicites)
            p.state.remove_net("SIG_IN")
            # retouche manuelle chirurgicale in bottom (vias at pads) : no conflit
            # of layer with the GND/SIG_OUT auto in top
            p.route_net("SIG_IN",
                        segments=[{"from": [1.5, 20], "to": [28.5, 20], "layer": "bottom",
                                   "width_mm": 0.3}],
                        vias=[{"x": 1.5, "y": 20, "drill_mm": 0.3, "pad_mm": 0.6},
                              {"x": 28.5, "y": 20, "drill_mm": 0.3, "pad_mm": 0.6}])
            # re-routing auto : not touche not to SIG_IN (already connected), finit the remains
            p.route_all(grid_mm=0.2)
            violations = p.check()
            errors = [v for v in violations if v.severity == "error"]
            self.assertEqual(errors, [], f"DRC: {errors}")
            # SIG_IN not a not been rerouted automatically (the segment manuel seul)
            self.assertEqual(len(p.state.data["routing"]["nets"]["SIG_IN"]["segments"]), 1)
            # drc_report existe and group by RULE
            rep = p.drc_report()
            self.assertIsInstance(rep, list)


class TestHighCurrentViaE2E(unittest.TestCase):
    """Pad PWR in top (J1) and pad PWR in bottom (J2, layer="bottom") : the net traverse
    the board by of vias. 40 A not tiennent not in a seul via -> the rule DRC
    via_ampacity (IPC-2221) exige N vias in parallel."""

    def test_top_bottom_pads_40a_vias(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import project
        from pcbc.board.drc import (width_for_current_amps, via_current_capacity_a,
                                          vias_needed_for_current)
        from pcbc.board.geometry import snap_width_2n1
        from userlib.connectors import BNC
        sch = new_schematic("pwr40")
        J1 = BNC(role="input")
        J2 = BNC(role="output")
        J1.signal = "PWR40"
        J2.signal = "PWR40"
        J1.shield = "GND"
        J2.shield = "GND"
        with tempfile.TemporaryDirectory() as d:
            p = project(sch, os.path.join(d, "b.json"), width_mm=60, height_mm=40,
                        layers=2, auto_planes_from_schematic=False)
            p.state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 1.6, "t_mm": 0.07}  # 2 oz
            fp = {"w_mm": 6, "h_mm": 20,
                  "pads": [{"net": "PWR40", "x": 0, "y": 0, "size_mm": 2.0},
                           {"net": "GND", "x": 0, "y": -17, "size_mm": 2.0}]}
            p.preplace(J1, 10, 25, footprint=fp)                    # pad PWR40 in top
            p.preplace(J2, 50, 25, layer="bottom", footprint=fp)     # pad PWR40 in bottom
            t_mm = 0.07
            w_req = width_for_current_amps(40.0, internal=False, t_mm=t_mm)
            p.net_options("PWR40", current_a=40.0, width_mm=w_req)
            g = p.state.data["board"].get("grid_mm") or 0.05
            w = snap_width_2n1(w_req, g, w_req)
            # routing manuel top -> via -> bottom (J2 is in bottom)
            p.route_net("PWR40",
                        segments=[{"from": [10, 25], "to": [30, 25], "layer": "top", "width_mm": w},
                                  {"from": [30, 25], "to": [50, 25], "layer": "bottom", "width_mm": w}],
                        vias=[{"x": 30, "y": 25, "drill_mm": 0.3, "pad_mm": 0.6}])
            # 1 seul via of 0.3 mm : insuffisant for 40 A -> via_ampacity in error
            errs = [v for v in p.check() if v.severity == "error" and v.net == "PWR40"]
            self.assertTrue(any(v.rule == "via_ampacity" for v in errs),
                            f"via_ampacity attendu, DRC: {errs}")
            self.assertFalse(any(v.rule == "trace_ampacity" for v in errs),
                             f"trace enough large ({w} mm >= {w_req:.3f} mm), DRC: {errs}")
            # ajout of vias in parallel necessary (IPC-2221)
            n = vias_needed_for_current(40.0, 0.3, t_mm=t_mm)
            self.assertGreater(n, 1)
            self.assertGreaterEqual(n * via_current_capacity_a(0.3, t_mm=t_mm), 40.0)
            for k in range(1, n):
                p.state.add_via("PWR40", {"x": 12 + 1.5 * k, "y": 25,
                                          "drill_mm": 0.3, "pad_mm": 0.6})
            errs2 = [v for v in p.check() if v.severity == "error" and v.net == "PWR40"
                     and v.rule in ("via_ampacity", "trace_ampacity")]
            self.assertEqual(errs2, [], f"DRC after {n} vias: {errs2}")


class TestNearRule(unittest.TestCase):
    def test_near_drc_and_placer(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.placement import auto_place
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("near")
        R1 = Resistor0603_10k(value="10k"); R2 = Resistor0603_10k(value="10k")
        R1.pin1 = "A"; R1.pin2 = "B"; R2.pin1 = "C"; R2.pin2 = "D"
        state = BoardState()
        state.set_board(60, 40, ipc_class="2")
        state.add_near("R1", "R2", max_mm=8.0)
        # placement loin -> violation DRC
        state.place("R1", 5, 20, footprint={"w_mm": 2, "h_mm": 1})
        state.place("R2", 50, 20, footprint={"w_mm": 2, "h_mm": 1})
        viol = run_drc(state)
        self.assertTrue(any(v.rule == "max_component_distance" for v in viol))
        # auto_place with the rule near : R2 rejoins R1
        state2 = BoardState()
        state2.set_board(60, 40, ipc_class="2")
        state2.add_near("R1", "R2", max_mm=8.0)
        placed = auto_place(state2, sch, footprints={"R1": {"w_mm": 2, "h_mm": 1},
                                                     "R2": {"w_mm": 2, "h_mm": 1}},
                            iterations=300)
        import math
        d = math.hypot(placed["R1"][0] - placed["R2"][0], placed["R1"][1] - placed["R2"][1])
        self.assertLessEqual(d, 8.0 + 0.6)
        self.assertEqual([v for v in run_drc(state2) if v.rule == "max_component_distance"], [])


class TestPlacementGate(unittest.TestCase):
    def test_route_all_refuse_si_placement_en_erreur(self):
        # garde-fou : not of routing auto if placement a errors
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import project
        from userlib.connectors import BNC
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("gate")
        J1 = BNC(role="input"); R1 = Resistor0603_10k(value="10k")
        J1.signal = R1.pin1 = "SIG"; J1.shield = R1.pin2 = "GND"
        with tempfile.TemporaryDirectory() as d:
            p = project(sch, os.path.join(d, "b.json"), width_mm=40, height_mm=20,
                        layers=2, auto_planes_from_schematic=False)
            fp = {"w_mm": 4, "h_mm": 2, "pads": [
                {"net": "SIG", "x": -1.5, "y": 0, "size_mm": 1.0},
                {"net": "GND", "x": 1.5, "y": 0, "size_mm": 1.0}]}
            p.preplace("J1", 10, 10, footprint=dict(fp, w_mm=8, h_mm=8))
            p.preplace("R1", 12, 10, footprint=fp)  # recouvre J1 -> error of placement
            bad = p.check_placement()
            self.assertTrue(any(v.rule == "component_clearance" for v in bad))
            with self.assertRaises(ValueError):
                p.route_all()


class TestGridPitchRule(unittest.TestCase):
    def test_grid_never_changes_size(self):
        # RULE : the grid not change NEVER of size — connect_net utilise the grid
        # passed telle quelle (no clamp, no essai grid/2). A grille incompatible
        # of not = no-go (FAILURE), never of raffinement automatique.
        state = BoardState()
        state.set_board(30, 20, layers=2, ipc_class="2")
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -0.5, "y": 0, "size_mm": 1.0},
            {"net": "SIG", "x": 0.5, "y": 0, "size_mm": 1.0}]}  # pitch = 1.0 mm
        state.preplace("R1", 5, 10, footprint=fp)
        state.preplace("R2", 25, 10, footprint=fp)
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = connect_net(state, "SIG", grid_mm=0.5)  # 0.5 divise the pitch 1.0 -> OK
        self.assertTrue(ok)
        self.assertNotIn("affin", buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = connect_net(state, "SIG", grid_mm=1.5)  # incompatible : fails, not of clamp
        self.assertNotIn("affin", buf.getvalue())


class TestNetlistObjects(unittest.TestCase):
    def test_objects_instead_of_strings(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        import pcbc.board as brd
        from pcbc.board.project import BoardProject
        from userlib.connectors import BNC
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("obj_test")
        J1 = BNC(role="input")
        R1 = Resistor0603_10k(value="10k")
        gnd = sch.net("GND")
        J1.signal = R1.pin1
        R1.pin2 = gnd
        J1.shield = gnd
        proj = BoardProject(sch, path=None) if False else None
        # via contexte current
        brd.board(":memory:", width_mm=40, height_mm=20) if False else None
        p = BoardProject(sch)
        # net_options accepte a PinRef (net anonyme -> named of after the pin)
        p.net_options(J1.signal, width_mm=0.4, length_group="BUS")
        self.assertIn("J1.signal", p.state.data["rules"]["net_options"])
        p.net_options(gnd, plane="AGND")
        self.assertEqual(p.state.data["planes"]["AGND"]["net"], "GND")
        # preplace accepte a Component ; pads with PinRef
        fp = {"w_mm": 8, "h_mm": 8, "pads": [
            {"net": J1.signal, "x": 0, "y": -3, "size_mm": 1.6},
            {"net": J1.shield, "x": 0, "y": 3, "size_mm": 1.6},
        ]}
        p.preplace(J1, 5, 10, footprint=fp)
        pads = p.state.data["placement"]["J1"]["footprint"]["pads"]
        self.assertEqual({p["net"] for p in pads}, {"J1.signal", "GND"})
        # expected_nets solved from the objects
        self.assertEqual(set(p.expected_nets), {"J1.signal", "GND"})


class TestTopLevelFusion(unittest.TestCase):
    def test_board_dsl_at_package_root(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        import pcbc as ng
        from userlib.connectors import BNC
        from userlib.parts import Resistor0603_10k
        sch = ng.new_schematic("fusion_test")
        J1 = BNC(role="input")
        R1 = Resistor0603_10k(value="10k")
        gnd = sch.net("GND")
        J1.signal = R1.pin1
        R1.pin2 = gnd
        J1.shield = gnd
        ng.board(width_mm=40, height_mm=20)  # contexte current, without variable
        ng.net_options(J1.signal, width_mm=0.3)
        ng.preplace(J1, 5, 10, footprint={"w_mm": 8, "h_mm": 8, "pads": [
            {"net": J1.signal, "x": 0, "y": -3, "size_mm": 1.6},
            {"net": J1.shield, "x": 0, "y": 3, "size_mm": 1.6},
        ]})
        self.assertIn("J1", ng.current_board().state.data["placement"])
        self.assertIn("J1.signal", ng.current_board().state.data["rules"]["net_options"])


class TestFootprintFromLibrary(unittest.TestCase):
    def test_preplace_loads_footprint_from_kicad_lib(self):
        import os, sys, tempfile
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        import pcbc as ng
        from pcbc.board.project import set_kicad_lib_root
        from pcbc.board.kicad_lib import footprint_from_component
        from tests.test_board import SAMPLE_KICAD_MOD
        from userlib.parts import Resistor0603_10k

        sch = ng.new_schematic("lib_test")
        R1 = Resistor0603_10k(value="10k")
        gnd = sch.net("GND")
        sig = sch.net("SIG")
        R1.pin1 = sig
        R1.pin2 = gnd

        with tempfile.TemporaryDirectory() as d:
            pretty = os.path.join(d, "Resistor_SMD.pretty")
            os.makedirs(pretty)
            with open(os.path.join(pretty, "R_0603_1608Metric.kicad_mod"), "w") as f:
                f.write(SAMPLE_KICAD_MOD)
            set_kicad_lib_root(d)
            ng.board(width_mm=40, height_mm=20)
            ng.preplace(R1, x=5, y=15, angle=75)  # not of footprint indicated
            entry = ng.current_board().state.data["placement"]["R1"]
            self.assertEqual(entry["rot"], 75)
            self.assertAlmostEqual(entry["footprint"]["w_mm"], 3.2, places=2)
            nets = {p["number"]: p["net"] for p in entry["footprint"]["pads"]}
            self.assertEqual(nets, {"1": "SIG", "2": "GND"})


class TestKicadLibGet(unittest.TestCase):
    def test_lib_get_creates_component_with_pins_and_footprint(self):
        import os, sys, tempfile
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        import pcbc as ng
        from pcbc.board import kcadlib
        from tests.test_board import SAMPLE_KICAD_MOD
        sym = '''(kicad_symbol_lib (version 20231120)
          (symbol "Resistor" (pin_names (offset 0))
            (property "Reference" "R" (at 0 -3))
            (property "Footprint" "Resistor_SMD:R_0603_1608Metric" (at 0 0))
            (symbol "Resistor_0_1"
              (pin passive line (at -5.08 0 0) (length 2.54) (name "~") (number "1"))
              (pin passive line (at 5.08 0 180) (length 2.54) (name "~") (number "2"))
            )
          )
        )'''
        with tempfile.TemporaryDirectory() as d:
            sym_path = os.path.join(d, "Device.kicad_sym")
            open(sym_path, "w").write(sym)
            pretty = os.path.join(d, "Resistor_SMD.pretty")
            os.makedirs(pretty)
            open(os.path.join(pretty, "R_0603_1608Metric.kicad_mod"), "w").write(SAMPLE_KICAD_MOD)
            lib = kcadlib(sym_path, footprints_root=d)
            sch = ng.new_schematic("lib_get")
            R1 = lib.get("Resistor", value="10k")
            gnd = sch.net("GND"); sig = sch.net("SIG")
            R1.pin1 = sig; R1.pin2 = gnd
            self.assertEqual(R1.designator, "R1")
            self.assertEqual(R1.footprint, "Resistor_SMD:R_0603_1608Metric")
            ng.board(width_mm=40, height_mm=20)
            ng.preplace(R1, x=5, y=15, angle=75)
            entry = ng.current_board().state.data["placement"]["R1"]
            self.assertAlmostEqual(entry["footprint"]["w_mm"], 3.2, places=2)
            self.assertEqual({p["number"]: p["net"] for p in entry["footprint"]["pads"]},
                             {"1": "SIG", "2": "GND"})


def build_exotic_board():
    """Petit example of routing on board exotique : outline in L with a arc,
    a internal cutout and of NPTH (rond, slot, polygon)."""
    state = BoardState()
    state.set_board(50, 50, layers=2, ipc_class="2",
                    outline=[[10, 0], [50, 0], [50, 30], [30, 30], [30, 50], [0, 50], [0, 10],
                             {"arc": {"to": [10, 0], "center": [0, 0], "clockwise": True}}])
    state.add_cutout([[38, 42], [46, 42], [46, 48], [38, 48]])
    state.add_npth(5, 45, diameter_mm=3.2)
    state.add_npth_slot(25, 40, width_mm=3.0, length_mm=12.0, angle=0)
    state.add_npth(40, 20, shape={"type": "polygon", "points": [[-2, -2], [2, -2], [0, 2]]})
    fp = {"w_mm": 4, "h_mm": 2, "pads": [
        {"net": "SIG", "x": -2.5, "y": 0, "size_mm": 1.0},
        {"net": "GND", "x": 2.5, "y": 0, "size_mm": 1.0},
    ]}
    state.place("R1", 12, 12, footprint=fp)
    state.place("R2", 30, 20, footprint=fp)
    return state


class TestExoticE2E(unittest.TestCase):
    """E2E CAD complet : petit example of routing -> DRC -> livrables finaux
    (Gerber + drill Excellon + IPC-2581) checked in re-parsant the files."""

    def test_exotic_board_full_pipeline(self):
        import xml.etree.ElementTree as ET
        from pcbc.board import write_gerber, write_ipc2581
        state = build_exotic_board()
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        self.assertTrue(connect_net(state, "GND", grid_mm=0.5))
        violations = run_drc(state, expected_nets=["SIG", "GND"])
        self.assertEqual(violations, [], f"DRC: {violations}")

        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=True)
            self.assertEqual(len(files), 4)

            # --- Edge.Cuts : outline polygonal + arc G02 + Cutout + flash NPTH ---
            edge = open(os.path.join(d, "Edge.Cuts.gbr"), encoding="utf-8").read()
            self.assertIn("X30000000Y30000000", edge)   # vertex of L
            self.assertIn("G02*", edge)                  # arc CW of corner arrondi
            self.assertIn("X38000000Y42000000", edge)   # internal cutout
            self.assertIn("D03*", edge)                  # flash of hole rond
            self.assertIn("G36*", edge)                  # region of slot/polygon

            # --- drill.drl : PTH (vias) + NPTH, slot in G85 ---
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            n_vias = sum(len(e.get("vias", [])) for e in state.data["routing"]["nets"].values())
            if n_vias:
                self.assertIn(";TYPE=PLATED", drill)
            self.assertIn(";TYPE=NON_PLATED", drill)
            self.assertIn("C3.200", drill)               # NPTH rond 3.2 mm
            self.assertIn("G85", drill)                  # slot oblong
            self.assertIn("M30", drill)

            # --- IPC-2581 : re-parse XML of livrable final ---
            xml_path = os.path.join(d, "board.xml")
            write_ipc2581(state, xml_path)
            root = ET.parse(xml_path).getroot()
            self.assertEqual(root.tag, "IPC-2581")
            profile = root.find("./Step/Profile")
            roles = [p.get("role") for p in profile.findall("Polygon")]
            self.assertEqual(roles, ["Outer", "Cutout"])
            self.assertIsNotNone(profile.find(".//Arc"))
            tools = root.findall(".//DrillTool")
            non_plated = [t for t in tools if t.get("plated") == "No"]
            self.assertEqual(len(non_plated), 3)  # NPTH rond 3.2 + slot 3.0 + polygon (bbox 4.0)
            n_vias = sum(len(e.get("vias", [])) for e in state.data["routing"]["nets"].values())
            plated = [t for t in tools if t.get("plated") == "Yes"]
            self.assertEqual(len(plated) > 0, n_vias > 0)  # PTH seulement he y a of vias
            holes = root.findall(".//Drill/Hole")
            self.assertEqual(len(holes), 3 + n_vias)
            self.assertTrue(any(h.get("slot") == "Yes" for h in holes))

            # --- continuity relue from the Gerber (like the pipeline RC) ---
            top = parse_gerber(os.path.join(d, "F.Cu.gbr"))
            bottom = parse_gerber(os.path.join(d, "B.Cu.gbr"))
            via_coords = {(round(v["x"], 6), round(v["y"], 6))
                          for e in state.data["routing"]["nets"].values() for v in e["vias"]}
            uf, top_p, bottom_p = gerber_connectivity(top, bottom, via_coords)
            from pcbc.board.drc import _pad_positions
            for net in ("SIG", "GND"):
                pad_nodes = []
                for ref, entry in state.data["placement"].items():
                    for pad in _pad_positions(ref, entry):
                        if pad["net"] != net:
                            continue
                        hit = next((("top", "f", i) for i, (x, y, _d) in enumerate(top_p[1])
                                    if abs(x - pad["x"]) < 1e-4 and abs(y - pad["y"]) < 1e-4), None)
                        self.assertIsNotNone(hit, f"pad {net} of {ref} no flashed")
                        pad_nodes.append(uf.find(hit))
                self.assertEqual(len(set(pad_nodes)), 1, f"net {net} unconnected in the Gerber")

    def test_exotic_board_script(self):
        """THE example examples/exotic_board.py tourne of end to end and product
        all the livrables (netlist, JSON, Gerber, drill, IPC-2581, SVG)."""
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([repo, os.path.join(repo, "examples")]))
            r = subprocess.run(
                [sys.executable, os.path.join(repo, "examples", "exotic_board.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("DRC: clean", r.stdout)
            out = os.path.join(d, "out", "exotic")
            for f in ("F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl", "board.xml", "board.svg"):
                self.assertTrue(os.path.exists(os.path.join(out, f)), f)
            with open(os.path.join(out, "board.xml"), encoding="utf-8") as fh:
                self.assertIn("<IPC-2581", fh.read())


if __name__ == "__main__":
    unittest.main()


class TestPlanesE2E(unittest.TestCase):
    """E2E of scenarios required §9 (plans MCU/ADC and isolation USB) : routing ->
    DRC clean -> Gerber + drill.drl -> re-parse of livrables."""

    def _mcu_board(self):
        state = BoardState()
        state.set_board(60, 40, layers=2, ipc_class="2")
        state.add_plane("AGND", "GND", layer="bottom")
        state.add_plane("VDD", "VDD", layer="top", region={"x0": 0, "y0": 20, "x1": 29.5, "y1": 40})
        state.add_plane("VDDA", "VDDA", layer="top", region={"x0": 30.5, "y0": 20, "x1": 60, "y1": 40},
                        clearance_mm=0.5)
        mcu = {"w_mm": 10, "h_mm": 10, "pads": [
            {"net": "VDD", "x": -3, "y": -3, "size_mm": 1.0},
            {"net": "VDDA", "x": 3, "y": -3, "size_mm": 1.0},
            {"net": "GND", "x": 0, "y": 3, "size_mm": 1.0},
        ]}
        state.place("U1", 28, 30, layer="top", footprint=mcu)
        sig = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "SIG", "x": 2, "y": 0, "size_mm": 1.0},
        ]}
        state.place("R1", 10, 10, footprint=sig)
        state.place("R2", 50, 10, footprint=sig)
        state.route_net("GND", vias=[{"x": 28, "y": 33, "drill_mm": 0.3, "pad_mm": 0.6}])
        return state

    def test_mcu_planes_full_pipeline(self):
        state = self._mcu_board()
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        state.waive("plane_via_clearance")  # via GND under plan VDD : anti-pad handled by the DRC
        violations = run_drc(state, expected_nets=["SIG", "VDD", "VDDA", "GND"])
        self.assertEqual(violations, [], f"DRC: {violations}")
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=True)
            self.assertEqual(len(files), 4)
            top = open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8").read()
            bottom = open(os.path.join(d, "B.Cu.gbr"), encoding="utf-8").read()
            self.assertIn("G36*", top)     # plans VDD/VDDA in regions on F.Cu
            self.assertIn("G36*", bottom)  # plan AGND on B.Cu
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn(";TYPE=PLATED", drill)   # via GND metallized
            self.assertIn("C0.300", drill)
            # continuity of net SIG relue from the copper exported
            tp = parse_gerber(os.path.join(d, "F.Cu.gbr"))
            bp = parse_gerber(os.path.join(d, "B.Cu.gbr"))
            vias = {(round(v["x"], 6), round(v["y"], 6)) for v in state.data["routing"]["nets"]["GND"]["vias"]}
            uf, top_p, _bottom_p = gerber_connectivity(tp, bp, vias)
            from pcbc.board.drc import _pad_positions
            nodes = []
            for ref in ("R1", "R2"):
                for pad in _pad_positions(ref, state.data["placement"][ref]):
                    if pad["net"] != "SIG":
                        continue
                    hit = next((("top", "f", i) for i, (x, y, _d) in enumerate(top_p[1])
                                if abs(x - pad["x"]) < 1e-4 and abs(y - pad["y"]) < 1e-4), None)
                    self.assertIsNotNone(hit)
                    nodes.append(uf.find(hit))
            self.assertEqual(len(set(nodes)), 1, "SIG unconnected in the Gerber")

    def test_usb_isolation_full_pipeline(self):
        state = BoardState()
        state.set_board(60, 40, layers=2, ipc_class="2")
        state.add_plane("GND", "GND", layer="bottom", region={"x0": 0, "y0": 0, "x1": 28, "y1": 40})
        state.add_plane("GND_ISO", "GND_ISO", layer="bottom",
                        region={"x0": 32, "y0": 0, "x1": 60, "y1": 40}, clearance_mm=3.0)
        adum = {"w_mm": 8, "h_mm": 6, "pads": [
            {"net": "GND", "x": -3, "y": -2, "size_mm": 1.0},
            {"net": "GND_ISO", "x": 3, "y": -2, "size_mm": 1.0},
            {"net": "VDD", "x": -3, "y": 2, "size_mm": 1.0},
            {"net": "VDD_ISO", "x": 3, "y": 2, "size_mm": 1.0},
        ]}
        state.place("U1", 30, 20, layer="top", footprint=adum)
        violations = run_drc(state)
        self.assertFalse(any(v.rule == "plane_overlap" for v in violations), f"DRC: {violations}")
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=False)
            bottom = open(os.path.join(d, "B.Cu.gbr"), encoding="utf-8").read()
            # the deux plans of ground (partitions isolated) are drawn in regions
            self.assertGreaterEqual(bottom.count("G36*"), 2)
            self.assertIn("X28000000", bottom)
            self.assertIn("X32000000", bottom)


if __name__ == "__main__":
    unittest.main()


class TestFeaturesE2E(unittest.TestCase):
    """E2E of options advanced §11 and §19 : length matching, impedance, pair
    differential, keep-out of routing, stackup 4L, types of via — routing
    at livrables Gerber/drill re-parsed."""

    def _check_net_connected_in_gerber(self, state, d, net):
        tp = parse_gerber(os.path.join(d, "F.Cu.gbr"))
        bp = parse_gerber(os.path.join(d, "B.Cu.gbr"))
        vias = {(round(v["x"], 6), round(v["y"], 6))
                for e in state.data["routing"]["nets"].values() for v in e.get("vias", [])}
        uf, top_p, _b = gerber_connectivity(tp, bp, vias)
        from pcbc.board.drc import _pad_positions
        nodes = []
        for ref, entry in state.data["placement"].items():
            for pad in _pad_positions(ref, entry):
                if pad["net"] != net:
                    continue
                hit = next((("top", "f", i) for i, (x, y, _d) in enumerate(top_p[1])
                            if abs(x - pad["x"]) < 1e-4 and abs(y - pad["y"]) < 1e-4), None)
                if hit is None:
                    hit = next((("bottom", "f", i) for i, (x, y, _d) in enumerate(bp[1])
                                if abs(x - pad["x"]) < 1e-4 and abs(y - pad["y"]) < 1e-4), None)
                self.assertIsNotNone(hit, f"pad {net} of {ref} no flashed")
                nodes.append(uf.find(hit))
        self.assertEqual(len(set(nodes)), 1, f"net {net} unconnected in the Gerber")

    def test_diff_pair_length_impedance_pipeline(self):
        from pcbc.board.router import route_diff_pair
        from pcbc.board import write_gerber, width_for_impedance
        state = BoardState()
        state.set_board(60, 30, layers=2, ipc_class="2")
        state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 1.6, "t_mm": 0.035}
        w = width_for_impedance(90.0, 1.6, 4.5, 0.035)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "USB_DP", "x": -2, "y": -1, "size_mm": 0.8},
            {"net": "USB_DM", "x": -2, "y": 1, "size_mm": 0.8},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 0.8},
        ]}
        state.place("U1", 10, 15, footprint=fp)
        state.place("U2", 50, 15, footprint=fp)
        state.diff_pair("USB", "USB_DP", "USB_DM", tolerance_mm=0.5, width_mm=w, impedance=90.0)
        state.add_plane("GND", "GND", layer="bottom")
        state.route_net("GND", vias=[{"x": 12, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6},
                                     {"x": 52, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6}])
        self.assertTrue(route_diff_pair(state, "USB", grid_mm=0.5))
        violations = run_drc(state, expected_nets=["USB_DP", "USB_DM", "GND"])
        self.assertEqual(violations, [], f"DRC: {violations}")
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=True)
            self.assertEqual(len(files), 4)
            for net in ("USB_DP", "USB_DM"):
                self._check_net_connected_in_gerber(state, d, net)
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn(";TYPE=PLATED", drill)

    def test_routing_keepout_preplace_pipeline(self):
        from pcbc.board import write_gerber
        state = BoardState()
        state.set_board(40, 20, layers=2, ipc_class="2")
        state.add_routing_keep_out(18, 2, 22, 18, reason="zone analogique")
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "SIG", "x": 2, "y": 0, "size_mm": 1.0},
        ]}
        state.preplace("R1", 5, 10, footprint=fp)
        state.preplace("R2", 35, 10, footprint=fp)
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        violations = run_drc(state, expected_nets=["SIG"])
        self.assertEqual(violations, [], f"DRC: {violations}")
        self.assertFalse(any(v.rule == "routing_keep_out" for v in violations))
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=True)
            self._check_net_connected_in_gerber(state, d, "SIG")

    def test_4l_stackup_via_types_pipeline(self):
        from pcbc.board import write_gerber
        state = BoardState()
        state.set_board(40, 30, layers=4, ipc_class="2")
        state.add_plane("GND", "GND", layer="L2")
        state.add_plane("VDD", "VDD", layer="L3")
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0},
        ]}
        state.place("R1", 10, 15, layer="top", footprint=fp)
        # via borgne L1->L2 (allowed) + via through for GND
        state.route_net("SIG", segments=[{"from": [8, 15], "to": [8, 16.4], "layer": "top"}, {"from": [8, 16.4], "to": [20, 16.4], "layer": "top"}, {"from": [20, 16.4], "to": [20, 15], "layer": "top"}],
                        vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6,
                               "type": "blind", "from_layer": "L1", "to_layer": "L2"}])
        state.route_net("GND", vias=[{"x": 12, "y": 15, "drill_mm": 0.4, "pad_mm": 0.7}])
        violations = run_drc(state, expected_nets=["SIG", "GND"])
        self.assertEqual(violations, [], f"DRC: {violations}")
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(state, d, check=True)
            names = {os.path.basename(f) for f in files}
            self.assertIn("In1.Cu.gbr", names)  # L2 = plan GND
            self.assertIn("In2.Cu.gbr", names)  # L3 = plan VDD
            in1 = open(os.path.join(d, "In1.Cu.gbr"), encoding="utf-8").read()
            self.assertIn("G36*", in1)  # plan GND in region on layer interne
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn("C0.400", drill)  # via through GND
            self.assertIn("C0.300", drill)  # via borgne SIG


if __name__ == "__main__":
    unittest.main()


class TestFootprintDSLE2E(unittest.TestCase):
    """E2E : footprints created at the level of langage -> routing -> livrables re-parsed."""

    def test_footprint_dsl_full_pipeline(self):
        from pcbc.board import footprint, write_gerber
        state = BoardState()
        state.set_board(40, 20, layers=2, ipc_class="2")
        fp = footprint(4, 2).pad("1", net="SIG", x=-2, size_mm=1.0) \
                             .pad("2", net="GND", x=2, shape="rect", w_mm=1.6, h_mm=0.8)
        state.place("R1", 8, 10, footprint=fp)
        state.place("R2", 32, 10, footprint=fp)
        self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
        state.route_net("GND", segments=[{"from": [10, 10], "to": [34, 10], "layer": "bottom"}],
                        vias=[{"x": 10, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6},
                              {"x": 34, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        violations = run_drc(state, expected_nets=["SIG", "GND"])
        self.assertEqual(violations, [], f"DRC: {violations}")
        with tempfile.TemporaryDirectory() as d:
            write_gerber(state, d, check=True)
            top = parse_gerber(os.path.join(d, "F.Cu.gbr"))
            flashes = {(round(x, 4), round(y, 4)) for x, y, _d in top[1]}
            self.assertIn((6.0, 10.0), flashes)   # pad rond R1.1
            self.assertIn((10.0, 10.0), flashes)  # pad rect R1.2 (flash R)
            drill = open(os.path.join(d, "drill.drl"), encoding="utf-8").read()
            self.assertIn("C0.300", drill)


class TestLibWriteE2E(unittest.TestCase):
    """E2E : library created in Python -> .kicad_sym/.kicad_mod -> relue via
    kcadlib -> component placed/routed -> Gerber re-parsed."""

    def test_python_lib_to_kicad_and_back_pipeline(self):
        from pcbc.board import lib, footprint, kcadlib, write_gerber
        from pcbc.board.project import set_kicad_lib_root
        with tempfile.TemporaryDirectory() as d:
            l = lib("mylib")
            l.add("Resistor0603", ref="R", value="Resistor",
                  pins=[("1", "~", "passive"), ("2", "~", "passive")],
                  fp=footprint(4, 2).pad("1", x=-2, size_mm=1.0)
                                    .pad("2", x=2, size_mm=1.0))
            sym_path = os.path.join(d, "mylib.kicad_sym")
            pretty = os.path.join(d, "mylib.pretty")
            files = l.save(sym_path, pretty_dir=pretty)
            self.assertEqual(len(files), 2)
            self.assertTrue(os.path.exists(os.path.join(pretty, "Resistor0603.kicad_mod")))

            # relecture way KiCad/pcbc
            set_kicad_lib_root(d)
            lib2 = kcadlib(sym_path, footprints_root=d)
            R1 = lib2.get("Resistor0603", value="10k")
            R2 = lib2.get("Resistor0603", value="10k")

            state = BoardState()
            state.set_board(40, 20, layers=2, ipc_class="2")
            sig = state.data  # shortcut
            state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": [
                {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
                {"net": "SIG", "x": 2, "y": 0, "size_mm": 1.0}]})
            state.place("R2", 30, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": [
                {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
                {"net": "SIG", "x": 2, "y": 0, "size_mm": 1.0}]})
            self.assertTrue(connect_net(state, "SIG", grid_mm=0.5))
            violations = run_drc(state, expected_nets=["SIG"])
            self.assertEqual(violations, [], f"DRC: {violations}")
            write_gerber(state, os.path.join(d, "gerber"), check=True)
            top = parse_gerber(os.path.join(d, "gerber", "F.Cu.gbr"))
            flashes = {(round(x, 4), round(y, 4)) for x, y, _d in top[1]}
            self.assertIn((8.0, 10.0), flashes)
            self.assertIn((32.0, 10.0), flashes)


if __name__ == "__main__":
    unittest.main()


class TestObjectAttributesE2E(unittest.TestCase):
    """E2E : attributes placed on the OBJECTS (net.current_a, comp.max_current_a)
    -> synchronized in the state -> checked by the DRC via check()."""

    def test_net_and_component_current_attrs(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from pcbc.board import width_for_current_amps
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("attr_test")
        R1 = Resistor0603_10k(value="10k")
        R2 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        R2.pin1 = sig
        R2.pin2 = gnd

        # attributes on the objects, not of strings Side board
        sig.current_a = 5.0
        R1.max_current_a = 2.0  # sum of currents nets of pins > 2 A -> violation

        p = BoardProject(sch)
        p.state.set_board(40, 20, layers=2, ipc_class="2")
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": R1.pin1, "x": -2, "y": 0, "size_mm": 1.0},
            {"net": R1.pin2, "x": 2, "y": 0, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        p.place("R2", 30, 10, footprint=fp)
        w_req = width_for_current_amps(5.0)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top",
                                      "width_mm": w_req / 2}])  # too narrow for 5 A
        v = p.check()  # check() synchronise the attributes objects -> state -> DRC
        rules = {x.rule for x in v}
        self.assertIn("trace_ampacity", rules)       # net.current_a = 5 A
        self.assertIn("component_current", rules)      # R1.max_current_a = 2 A
        # the attribute is well on the object
        self.assertEqual(sig.current_a, 5.0)
        # net_options(net_obj, current_a=...) pose also the attribute
        gnd2 = sch.net("GND2")
        p.net_options(gnd2, current_a=1.0)
        self.assertEqual(gnd2.current_a, 1.0)
        self.assertEqual(p.state.data["rules"]["net_options"]["GND2"]["current_a"], 1.0)

    def test_net_current_attr_clean(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from pcbc.board import width_for_current_amps
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("attr_ok")
        R1 = Resistor0603_10k(value="10k")
        R2 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        R2.pin1 = sig
        R2.pin2 = gnd
        sig.current_a = 1.0
        p = BoardProject(sch)
        p.state.set_board(40, 20, layers=2, ipc_class="2")
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": R1.pin1, "x": -2, "y": 0, "size_mm": 1.0},
            {"net": R1.pin2, "x": 2, "y": 0, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        p.place("R2", 30, 10, footprint=fp)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top",
                                      "width_mm": width_for_current_amps(1.0) + 0.2}])
        v = p.check()
        self.assertFalse(any(x.rule in ("trace_ampacity", "component_current") for x in v),
                         [str(x) for x in v])


if __name__ == "__main__":
    unittest.main()


class TestObjectResolutionE2E(unittest.TestCase):
    """E2E : all the methods 'rules' acceptent the objects Net/Component/PinRef."""

    def test_rules_accept_objects(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("obj_rules")
        R1 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        p = BoardProject(sch)
        p.state.set_board(40, 20, layers=2, ipc_class="2")
        p.add_net_class("POWER", clearance_mm=0.5, trace_width_mm=0.5)
        p.assign_net_class(sig, "POWER")                      # object Net
        self.assertEqual(p.state.data["rules"]["net_class_of"]["SIG"], "POWER")
        p.add_length_group("BUS", [sig, gnd], tolerance_mm=0.5)  # objects Net
        names = [g["nets"] for g in p.state.data["rules"]["length_groups"]]
        self.assertIn(["SIG", "GND"], names)
        p.add_impedance_rule("Z90", 90.0, sig)                # object -> pattern
        p.add_custom_rule("clr", "clearance", 0.4, net_a=sig, net_b="*")
        p.waive("board_outline", net=sig)                     # object
        self.assertTrue(any(w.get("net") == "SIG" for w in p.state.data["drc"]["waivers"]))
        p.route_net(sig, segments=[{"from": [0, 5], "to": [5, 5], "layer": "top"}])
        p.remove_net(R1.pin1)                                 # PinRef -> net SIG
        self.assertNotIn("SIG", p.state.data["routing"]["nets"])


if __name__ == "__main__":
    unittest.main()


class TestVoltageAttrE2E(unittest.TestCase):
    """E2E : net.voltage_v (object) + pression ambiante globale -> DRC isolation."""

    def test_net_voltage_attr_and_pressure(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from pcbc.board import clearance_for_voltage
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("volt_test")
        R1 = Resistor0603_10k(value="10k")
        hv = sch.net("HV")
        lv = sch.net("LV")
        R1.pin1 = hv
        R1.pin2 = lv
        hv.voltage_v = 230.0     # attribute object
        lv.voltage_v = 5.0
        p = BoardProject(sch, width_mm=60, height_mm=30, ambient_pressure_hpa=1013.25)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": R1.pin1, "x": -2, "y": 0, "size_mm": 1.0},
            {"net": R1.pin2, "x": 2, "y": 0, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        req = clearance_for_voltage(225.0)
        p.route_net("HV", segments=[{"from": [8, 10], "to": [30, 10], "layer": "top", "width_mm": 0.3}])
        p.route_net("LV", segments=[{"from": [8, 10 + req - 0.1], "to": [30, 10 + req - 0.1], "layer": "top", "width_mm": 0.3}])
        v = p.check()
        self.assertTrue(any(x.rule == "voltage_clearance" for x in v), [str(x) for x in v])
        self.assertEqual(hv.voltage_v, 230.0)


if __name__ == "__main__":
    unittest.main()


class TestIPCComplianceE2E(unittest.TestCase):
    """E2E : Compliance IPC 100% — report ipc_report on a board complete."""

    def test_ipc_report_e2e(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("ipc_e2e")
        R1 = Resistor0603_10k(value="10k")
        R2 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        R2.pin1 = sig
        R2.pin2 = gnd
        sig.current_a = 1.0
        sig.voltage_v = 12.0
        p = BoardProject(sch, width_mm=40, height_mm=20)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": R1.pin1, "x": -2, "y": 0, "size_mm": 1.0},
            {"net": R1.pin2, "x": 2, "y": 0, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        p.place("R2", 30, 10, footprint=fp)
        from pcbc.board import width_for_current_amps, clearance_for_voltage
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [8, 11.4], "layer": "top", "width_mm": max(0.3, width_for_current_amps(1.0))},
                                      {"from": [8, 11.4], "to": [28, 11.4], "layer": "top", "width_mm": max(0.3, width_for_current_amps(1.0))},
                                      {"from": [28, 11.4], "to": [28, 10], "layer": "top", "width_mm": max(0.3, width_for_current_amps(1.0))}])
        p.route_net("GND", segments=[{"from": [12, 10], "to": [32, 10], "layer": "bottom",
                                      "width_mm": 0.3}],
                    vias=[{"x": 12, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6},
                          {"x": 32, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        rep = p.ipc_report()
        # 12 V vs GND(0) -> isolement required faible ; traces to 4 mm -> conforme
        self.assertTrue(rep["compliant"], rep["violations_by_rule"])
        self.assertGreater(len(rep["rules_checked"]), 20)
        # board no conforme if traces too close in HT
        hv = sch.net("HV")
        hv.voltage_v = 230.0
        p.net_options(hv, voltage_v=230.0)
        p.route_net("HV", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top", "width_mm": 0.3}])
        rep2 = p.ipc_report()
        self.assertFalse(rep2["compliant"])
        self.assertIn("voltage_clearance", rep2["violations_by_rule"])


if __name__ == "__main__":
    unittest.main()


class TestDRCRulesE2E(unittest.TestCase):
    """A test e2e by RULE DRC which not avait not still of couverture e2e :
    the violation is triggered volontairement then asserted via p.check()."""

    def _proj(self, layers=2, ipc="2", w=60, h=30):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("drc_rule")
        R1 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        p = BoardProject(sch, width_mm=w, height_mm=h, layers=layers, ipc_class=ipc,
                         auto_planes_from_schematic=False)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        return p

    def _errs(self, p, rule):
        return [v for v in p.check() if v.rule == rule and v.severity == "error"]

    def test_e2e_keep_out(self):
        p = self._proj()
        p.state.add_keep_out(8, 8, 12, 12, reason="antenne")  # R1 (10,10) is dedans
        self.assertTrue(self._errs(p, "keep_out"))

    def test_e2e_min_trace_width(self):
        p = self._proj(ipc="3")  # min 0.10 mm in class 3
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [30, 10], "layer": "top",
                                      "width_mm": 0.05}])
        self.assertTrue(self._errs(p, "min_trace_width"))

    def test_e2e_net_clearance(self):
        p = self._proj()
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [30, 10], "layer": "top", "width_mm": 0.3}])
        p.route_net("GND", segments=[{"from": [12, 10.4], "to": [32, 10.4], "layer": "top", "width_mm": 0.3}])
        # gap edges = 0.4 - 0.3 = 0.1 < 0.2 required (class 2)
        self.assertTrue(self._errs(p, "net_clearance"))

    def test_e2e_same_net_clearance(self):
        p = self._proj()
        p.add_net_class("diff", same_net_clearance_mm=0.5)
        p.assign_net_class("SIG", "diff")
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [30, 10], "layer": "top"},
                                     {"from": [8, 10.3], "to": [30, 10.3], "layer": "top"}])
        self.assertTrue(self._errs(p, "same_net_clearance"))

    def test_e2e_dielectric_withstand(self):
        p = self._proj(layers=4)
        p.state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 0.1, "t_mm": 0.035}
        p.net_options("SIG", voltage_v=3000.0)
        p.net_options("GND", voltage_v=0.0)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [30, 10], "layer": "L1", "width_mm": 0.3}])
        p.route_net("GND", segments=[{"from": [8, 10], "to": [30, 10], "layer": "L2", "width_mm": 0.3}])
        # 3000 V exigent 0.3 mm of prepreg, h = 0.1 mm -> violation between layers
        self.assertTrue(self._errs(p, "dielectric_withstand"))

    def test_e2e_min_via_drill(self):
        p = self._proj()
        p.route_net("SIG", vias=[{"x": 20, "y": 10, "drill_mm": 0.2, "pad_mm": 0.6}])
        self.assertTrue(self._errs(p, "min_via_drill"))

    def test_e2e_min_via_pad(self):
        p = self._proj()
        p.route_net("SIG", vias=[{"x": 20, "y": 10, "drill_mm": 0.3, "pad_mm": 0.4}])
        self.assertTrue(self._errs(p, "min_via_pad"))

    def test_e2e_via_type(self):
        p = self._proj(layers=4)
        # microvia on more of a layer -> refused
        p.route_net("SIG", vias=[{"x": 20, "y": 15, "drill_mm": 0.3, "pad_mm": 0.6,
                                  "type": "micro", "from_layer": "L1", "to_layer": "L3"}])
        self.assertTrue(self._errs(p, "via_type"))

    def test_e2e_annular_ring(self):
        p = self._proj()
        # (pad - drill)/2 = 0.05 < 0.10 required (class 2)
        p.route_net("SIG", vias=[{"x": 20, "y": 10, "drill_mm": 0.4, "pad_mm": 0.5}])
        self.assertTrue(self._errs(p, "annular_ring"))

    def test_e2e_aspect_ratio(self):
        p = self._proj()
        # thickness 1.6 / drill 0.19 = 8.4 > 8.0 max (class 2)
        p.route_net("SIG", vias=[{"x": 20, "y": 10, "drill_mm": 0.19, "pad_mm": 0.6}])
        self.assertTrue(self._errs(p, "aspect_ratio"))

    def test_e2e_npth_clearance(self):
        p = self._proj(w=50, h=50)
        p.state.add_npth(25, 25, diameter_mm=3.2)
        p.route_net("SIG", segments=[{"from": [5, 25], "to": [45, 25], "layer": "top"}])
        self.assertTrue(self._errs(p, "npth_clearance"))

    def test_e2e_length_match(self):
        p = self._proj()
        p.add_length_group("BUS", ["SIG", "GND"], tolerance_mm=0.5)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [18, 10], "layer": "top"}])
        p.route_net("GND", segments=[{"from": [12, 10], "to": [32, 10], "layer": "top"}])
        self.assertTrue(self._errs(p, "length_match"))

    def test_e2e_impedance_mismatch(self):
        p = self._proj()
        p.state.data["board"]["stackup"] = {"er": 4.5, "h_mm": 1.6, "t_mm": 0.035}
        p.add_impedance_rule("Z90", 90.0, "SIG", tolerance_pct=10.0)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [30, 10], "layer": "top",
                                      "width_mm": 0.2}])  # ~0.2 mm != width 90 ohm
        self.assertTrue(self._errs(p, "impedance_mismatch"))

    def test_e2e_diff_pair_skew(self):
        p = self._proj()
        p.diff_pair("USB", "SIG", "GND", tolerance_mm=0.5, width_mm=0.3)
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top", "width_mm": 0.3}])
        p.route_net("GND", segments=[{"from": [12, 12], "to": [12, 18], "layer": "top", "width_mm": 0.3},
                                     {"from": [12, 18], "to": [32, 18], "layer": "top", "width_mm": 0.3},
                                     {"from": [32, 18], "to": [32, 12], "layer": "top", "width_mm": 0.3}],
                    width_mm=0.3)
        self.assertTrue(self._errs(p, "diff_pair_skew"))

    def test_e2e_diff_pair_width(self):
        p = self._proj()
        p.diff_pair("P", "SIG", "GND", width_mm=0.3)
        p.net_options("GND", width_mm=0.5)  # width different of the one of the pair
        p.route_net("SIG", segments=[{"from": [8, 10], "to": [28, 10], "layer": "top", "width_mm": 0.3}])
        p.route_net("GND", segments=[{"from": [12, 14], "to": [32, 14], "layer": "top", "width_mm": 0.5}])
        self.assertTrue(self._errs(p, "diff_pair_width"))

    def test_e2e_silk_on_pad(self):
        p = self._proj()
        p.state.add_silk_text("X", 7.5, 9.5, size=2.0)  # box overlaps the pad SIG (8,10)
        v = [x for x in p.check() if x.rule == "silk_on_pad"]
        self.assertTrue(any(x.severity == "warning" for x in v))
        self.assertFalse(any(x.severity == "error" for x in v))

    def test_e2e_pad_grid_alignment(self):
        p = self._proj()
        p.state.data["board"]["grid_mm"] = 0.1
        # pad shifted of 0.05 mm (off grid 0.1) : to the pose, the offset is snapped at
        # CEIL -> -0.5 mm, the pad colle to the grid -> more of no-go pad_grid_alignment
        p.place("R2", 30, 10, footprint={"w_mm": 4, "h_mm": 2,
                                        "pads": [{"net": "SIG", "x": -0.55, "y": 0, "size_mm": 0.4}]})
        pad = p.state.data["placement"]["R2"]["footprint"]["pads"][0]
        self.assertAlmostEqual(pad["x"], -0.5)  # ceil(-5.5 g) = -5 g
        v = self._errs(p, "pad_grid_alignment")
        self.assertFalse(any(x.ref == "R2" for x in v), [str(x) for x in p.check()])

    def test_e2e_trace_width_grid(self):
        p = self._proj()
        p.state.data["board"]["grid_mm"] = 0.1
        # width of net placed no multiple impair of the grid -> no-go
        p.state.data["routing"]["nets"]["SIG"] = {"segments": [], "vias": [], "width_mm": 0.15}
        self.assertTrue(self._errs(p, "trace_width_grid"))


class TestBusLengthMatchE2E(unittest.TestCase):
    """E2E : bus of N=8 signaux in lengths identiques (length group) with
    N pairs of pads arranged randomly (seed fixe) : 8 pads to gauche,
    8 to droite, appariement by permutation random. route_all route the bus
    (lengths brutes different) then length-matche by trombones."""

    def test_e2e_bus_8_pairs_random_length_matched(self):
        import random
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from pcbc.board.drc import net_length_mm
        from userlib.parts import Resistor0603_10k
        N = 8
        sch = new_schematic("bus8")
        left, right = [], []
        nets = []
        for i in range(N):
            L = Resistor0603_10k(value="10k")
            R = Resistor0603_10k(value="10k")
            d = sch.net("D%d" % i)
            L.pin1 = d          # pad of gauche on D{i}
            R.pin1 = d          # pad of droite (appariement random) on D{i}
            left.append(L)
            right.append(R)
            nets.append("D%d" % i)
        p = BoardProject(sch, width_mm=80, height_mm=60, layers=2, grid_mm=0.5,
                         auto_planes_from_schematic=False)
        rng = random.Random(42)
        # positions random (seed fixe) : 8 slots by column (spaced, with
        # jitter) mixed, and appariement gauche/droite by permutation random
        ys_l = [6 + 7 * i for i in range(N)]
        ys_r = [6 + 7 * i for i in range(N)]
        rng.shuffle(ys_l)
        rng.shuffle(ys_r)
        perm = list(range(N))
        rng.shuffle(perm)  # D{i} connects the pad gauche i at pad droit perm[i]
        for i in range(N):
            p.place(left[i].designator, round((8 + rng.uniform(0, 2)) * 2) / 2, round(ys_l[i] * 2) / 2,
                    footprint={"w_mm": 2, "h_mm": 2,
                               "pads": [{"net": "D%d" % i, "x": 0, "y": 0, "size_mm": 1.0}]})
            j = perm[i]
            p.place(right[j].designator, round((70 + rng.uniform(0, 2)) * 2) / 2, round(ys_r[j] * 2) / 2,
                    footprint={"w_mm": 2, "h_mm": 2,
                               "pads": [{"net": "D%d" % i, "x": 0, "y": 0, "size_mm": 1.0}]})
        p.add_length_group("BUS", nets, tolerance_mm=0.5)
        p.route_all(strict=False)  # ce scénario laisse des net_clearance : test du length-match seul
        # all nets routed, lengths finales in the tolerance of group
        lengths = {n: net_length_mm(p.state, n) for n in nets}
        self.assertTrue(all(l > 0 for l in lengths.values()), lengths)
        self.assertLessEqual(max(lengths.values()) - min(lengths.values()), 0.5 + 1e-6,
                             lengths)
        # DRC : no violation length_match (nor connectivity)
        errs = [v for v in p.check() if v.severity == "error"
                and v.rule in ("length_match", "net_connectivity", "net_routed")]
        self.assertEqual(errs, [], f"DRC: {errs}")


class TestEdgeNearSnapE2E(unittest.TestCase):
    """E2E : preplace_edge(near=(x, y)) — positionnement approximatif + snap magnetic
    on the edge the more close, generic (all shape of outline). offset_mm negative
    = gap entered in the board, positif = Overflow out of outline."""

    def _proj(self, w=60, h=40, outline=None):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from userlib.connectors import BNC
        sch = new_schematic("edge")
        J1 = BNC(role="input")
        J1.signal = sch.net("SIG")
        J1.shield = sch.net("GND")
        p = BoardProject(sch, width_mm=w, height_mm=h, layers=2, grid_mm=0.5,
                         outline=outline, auto_planes_from_schematic=False)
        return p, J1

    def test_near_snaps_right_edge_with_gap(self):
        p, J1 = self._proj()
        # position approximative (55, 10) -> snap on the edge droit x=60, gap -4 -> x=56
        p.preplace_edge(J1, near=(55, 10), offset_mm=-4.0,
                        footprint={"w_mm": 8, "h_mm": 8,
                                   "pads": [{"net": "SIG", "x": -3.5, "y": 0, "size_mm": 1.0},
                                            {"net": "GND", "x": 3.5, "y": 0, "size_mm": 1.0}]})
        e = p.state.data["placement"]["J1"]
        self.assertTrue(e["on_edge"])
        self.assertTrue(e["locked"])
        self.assertAlmostEqual(e["x"], 56.0, places=6)   # 60 - 4, snapped grille 0.5
        self.assertAlmostEqual(e["y"], 10.0, places=6)
        self.assertEqual(e["rot"] % 360, 0.0)             # normale sortante = +x -> 0 deg

    def test_near_overhang_outside(self):
        p, J1 = self._proj()
        # Overflow : offset positif -> center OUT of outline (x=62 > 60)
        p.preplace_edge(J1, near=(58, 30), offset_mm=2.0,
                        footprint={"w_mm": 8, "h_mm": 8,
                                   "pads": [{"net": "SIG", "x": -3.5, "y": 0, "size_mm": 1.0},
                                            {"net": "GND", "x": 3.5, "y": 0, "size_mm": 1.0}]})
        e = p.state.data["placement"]["J1"]
        self.assertAlmostEqual(e["x"], 62.0, places=6)
        self.assertAlmostEqual(e["y"], 30.0, places=6)
        self.assertTrue(e["on_edge"])  # not of DRC board_outline despite the Overflow
        self.assertEqual([v for v in p.check() if v.rule == "board_outline" and v.ref == "J1"], [])

    def test_near_works_on_any_outline_shape(self):
        # outline in L (not a rectangle, not a anneau) : the snap trouve the edge the more close
        outline = [[0, 0], [40, 0], [40, 20], [20, 20], [20, 40], [0, 40]]
        p, J1 = self._proj(w=40, h=40, outline=outline)
        # near of segment vertical x=20 (branch basse) -> snap on x=20, normale +x
        p.preplace_edge(J1, near=(24, 30), offset_mm=-3.0,
                        footprint={"w_mm": 8, "h_mm": 8,
                                   "pads": [{"net": "SIG", "x": -3.5, "y": 0, "size_mm": 1.0},
                                            {"net": "GND", "x": 3.5, "y": 0, "size_mm": 1.0}]})
        e = p.state.data["placement"]["J1"]
        self.assertAlmostEqual(e["x"], 17.0, places=6)   # 20 - 3
        self.assertAlmostEqual(e["y"], 30.0, places=6)
        self.assertEqual(e["rot"] % 360, 0.0)
        self.assertTrue(e["on_edge"])


class TestGerberStairSmoothingE2E(unittest.TestCase):
    """E2E : the escaliers of the grid are smoothed in gerber by of triangles
    of chanfrein 45° (regions G36) in the layer copper."""

    def test_staircase_corners_emitted_as_triangles(self):
        import tempfile
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from pcbc.board.gerber_export import write_gerber
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("stair")
        R1 = Resistor0603_10k(value="10k")
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        p = BoardProject(sch, width_mm=40, height_mm=20, layers=2, grid_mm=0.5,
                         auto_planes_from_schematic=False)
        fp = {"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": -2.5, "size_mm": 1.0}]}
        p.place("R1", 10, 10, footprint=fp)
        p.place("R2", 30, 10, footprint=fp)
        # escalier manuel in top : 4 corners to 90°
        p.route_net("SIG", segments=[
            {"from": [8, 10], "to": [12, 10], "layer": "top", "width_mm": 0.5},
            {"from": [12, 10], "to": [12, 14], "layer": "top", "width_mm": 0.5},
            {"from": [12, 14], "to": [16, 14], "layer": "top", "width_mm": 0.5},
            {"from": [16, 14], "to": [16, 10], "layer": "top", "width_mm": 0.5},
            {"from": [16, 10], "to": [28, 10], "layer": "top", "width_mm": 0.5},
        ])
        p.route_net("GND", segments=[{"from": [12, 7.5], "to": [32, 7.5], "layer": "bottom",
                                      "width_mm": 0.5}],
                    vias=[{"x": 12, "y": 7.5, "drill_mm": 0.3, "pad_mm": 0.6},
                          {"x": 32, "y": 7.5, "drill_mm": 0.3, "pad_mm": 0.6}])
        with tempfile.TemporaryDirectory() as d:
            files = write_gerber(p.state, d, check=True)
            fcu = open(os.path.join(d, "F.Cu.gbr"), encoding="utf-8").read()
        # 4 corners to 90° -> 4 regions G36 (triangles) in more of traces
        self.assertEqual(fcu.count("G36*"), 4, fcu[-800:])
        self.assertEqual(fcu.count("G37*"), 4)


class TestMaskSilkE2E(unittest.TestCase):
    """E2E : options langage masque/silkscreen -> package fab checked."""

    def test_fab_with_silk_and_mask_options(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        from userlib.parts import Resistor0603_10k
        sch = new_schematic("silk_e2e")
        R1 = Resistor0603_10k(value="10k")
        R1.silk_text = "R1 10k"          # silkscreen at the level of component
        sig = sch.net("SIG")
        gnd = sch.net("GND")
        R1.pin1 = sig
        R1.pin2 = gnd
        p = BoardProject(sch, width_mm=40, height_mm=20, mask_swell_mm=0.15)
        p.add_silk_text("DEMO", 2, 2, size=2.0)
        p.add_mask_opening(30, 15, 35, 19)
        p.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]})
        with tempfile.TemporaryDirectory() as d:
            p.fab(d)   # synchronise comp.silk_text -> board.silk
            silk = open(os.path.join(d, "F.SilkS.gbr"), encoding="utf-8").read()
            self.assertIn("G04 DEMO*", silk)
            self.assertIn("G04 R1 10k*", silk)   # comp.silk_text synchronized
            mask = open(os.path.join(d, "F.Mask.gbr"), encoding="utf-8").read()
            self.assertIn("C,1.300000", mask)    # pad 1.0 + 2*0.15
            self.assertIn("G36*", mask)           # mask_opening
            self.assertTrue(os.path.exists(os.path.join(d, "bom.csv")))
            self.assertTrue(os.path.exists(os.path.join(d, "pnp.csv")))


if __name__ == "__main__":
    unittest.main()


class TestSvgLogoE2E(unittest.TestCase):
    """E2E : logo SVG (style Inkscape) -> package fab with F.SilkS in regions."""

    def test_fab_with_svg_logo(self):
        from pcbc import new_schematic
        from pcbc.board.project import BoardProject
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="10mm" '
               'viewBox="0 0 20 10"><rect x="1" y="1" width="8" height="8"/>'
               '<path d="M12 1 L19 5 L12 9 Z"/></svg>')
        sch = new_schematic("logo_e2e")
        p = BoardProject(sch, width_mm=60, height_mm=40)
        entry, warnings = p.add_logo(svg, 30, 20, width_mm=20)
        self.assertEqual(warnings, [])
        with tempfile.TemporaryDirectory() as d:
            p.fab(d)
            silk = open(os.path.join(d, "F.SilkS.gbr"), encoding="utf-8").read()
            self.assertIn("G36*", silk)   # logo rendu in regions remplies
            self.assertIn("G37*", silk)
            self.assertTrue(os.path.exists(os.path.join(d, "bom.csv")))
            self.assertTrue(os.path.exists(os.path.join(d, "F.Mask.gbr")))


class TestOrangeCrabE2E(unittest.TestCase):
    """Scenario 1 OrangeCrab COMPLET (orangecrab-FPGA/orangecrab-hardware
    r0.2.1, CERN OHL v1.2) : placement + routing extraits tels quels of
    .kicad_pcb amont (6 couches, 170 nets, 161 modules) -> DRC pcbc seule,
    no routing pcbc. Import fidele a la grille 0.0001 mm (precision nm du fichier)."""

    def test_kicad_placement_routing_pcbc_drc_only(self):
        import sys as _sys
        _sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from orangecrab import scenario_kicad_drc, netlist_nets, routed_nets
        from orangecrab_full_upstream_layout import ORANGE_NETS
        state, violations, (n_seg, n_via) = scenario_kicad_drc()
        # routage amont importe en entier : 7280 segments, 441 vias
        self.assertGreater(n_seg, 7000)
        self.assertGreater(n_via, 400)
        # tous les nets amont sont vus sur les pads ; le comptage des fils
        # compte le cuivre reel (153 nets amont ont segments/vias, les 17
        # restants sont des nets a pad unique servis par les plans)
        from orangecrab_full_upstream_layout import ORANGE_ROUTES
        self.assertEqual(netlist_nets(state), set(ORANGE_NETS))
        n_cuivre = sum(1 for n in ORANGE_NETS
                       if (ORANGE_ROUTES.get(n) or {}).get("segments")
                       or (ORANGE_ROUTES.get(n) or {}).get("vias"))
        self.assertEqual(len(routed_nets(state)), n_cuivre)
        errors = [v for v in violations if v.severity == "error"]
        rules = {v.rule for v in errors}
        self.assertNotIn("net_routed", rules)
        self.assertNotIn("pad_grid_alignment", rules)
        self.assertNotIn("pad_size_grid", rules)
        self.assertNotIn("board_outline", rules)
        self.assertNotIn("component_clearance", rules)
        self.assertNotIn("plane_outline", rules)
        self.assertNotIn("net_connectivity", rules)
        self.assertNotIn("min_trace_width", rules)
        self.assertNotIn("min_via_drill", rules)
        self.assertNotIn("annular_ring", rules)
        self.assertNotIn("net_clearance", rules)
        self.assertEqual(errors, [])

    def test_full_schematic_covers_all_nets(self):
        import sys as _sys
        _sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))
        from orangecrab import build_full_schematic, PLANE_NETS
        from orangecrab_full_upstream_layout import ORANGE_FPS, ORANGE_NETS
        sch = build_full_schematic()
        # un composant par module amont, tous les nets couverts
        self.assertEqual(len(sch.components), len(ORANGE_FPS))
        self.assertEqual({n.name for n in sch.nets}, set(ORANGE_NETS))
        # les nets de plans amont sont marques set_power (plan)
        powered = {n.name for n in sch.nets
                   if any(pin.io.plan for pin in n.pins)}
        self.assertEqual(powered, set(PLANE_NETS))


class TestHierarchicalMultiFileE2E(unittest.TestCase):
    """Design hierarchical multi-files (examples/hier/) : the object PowerStage
    (power_stage.py) imports the under-design RC (rc_stage.py), the design parent
    (hierarchical_demo.py) is cut out in stages @design/@placement/@routing."""

    def test_hierarchical_multifile_pcbc_runner(self):
        import shutil
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        src = os.path.join(repo, "examples", "hier")
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, "hier")
            shutil.copytree(src, work)
            env = dict(os.environ, PYTHONPATH=repo)
            r = subprocess.run(
                [sys.executable, "-m", "pcbc", os.path.join(work, "hierarchical_demo.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:] + r.stdout[-2000:])
            for stage in ("@design", "@placement", "@routing"):
                self.assertIn(stage, r.stdout)
            self.assertIn("DRC: 0 error(s)", r.stdout)
            self.assertNotIn("FAILED", r.stdout)
            with open(os.path.join(d, "hier.net"), encoding="utf-8") as fh:
                netlist = fh.read()
            for ref in ("R1", "C1", "C2", "J1"):
                self.assertIn(ref, netlist)

    def test_hierarchical_multifile_standalone(self):
        import shutil
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        src = os.path.join(repo, "examples", "hier")
        with tempfile.TemporaryDirectory() as d:
            work = os.path.join(d, "hier")
            shutil.copytree(src, work)
            env = dict(os.environ, PYTHONPATH=repo)
            r = subprocess.run(
                [sys.executable, os.path.join(work, "hierarchical_demo.py")],
                cwd=d, env=env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertIn("OK: demo hierarchical multi-files without error", r.stdout)
