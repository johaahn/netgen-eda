"""Couverture des zones restantes : markers/runner (CLI par étapes), ComponentLib
(.kicad_sym/.kicad_mod), BOM xlsx (contenu), netlist (formats kicad/sexpr),
impédance (microstrip/stackup), DRC (continuité, rapport), render_png options."""

import os
import tempfile
import unittest
import zipfile


class TestMarkersAndRunner(unittest.TestCase):
    def test_stage_markers(self):
        from pcbc.markers import STAGE_ORDER, design, placement, routing
        self.assertEqual(STAGE_ORDER, ("design", "placement", "routing"))

        @design
        def d():
            return None

        @placement
        def p():
            return None

        @routing
        def r():
            return None

        self.assertEqual(d._pcbc_stage, "design")
        self.assertEqual(p._pcbc_stage, "placement")
        self.assertEqual(r._pcbc_stage, "routing")

    def test_run_design_stages_and_cache(self):
        from pcbc.runner import run_design, format_report, format_line
        design = (
            "import os\n"
            "import pcbc as ng\n"
            "from pcbc.markers import design, placement\n"
            "from pcbc.components.passives import Resistor\n"
            "from pcbc.board.project import project as mkproject\n"
            "\n"
            "@design\n"
            "def d():\n"
            "    sch = ng.new_schematic('mini')\n"
            "    r = Resistor(value='10k')\n"
            "    r.pin1 = sch.net('IN')\n"
            "    r.pin2 = sch.net('GND')\n"
            "    return sch\n"
            "\n"
            "@placement\n"
            "def p():\n"
            "    sch = ng.current_schematic()\n"
            "    r = sch.find('R1')\n"
            "    b = mkproject(sch, os.path.join(os.path.dirname(__file__), 'mini_board.json'),\n"
            "                   width_mm=30, height_mm=20)\n"
            "    b.place(r, 10, 10)\n"
            "    return b.state\n"
        )
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mini_design.py")
            with open(path, "w", encoding="utf-8") as f:
                f.write(design)
            results = run_design(path)
            self.assertEqual([r["stage"] for r in results], ["design", "placement"])
            self.assertTrue(all(r["ok"] for r in results), results)
            self.assertTrue(os.path.exists(path + ".pcbc.json"))       # cache
            # 2e run : placement en cache (design recalculé)
            results2 = run_design(path)
            self.assertTrue(results2[1].get("cached"), results2)
            line = format_line(results[0])
            self.assertIn("design", line)
            report = format_report(path, results)
            self.assertIn("design", report)
            self.assertIn("placement", report)
            # only_stage
            results3 = run_design(path, only_stage="design")
            self.assertEqual([r["stage"] for r in results3], ["design"])


class TestComponentLib(unittest.TestCase):
    def test_kicad_sym_and_mod_export(self):
        import pcbc as ng
        from pcbc.board.kicad_lib import parse_sexpr, _find, _find_all
        lib = ng.lib("mylib")
        lib.add("Resistor0603", ref="R", value="Resistor",
                footprint="Resistor_SMD:R_0603_1608Metric",
                pins=[("1", "~", "passive"), ("2", "~", "passive")],
                datasheet="https://www.example.com/r.pdf")
        lib.add("MyConn", ref="J", pins=[("1", "SIG", "passive")],
                fp=ng.footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6))
        with tempfile.TemporaryDirectory() as d:
            sym_path = os.path.join(d, "mylib.kicad_sym")
            pretty = os.path.join(d, "mylib.pretty")
            lib.save(sym_path, pretty_dir=pretty)
            tree = parse_sexpr(open(sym_path, encoding="utf-8").read())
            syms = _find_all(tree, "symbol")
            names = [s[1] for s in syms if isinstance(s[1], str)]
            self.assertIn("Resistor0603", names)
            self.assertIn("MyConn", names)
            text = open(sym_path, encoding="utf-8").read()
            self.assertIn('(property "Reference" "R"', text)
            self.assertIn("https://www.example.com/r.pdf", text)      # property Datasheet
            self.assertIn("Resistor_SMD:R_0603_1608Metric", text)    # property Footprint
            self.assertIn('(pin passive line', text)
            self.assertIn('(number "1"', text)
            self.assertIn('(name "~"', text)
            mod = os.path.join(pretty, "MyConn.kicad_mod")
            self.assertTrue(os.path.exists(mod))
            mod_text = open(mod, encoding="utf-8").read()
            self.assertIn('(pad "1" smd circle (at 0.000 -3.000) (size 1.600 1.600)', mod_text)


