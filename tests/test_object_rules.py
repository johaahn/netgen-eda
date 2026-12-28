import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc import Component, IO, IOType, Net, new_schematic, Rule
from pcbc.board.project import BoardProject
from pcbc.board.drc import class_rules


class R2pin(Component):
    ref_prefix = "R"

    def __init__(self, a, b):
        super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                              IO("B", IOType.PASSIVE, number="2")])
        self.A = a
        self.B = b


def make_proj():
    sch = new_schematic("obj")
    a, b = sch.net("A"), sch.net("B")
    r = R2pin(a, b)
    p = BoardProject(sch, None, width_mm=40, height_mm=20, layers=2,
                     auto_planes_from_schematic=False)
    return sch, p, a, b, r


class TestSheetsAndFind(unittest.TestCase):
    def test_hierarchical_net_names(self):
        sch = new_schematic("h")
        root = sch.net("TOP")
        with sch.sheet("STAGE1"):
            vin = sch.net("VIN")
            with sch.sheet("RC"):
                n1 = sch.net("N1")
        self.assertEqual(root.name, "TOP")
        self.assertEqual(vin.name, "STAGE1/VIN")
        self.assertEqual(n1.name, "STAGE1/RC/N1")
        self.assertEqual(vin.local_name, "VIN")
        # dedup par chemin complet (dans la même feuille)
        with sch.sheet("STAGE1"):
            self.assertIs(sch.net("VIN"), vin)

    def test_find_net_group_component(self):
        sch = new_schematic("h")
        with sch.sheet("STAGE1"):
            vin = sch.net("VIN")
            r = R2pin(vin, sch.net("GND"))
            g = sch.group("POWER")
            g.add(vin)
        self.assertIs(sch.find("STAGE1/VIN"), vin)
        self.assertIs(sch.find("POWER"), g)
        self.assertIs(sch.find("STAGE1/R1"), r)
        self.assertIs(sch["STAGE1/VIN"], vin)
        with self.assertRaises(KeyError):
            sch.find("NOPE")

    def test_component_hier_name(self):
        sch = new_schematic("h")
        with sch.sheet("STAGE1"):
            r = R2pin(sch.net("A"), sch.net("B"))
        self.assertEqual(r.designator, "R1")
        self.assertEqual(r.hier_name, "STAGE1/R1")


class TestNetGroupObjects(unittest.TestCase):
    def test_group_attrs_flow_to_state(self):
        sch, p, a, b, r = make_proj()
        g = sch.group("PWR")
        g.add(a, b)
        g.width_mm = 0.5
        g.clearance_mm = 0.3
        p.sync_object_rules()
        groups = p.state.data["rules"]["net_groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(set(groups[0]["nets"]), {"A", "B"})
        self.assertEqual(groups[0]["opts"]["width_mm"], 0.5)
        # précédence : le groupe surcharge la board
        self.assertEqual(class_rules(p.state, "A")["trace_width_mm"], 0.5)
        self.assertEqual(class_rules(p.state, "A")["clearance_mm"], 0.3)

    def test_net_attr_overrides_group(self):
        sch, p, a, b, r = make_proj()
        g = sch.group()
        g.add(a, b)
        g.width_mm = 0.5
        a.width_mm = 0.9          # le net gagne sur le groupe
        p.sync_object_rules()
        self.assertEqual(class_rules(p.state, "A")["trace_width_mm"], 0.9)
        self.assertEqual(class_rules(p.state, "B")["trace_width_mm"], 0.5)

    def test_net_class_object_precedence(self):
        sch, p, a, b, r = make_proj()
        nc = sch.net_class("HV")
        nc.clearance_mm = 1.0
        p.assign_net_class(a, nc)
        g = sch.group()
        g.add(a)
        g.clearance_mm = 0.4
        a.clearance_mm = 2.0
        p.sync_object_rules()
        # board < classe < groupe < net
        self.assertEqual(class_rules(p.state, "A")["clearance_mm"], 2.0)
        # sans consigne sur le net, le groupe gagne sur la classe
        sch2, p2, a2, b2, _ = make_proj()
        nc2 = sch2.net_class("HV2")
        nc2.clearance_mm = 1.0
        p2.assign_net_class(a2, nc2)
        g2 = sch2.group()
        g2.add(a2)
        g2.clearance_mm = 0.4
        p2.sync_object_rules()
        self.assertEqual(class_rules(p2.state, "A")["clearance_mm"], 0.4)

    def test_group_length_tolerance_creates_length_group(self):
        sch, p, a, b, r = make_proj()
        g = sch.group("BUS")
        g.add(a, b)
        g.length_tolerance_mm = 0.5
        p.sync_object_rules()
        names = [g2["name"] for g2 in p.state.data["rules"]["length_groups"]]
        self.assertIn("BUS", names)

    def test_diff_pair_object(self):
        sch, p, a, b, r = make_proj()
        pair = sch.diff_pair(a, b)
        pair.gap_mm = 0.15
        pair.width_mm = 0.2
        pair.tolerance_mm = 0.3
        p.sync_object_rules()
        rules = [x for x in p.state.data["rules"]["custom_rules"] if x.get("kind") == "diff_pair"]
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["nets"], ["A", "B"])
        self.assertEqual(rules[0]["spacing_mm"], 0.15)
        self.assertEqual(rules[0]["tolerance_mm"], 0.3)
        self.assertEqual(class_rules(p.state, "A")["trace_width_mm"], 0.2)


