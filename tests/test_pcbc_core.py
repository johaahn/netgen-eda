"""Tests du cœur pcbc (pas de compat fichiers KiCad) : runner + cache par
fonction, land patterns IPC-7351, composants du langage, BOM xlsx, power plans,
agent (patch markdown).
"""

import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc import Component, IO, IOType, new_schematic  # noqa: E402
from pcbc.components.ics import MCU, Regulator  # noqa: E402
from pcbc.components.mechanical import MountingHole  # noqa: E402
from pcbc.components.passives import Resistor, Capacitor  # noqa: E402
from pcbc.board.landpattern import land_pattern, LAND_PATTERNS  # noqa: E402
from pcbc.core.xlsx import write_xlsx  # noqa: E402
from pcbc.board.core_schematic import power_plans  # noqa: E402
from pcbc.board.agent import extract_patch, apply_patch  # noqa: E402


class TestRunnerCacheByFunction(unittest.TestCase):
    """Cache par (stage, fonction) du runner : seule la fonction modifiée
    re-exécute (rapport CACHE/EXEC), via le vrai CLI `python -m pcbc`."""

    DESIGN = '''
import pcbc as ng
from pcbc import Component, IO, IOType, new_schematic, design, placement
import sub_b

@design
def my_design():
    sch = new_schematic("t")
    class R(Component):
        ref_prefix = "R"
        def __init__(self, a, b):
            super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                  IO("B", IOType.PASSIVE, number="2")])
            self.A, self.B = a, b
    R("IN", "OUT")

@placement
def p1():
    ng.board("board.json", width_mm=20, height_mm=10, layers=2)
    r = ng.current_schematic().find("R1")
    r.preplace(10, 5, footprint={"w_mm": 2, "h_mm": 1, "pads": [
        {"net": "IN", "x": -0.95, "y": 0, "size_mm": 0.8},
        {"net": "OUT", "x": 0.95, "y": 0, "size_mm": 0.8}]})
'''

    SUB_B = '''
import pcbc as ng
from pcbc import placement

@placement
def p2():
    pass  # consigne du sous-module
'''

    SUB_B_MODIFIED = SUB_B.replace("pass  # consigne du sous-module",
                                   "pass  # consigne modifiée")

    def _run_cli(self, work):
        import subprocess
        repo = os.path.join(os.path.dirname(__file__), "..")
        env = dict(os.environ, PYTHONPATH=repo)
        return subprocess.run(
            [sys.executable, "-m", "pcbc", "--debug", os.path.join(work, "design.py")],
            cwd=work, env=env, capture_output=True, text=True, timeout=120)

    def test_cache_par_fonction(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "design.py"), "w") as f:
                f.write(self.DESIGN)
            with open(os.path.join(d, "sub_b.py"), "w") as f:
                f.write(self.SUB_B)
            r1 = self._run_cli(d)
            self.assertEqual(r1.returncode, 0, r1.stderr[-1500:])
            self.assertIn("EXEC", r1.stdout)
            self.assertNotIn("CACHE", r1.stdout)
            # 2e run : tout en cache
            r2 = self._run_cli(d)
            self.assertIn("CACHE", r2.stdout)
            self.assertNotIn("EXEC", r2.stdout)
            # modifier seulement sub_b -> p2 re-exécute, p1 reste en cache
            with open(os.path.join(d, "sub_b.py"), "w") as f:
                f.write(self.SUB_B_MODIFIED)
            r3 = self._run_cli(d)
            self.assertEqual(r3.returncode, 0, r3.stderr[-1500:])
            lines = [l for l in r3.stdout.splitlines() if "p1" in l or "p2" in l]
            p1_line = next(l for l in lines if "p1" in l)
            p2_line = next(l for l in lines if "p2" in l)
            self.assertIn("CACHE", p1_line)
            self.assertIn("EXEC", p2_line)


class TestLandPatterns(unittest.TestCase):
    """Land patterns IPC-7351 générés dans le langage (ng.land_pattern)."""

    def test_0603_2pads(self):
        fp = land_pattern("0603", nets=["A", "B"])
        self.assertEqual(len(fp.pads), 2)
        # pad_x = body_w/2 + toe + heel = 0.8 + 0.35 + 0.15 = 1.30
        # pad_y = body_h + 2*side = 0.8 + 0.2 = 1.00, entraxe = pitch = 0.90
        p1 = fp.pads[0]
        self.assertAlmostEqual(p1["w_mm"], 1.30, places=6)
        self.assertAlmostEqual(p1["h_mm"], 1.00, places=6)
        self.assertAlmostEqual(fp.pads[0]["x"], -0.45, places=6)
        self.assertAlmostEqual(fp.pads[1]["x"], 0.45, places=6)
        self.assertEqual(fp.pads[0]["net"], "A")
        self.assertEqual(fp.pads[1]["net"], "B")

    def test_soic8_8pads_2rows(self):
        fp = land_pattern("SOIC-8")
        self.assertEqual(len(fp.pads), 8)
        ys = {round(p["y"], 3) for p in fp.pads}
        self.assertEqual(ys, {-1.905, 1.905})  # row_span 3.81

    def test_qfn16_thermal_pad(self):
        fp = land_pattern("QFN-16_3x3")
        self.assertEqual(len(fp.pads), 17)  # 16 pins + thermal
        thermal = [p for p in fp.pads if p.get("thermal") or (p["x"] == 0 and p["y"] == 0
                                                               and p.get("w_mm", 0) > 1)]
        self.assertTrue(thermal, "pad thermique central attendu")

    def test_unknown_package_raises(self):
        with self.assertRaises(ValueError):
            land_pattern("TQFP-999")

    def test_all_known_packages_build(self):
        for name in LAND_PATTERNS:
            with self.subTest(package=name):
                fp = land_pattern(name)
                self.assertGreater(len(fp.pads), 0)