class TestBomXlsxContent(unittest.TestCase):
    def test_xlsx_sheet_rows(self):
        import xml.etree.ElementTree as ET
        from pcbc import new_schematic
        from pcbc.components.passives import Resistor
        sch = new_schematic("xlsx_bom")
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"],
                 datasheet="https://www.example.com/ds.pdf")
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"],
                 datasheet="https://www.example.com/ds.pdf")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.xlsx")
            sch.write_bom(p)
            with zipfile.ZipFile(p) as z:
                sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
                wb = z.read("xl/workbook.xml").decode("utf-8")
            self.assertIn('name="BOM"', wb)
            root = ET.fromstring(sheet)
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            rows = root.findall(f"{ns}sheetData/{ns}row")
            self.assertEqual(len(rows), 2)                          # header + 1 groupe
            cells = [c.find(f"{ns}is/{ns}t").text
                     for c in rows[0].findall(f"{ns}c")]
            self.assertEqual(cells, ["qty", "designators", "class", "value", "tol",
                                     "vrating", "footprint", "mpns", "datasheet"])
            vals = [c.find(f"{ns}is/{ns}t").text for c in rows[1].findall(f"{ns}c")]
            self.assertEqual(vals[0], "2")
            self.assertEqual(vals[1], "R1..R2")
            self.assertIn("ERA3AHD103V", vals[7])
            self.assertEqual(vals[8], "https://www.example.com/ds.pdf")


class TestNetlistFormats(unittest.TestCase):
    def test_kicad_and_sexpr_netlist(self):
        from pcbc import new_schematic
        from pcbc.components.passives import Resistor, Capacitor
        sch = new_schematic("nl")
        r = Resistor(value="10k")
        c = Capacitor(value="100n")
        r.pin1 = sch.net("IN")
        r.pin2 = c.pin1
        c.pin2 = sch.net("GND")
        kicad = sch.netlist("kicad")
        self.assertIn("$PACKAGES", kicad)
        self.assertIn("R1", kicad)
        self.assertIn("$NETS", kicad)
        self.assertIn("GND", kicad)
        sexpr = sch.netlist("sexpr")
        self.assertIn("(export", sexpr)
        self.assertIn('(comp (ref "R1") (value "10k")', sexpr)
        self.assertIn("(nets", sexpr)
        with tempfile.TemporaryDirectory() as d:
            p1 = os.path.join(d, "b.kicad_net")
            sch.write_netlist(p1)
            self.assertIn("(export", open(p1, encoding="utf-8").read())
            p2 = os.path.join(d, "b.net")
            sch.write_netlist(p2)
            self.assertIn("$PACKAGES", open(p2, encoding="utf-8").read())


class TestImpedance(unittest.TestCase):
    def test_microstrip_and_stackup(self):
        from pcbc.board import microstrip_impedance, stackup_of, width_for_impedance
        z = microstrip_impedance(0.3, h_mm=0.2, er=4.4)
        self.assertGreater(z, 30)
        self.assertLess(z, 80)
        # plus la piste est large, plus l'impédance est basse
        self.assertGreater(microstrip_impedance(0.2, 0.2, 4.4),
                           microstrip_impedance(0.6, 0.2, 4.4))
        # width pour 50 ohm : monotone décroissante en Z cible
        self.assertGreater(width_for_impedance(50, 0.2, 4.4),
                           width_for_impedance(100, 0.2, 4.4))
        from tests.test_board import make_state
        state = make_state(width_mm=40, height_mm=30, layers=4)
        st = stackup_of(state)
        self.assertAlmostEqual(st["er"], 4.5)               # FR4 par défaut
        self.assertAlmostEqual(st["t_mm"], 0.035)           # cuivre 35 µm


class TestDrcReportAndContinuity(unittest.TestCase):
    def test_drc_report_on_clean_and_dirty_board(self):
        from tests.test_board import make_state
        from pcbc.board import run_drc, trace_report
        state = make_state(width_mm=40, height_mm=20)
        state.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": [
            {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
            {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]})
        state.route_net("SIG", segments=[{"from": [8, 10], "to": [12, 10], "layer": "top", "width_mm": 0.3}])
        state.route_net("GND", segments=[{"from": [8, 10], "to": [12, 10], "layer": "bottom", "width_mm": 0.3}],
                        vias=[{"x": 10, "y": 10, "drill_mm": 0.3, "pad_mm": 0.6}])
        v = run_drc(state)
        self.assertIsInstance(v, list)
        rep = trace_report(state)
        self.assertIsInstance(rep, list)
        self.assertEqual(len(rep), 2)                           # 2 nets routés
        self.assertEqual(rep[0]["net"], "GND")
        # carte sale : composant en dehors du contour -> violation board_outline
        state.place("C1", -5, 5, footprint={"w_mm": 2, "h_mm": 2})
        v2 = run_drc(state)
        self.assertTrue(any(x.rule == "board_outline" for x in v2), [str(x) for x in v2])

    def test_render_png_options(self):
        from tests.test_board import make_state
        from pcbc.board import render_png
        state = make_state(width_mm=20, height_mm=10)
        state.route_net("SIG", segments=[{"from": [2, 5], "to": [18, 5], "layer": "top"}])
        with tempfile.TemporaryDirectory() as d:
            p1 = render_png(state, os.path.join(d, "a.png"), highlight_nets=["SIG"])
            p2 = render_png(state, os.path.join(d, "b.png"), ratsnest=True)
            for p in (p1, p2):
                self.assertTrue(open(p, "rb").read(8) == b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
