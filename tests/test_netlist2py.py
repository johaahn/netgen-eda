"""Test e2e de tools/netlist2py.py :
  essai d'origine (stm32_led_matrix_kicadlib, footprints depuis la lib KiCad)
  -> netlist KiCad classic -> netlist2py -> script Python genere
  -> build_schematic() reconstruit un schema equivalent (meme connectivite)
  -> footprints resolus depuis la meme librairie.

Si l'extension native pcbc_rust est disponible, le script genere est execute
en entier et on exige 100% placed / 100% routed. Sinon (pas de build Rust),
cette partie est skippee.
"""

import importlib.util
import os
import py_compile
import sys
import tempfile
import types
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))

# --- stub de l'extension native si absente (sandbox sans build Rust) ---
try:
    import pcbc_rust  # noqa: F401
    HAS_NATIVE_RUST = True
except ImportError:
    HAS_NATIVE_RUST = False
    _m = types.ModuleType("pcbc_rust")

    def _unavailable(*a, **k):
        raise RuntimeError("pcbc_rust natif absent (pas de build Rust dans ce sandbox)")

    for _fn in ("auto_place", "astar_route", "drc_check", "route", "unroute", "ripup"):
        setattr(_m, _fn, _unavailable)
    sys.modules["pcbc_rust"] = _m

import netlist2py  # noqa: E402

NETLIST = os.path.join(REPO, "examples", "stm32_led_matrix_8x8_kicadlib.net")
FP_LIB = os.path.join(REPO, "examples", "kicad-footprints")
POWER = ["J1.A4=VBUS:5.0", "J1.A1=GND:0.0", "U1.3=V3V3:3.3"]


def net_partition(packages, nets):
    """connectivite : ensemble de frozensets de (ref, pin), sans le net /NC."""
    parts = []
    for name, pins in nets:
        if name.upper() in ("/NC", "NC", ""):
            continue
        parts.append(frozenset(pins))
    return set(parts)


class TestNetlist2Py(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packages, cls.nets = netlist2py.parse_netlist(NETLIST)
        cls.tmp = tempfile.mkdtemp(prefix="netlist2py_")
        cls.gen_path = os.path.join(cls.tmp, "gen_design.py")
        code = netlist2py.generate(cls.packages, cls.nets,
                                   "stm32_led_matrix_8x8_kicadlib",
                                   FP_LIB, POWER, (160.0, 130.0), 0.5)
        with open(cls.gen_path, "w", encoding="utf-8") as f:
            f.write(code)

    def test_parse_classic_netlist(self):
        self.assertEqual(len(self.packages), 142)
        refs = {p[2] for p in self.packages}
        self.assertIn("J1", refs)
        self.assertIn("LED64", refs)
        self.assertGreater(len(self.nets), 70)

    def test_generated_code_compiles(self):
        py_compile.compile(self.gen_path, doraise=True)

    def test_generated_schematic_matches_netlist(self):
        spec = importlib.util.spec_from_file_location("gen_design", self.gen_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sch = mod.build_schematic()

        # memes designators
        gen_refs = {c.designator for c in sch.components}
        orig_refs = {p[2] for p in self.packages}
        self.assertEqual(gen_refs, orig_refs)

        # $PACKAGES identique : meme footprint par refdes
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            text = sch.netlist("kicad")
        g_packages, g_nets = netlist2py.parse_net_classic(text)
        pkg_orig = {ref: fp for _lc, fp, ref, _nc in self.packages}
        pkg_gen = {ref: fp for _lc, fp, ref, _nc in g_packages}
        self.assertEqual(pkg_orig, pkg_gen)

        # meme connectivite (partition des pins par net)
        self.assertEqual(net_partition(self.packages, self.nets),
                         net_partition(g_packages, g_nets))

    def test_footprints_resolved_from_kicad_lib(self):
        spec = importlib.util.spec_from_file_location("gen_design_fp", self.gen_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sch = mod.build_schematic()
        import pcbc as ng
        b = ng.board(os.path.join(self.tmp, "b.json"), width_mm=160, height_mm=130)
        for c in sch.components:
            fp = b._footprint_for(c, None)
            self.assertTrue(fp and fp.get("pads"), f"pas de footprint lib pour {c.designator}")
        # le footprint de J1 vient du .kicad_mod de la lib (5 pads A1..A7)
        j1 = next(c for c in sch.components if c.designator == "J1")
        fp = b._footprint_for(j1, None)
        self.assertEqual({p["number"] for p in fp["pads"]}, {"A1", "A4", "A5", "A6", "A7"})

    def test_placement_100_and_drc_clean(self):
        """Le design genere se place a 100% (grille deterministe, pur Python)
        avec 0 erreur DRC de placement (pas de routage dans ce test)."""
        spec = importlib.util.spec_from_file_location("gen_design_place", self.gen_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sch = mod.build_schematic()
        import math
        import pcbc as ng
        b = ng.board(os.path.join(self.tmp, "place.json"), width_mm=160, height_mm=130)
        comps = list(sch.components)
        anchors = [c for c in comps if (c.designator or "")[0] in "JMH"]
        rest = [c for c in comps if c not in anchors]
        for a in anchors:
            ng.preplace(a, x=6, y=65, angle=90)
        cols = max(1, int(math.sqrt(len(rest) * 160 / 130)))
        for i, c in enumerate(rest):
            ng.place(c, 12 + (i % cols) * (140 / max(cols - 1, 1)), 10 + (i // cols) * 12)
        state = ng.current_board().state
        placed = len(state.data["placement"])
        self.assertEqual(placed, len(sch.components),
                         f"placement incomplet: {placed}/{len(sch.components)}")
        for e in state.data["placement"].values():
            for p in (e.get("footprint") or {}).get("pads", []):
                if p.get("drill_mm") is None:
                    p["drill_mm"] = 0.0
        # DRC de placement (gate bloquant avant routage) : 0 erreur attendue
        errors = b.check_placement()
        self.assertEqual(errors, [], f"erreurs DRC placement: {errors[:5]}")

    @unittest.skipUnless(HAS_NATIVE_RUST, "extension pcbc_rust native requise (build Rust)")
    def test_full_place_route_100(self):
        spec = importlib.util.spec_from_file_location("gen_design_full", self.gen_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rc = mod.main()
        self.assertEqual(rc, 0, "placement/routage non a 100% ou erreurs DRC")


if __name__ == "__main__":
    unittest.main()