class TestComponentsLangage(unittest.TestCase):
    """Composants du DSL : MCU, Regulator, MountingHole, passives."""

    def test_mcu_pins_and_prefix(self):
        m = MCU()
        self.assertEqual(m.ref_prefix, "U")
        names = [p.io.name for p in m.pins]
        self.assertEqual(names, ["VDD", "VSS"])
        self.assertEqual(m.pins[0].io.type, IOType.POWER)
        self.assertEqual(m.pins[1].io.type, IOType.GROUND)

    def test_regulator_pins(self):
        r = Regulator()
        self.assertEqual([p.io.name for p in r.pins], ["VIN", "GND", "VOUT"])

    def test_decoupling_creates_connected_capacitors(self):
        sch = new_schematic("t")
        m = MCU()
        sch.add(m)
        MCU.decoupling_alimentation(m)
        caps = [c for c in sch.components if isinstance(c, Capacitor)]
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].value, "100n")

    def test_resistor_prefix_and_pins(self):
        r = Resistor("IN", "OUT")
        self.assertEqual(r.ref_prefix, "R")
        self.assertEqual([p.io.number for p in r.pins], ["1", "2"])

    def test_mounting_hole_validation(self):
        with self.assertRaises(ValueError):
            MountingHole(diameter_mm=0)
        with self.assertRaises(ValueError):
            MountingHole(diameter_mm=3.2, pad_mm=3.0)  # pad <= drill
        h = MountingHole(diameter_mm=3.2, plated=True)
        self.assertEqual(h.ref_prefix, "H")
        self.assertTrue(h.mounted)
        self.assertEqual(len(h.pins), 1)  # pin MH
        h2 = MountingHole(diameter_mm=3.2, plated=False)
        self.assertFalse(h2.mounted)
        self.assertEqual(h2.pins, [])


class TestPowerPlans(unittest.TestCase):
    """power_plans : regroupe les nets d'alim par plan déclaré (set_power)."""

    def test_power_plans_grouping(self):
        sch = new_schematic("t")
        r = Resistor()
        sch.add(r)
        r.pin1 = "VCC"
        r.pin2 = "GND"
        r.pin1.set_power(5.0, plan="VCC_PLAN")
        r.pin2.set_power(0.0, plan="GND_PLAN")
        plans = power_plans(sch)
        self.assertEqual(plans, {"VCC_PLAN": {"VCC"}, "GND_PLAN": {"GND"}})

    def test_no_plan_no_entry(self):
        sch = new_schematic("t")
        r = Resistor()
        sch.add(r)
        r.pin1 = "A"
        r.pin2 = "B"
        self.assertEqual(power_plans(sch), {})


class TestXlsxBom(unittest.TestCase):
    """BOM xlsx écrit par pcbc (write_xlsx) : zip OOXML valide et lisible."""

    def test_xlsx_zip_valid_and_cells(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bom.xlsx")
            write_xlsx(path, ["Ref", "Value", "Footprint"],
                       [["R1", "10k", "0603"], ["C1", "100n", "0603"]])
            self.assertTrue(zipfile.is_zipfile(path))
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                self.assertIn("xl/worksheets/sheet1.xml", names)
                sheet = z.read("xl/worksheets/sheet1.xml").decode()
                self.assertIn("Ref", sheet)
                self.assertIn("R1", sheet)
                self.assertIn("10k", sheet)
                self.assertIn("C1", sheet)
                # 3 lignes (header + 2 composants)
                self.assertEqual(sheet.count("<row "), 3)

    def test_xlsx_escapes_xml(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bom.xlsx")
            write_xlsx(path, ["V"], [["<b>&\"x\""]])
            with zipfile.ZipFile(path) as z:
                sheet = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("&lt;b&gt;", sheet)
            self.assertNotIn("<b>", sheet)


class TestAgentPatch(unittest.TestCase):
    """Agent : extraction et application de patch markdown (hors LLM)."""

    def test_extract_patch_fenced_json(self):
        raw = 'Voici:\n```json\n{"ops": [{"op": "place", "ref": "R1", "x": 5, "y": 5}]}\n```'
        patch = extract_patch(raw)
        self.assertEqual(patch["ops"][0]["ref"], "R1")

    def test_extract_patch_no_json_raises(self):
        with self.assertRaises(ValueError):
            extract_patch("pas de JSON ici")

    def test_apply_patch_rejects_unknown_op(self):
        from pcbc.board import BoardState
        state = BoardState()
        state.set_board(40, 20, layers=2)
        with self.assertRaises(ValueError):
            apply_patch(state, "ng.fait_nimporte_quoi()")


if __name__ == "__main__":
    unittest.main()