class TestObjectOnlyAPI(unittest.TestCase):
    def test_string_args_rejected(self):
        sch, p, a, b, r = make_proj()
        for fn in (lambda: p.place("R1", 1, 1),
                   lambda: p.net_options("A", width_mm=0.3),
                   lambda: p.route("A"),
                   lambda: p.waive("clearance", net="A"),
                   lambda: p.near("R1", "R2", max_mm=2.0),
                   lambda: p.priority("A"),
                   lambda: p.diff_pair("P", "A", "B")):
            with self.assertRaises(TypeError):
                fn()

    def test_component_methods_delegate(self):
        sch, p, a, b, r = make_proj()
        fp = {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": a, "x": -0.5, "y": 0, "size_mm": 0.5},
            {"net": b, "x": 0.5, "y": 0, "size_mm": 0.5}]}
        r.place(10, 10, footprint=fp)
        self.assertEqual((r.x, r.y), (10.0, 10.0))
        c = R2pin(a, b)
        c.place(r.x + 5, r.y, footprint=fp)      # coordonnées composées depuis R1
        self.assertEqual((c.x, c.y), (15.0, 10.0))
        c.near(r, max_mm=8.0)
        rules = [x for x in p.state.data["rules"]["custom_rules"] if x.get("kind") == "near"]
        self.assertEqual(len(rules), 1)
        c.fix()
        self.assertIn(c.designator, p.state.data["constraints"]["fixed_components"])

    def test_net_route_options_and_waive(self):
        sch, p, a, b, r = make_proj()
        a.route_options(width_mm=0.4, clearance_mm=0.25, current_a=2.0)
        self.assertEqual(class_rules(p.state, "A")["trace_width_mm"], 0.4)
        self.assertEqual(class_rules(p.state, "A")["clearance_mm"], 0.25)
        a.waive(Rule.CLEARANCE)
        self.assertTrue(any(w.get("rule") == "clearance" and w.get("net") == "A"
                            for w in p.state.data["drc"]["waivers"]))

    def test_parent_override_via_find(self):
        sch = new_schematic("h")
        with sch.sheet("POWER"):
            vin = sch.net("VIN")
        vin.width_mm = 0.3            # consigne du fils, dans son fichier
        sch.find("POWER/VIN").width_mm = 1.0   # le parent surcharge par lookup
        self.assertEqual(sch.find("POWER/VIN").width_mm, 1.0)
        self.assertIs(sch.find("POWER/VIN"), vin)


if __name__ == "__main__":
    unittest.main()


def _decode_png_rgb(path):
    """Décode un PNG RGB8 (stdlib) -> (w, h, bytes RGB)."""
    import struct
    import zlib
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, w, h, idat = 8, None, None, b""
    while pos < len(data):
        (ln,) = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + ln]
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", payload[:10])
            assert depth == 8 and ctype == 2
        elif tag == b"IDAT":
            idat += payload
        pos += 12 + ln
    raw = zlib.decompress(idat)
    stride = w * 3
    px = bytearray()
    for y in range(h):
        assert raw[y * (stride + 1)] == 0  # filtre None
        px += raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)]
    return w, h, bytes(px)


class TestRenderViolations(unittest.TestCase):
    def _board(self):
        sch = new_schematic("render")
        sig, gnd = sch.net("SIG"), sch.net("GND")
        r1 = R2pin(sig, gnd)
        r2 = R2pin(sig, gnd)
        p = BoardProject(sch, None, width_mm=40, height_mm=20, grid_mm=0.5,
                         auto_planes_from_schematic=False)
        fp = {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": sig, "x": -0.5, "y": 0, "size_mm": 0.5},
            {"net": gnd, "x": 0.5, "y": 0, "size_mm": 0.5}]}
        r1.place(5, 10, footprint=fp)
        r2.place(35, 10, footprint=fp)
        p.route(sig, grid_mm=0.5)   # GND volontairement non routé -> violation
        return p

    def test_png_violation_markers_pixels(self):
        import os
        import tempfile
        from pcbc.board.render import render_png
        from pcbc.board.drc import run_drc
        p = self._board()
        viols = [v for v in run_drc(p.state) if v.severity == "error"]
        self.assertTrue(any(v.rule in ("net_routed", "net_connectivity") for v in viols))
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "board.png")
            render_png(p.state, out, scale=10, show_violations=True)
            w, h, px = _decode_png_rgb(out)
            red = sum(1 for i in range(0, len(px), 3)
                      if px[i] > 180 and px[i + 1] < 80 and px[i + 2] < 80)
            self.assertGreater(red, 10, "marqueurs de violation rouges absents du PNG")
            # marqueur proche d'un pad GND (R1 à (5,10), pad gnd à +0.5mm)
            gx, gy = int(5.5 * 10), int((20 - 10) * 10)
            found_near = any(
                abs(i // 3 % w - gx) < 30 and abs(i // 3 // w - gy) < 30
                for i in range(0, len(px), 3)
                if px[i] > 180 and px[i + 1] < 80 and px[i + 2] < 80)
            self.assertTrue(found_near, "aucun marqueur rouge près du pad GND de R1")

    def test_svg_violation_titles(self):
        from pcbc.board.render import render_svg
        p = self._board()
        svg = render_svg(p.state, show_violations=True)
        self.assertIn("net_connectivity", svg)
        self.assertIn("<circle", svg)
        self.assertIn("#dc1e1e", svg)   # erreur en rouge
