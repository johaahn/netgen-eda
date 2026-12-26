"""Validation de compatibilité des librairies écrites par ng.lib(...) avec les
outils KiCad existants sur la toile. Chaque backend est testé s'il est disponible,
sinon le test est skippé proprement :

1. kicad-library-tools (officiel KiCad, GitLab) : modules kicad_sym / kicad_mod,
   chemin indiqué par la variable d'environnement KICAD_LIBRARY_TOOLS ;
2. KiCadFiles (PyPI `kicadfiles`, github.com/Steffen-W/KiCadFiles) :
   KicadSymbolLib.from_file(...) / Footprint.from_file(...) avec round-trip ;
3. kiutils (PyPI `kiutils`) : SymbolLib().from_file(...) / Footprint().from_file(...).

Voir aussi tests/validate_with_kicad.sh pour kicad-cli (vrai KiCad headless).
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from netgen_eda.board import lib, footprint  # noqa: E402


def build_sample_lib(d):
    l = lib("mylib")
    l.add("Resistor0603", ref="R", value="Resistor",
          footprint="Resistor_SMD:R_0603_1608Metric",
          pins=[("1", "~", "passive"), ("2", "~", "passive")])
    l.add("MyConn", ref="J",
          pins=[("1", "SIG", "passive"), ("2", "GND", "power_in")],
          fp=footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6, drill_mm=1.0)
                        .pad("2", x=0, y=3, shape="rect", w_mm=2.0, h_mm=1.0))
    sym_path = os.path.join(d, "mylib.kicad_sym")
    pretty = os.path.join(d, "mylib.pretty")
    files = l.save(sym_path, pretty_dir=pretty)
    return sym_path, files


class TestKicadCompat(unittest.TestCase):
    def test_kicad_library_tools(self):
        """kicad-library-tools (gitlab.com/kicad/libraries/kicad-library-tools)."""
        root = os.environ.get("KICAD_LIBRARY_TOOLS")
        if not root or not os.path.isdir(root):
            self.skipTest("KICAD_LIBRARY_TOOLS non renseigné (clone de kicad-library-tools requis)")
        for sub in ("", "python"):
            p = os.path.join(root, sub)
            if os.path.exists(os.path.join(p, "kicad_sym.py")):
                sys.path.insert(0, p)
                break
        else:
            self.skipTest("kicad_sym.py introuvable dans KICAD_LIBRARY_TOOLS")
        try:
            import kicad_sym  # noqa: F401
            import kicad_mod  # noqa: F401
        except ImportError:
            self.skipTest("modules kicad_sym/kicad_mod non importables")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            # parse via le module officiel (API duck-typée selon version du dépôt)
            lib_obj = None
            for attr in ("KicadSymbolLib", "SymbolLib", "Lib"):
                cls = getattr(kicad_sym, attr, None)
                if cls is not None and hasattr(cls, "from_file"):
                    lib_obj = cls.from_file(sym_path)
                    break
            if lib_obj is None and hasattr(kicad_sym, "parse"):
                lib_obj = kicad_sym.parse(open(sym_path, encoding="utf-8").read())
            self.assertIsNotNone(lib_obj, "aucune API de parse trouvée dans kicad_sym")
            mod_path = os.path.join(d, "mylib.pretty", "MyConn.kicad_mod")
            fp_obj = None
            for attr in ("Footprint", "KicadFootprint"):
                cls = getattr(kicad_mod, attr, None)
                if cls is not None and hasattr(cls, "from_file"):
                    fp_obj = cls.from_file(mod_path)
                    break
            if fp_obj is None and hasattr(kicad_mod, "parse"):
                fp_obj = kicad_mod.parse(open(mod_path, encoding="utf-8").read())
            self.assertIsNotNone(fp_obj)

    def test_kicadfiles_roundtrip(self):
        """KiCadFiles (PyPI kicadfiles) : KicadSymbolLib.from_file + round-trip."""
        try:
            from kicadfiles import KicadSymbolLib, Footprint
        except ImportError:
            self.skipTest("pip install kicadfiles requis (github.com/Steffen-W/KiCadFiles)")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            sym = KicadSymbolLib.from_file(sym_path)
            names = [getattr(s, "name", "") for s in getattr(sym, "symbols", [])]
            self.assertIn("Resistor0603", names)
            self.assertIn("MyConn", names)
            # round-trip : save_to_file puis relecture
            out = os.path.join(d, "out.kicad_sym")
            sym.save_to_file(out)
            sym2 = KicadSymbolLib.from_file(out)
            self.assertEqual(len(sym2.symbols), len(sym.symbols))
            fp = Footprint.from_file(os.path.join(d, "mylib.pretty", "MyConn.kicad_mod"))
            self.assertEqual(len(fp.pads), 2)

    def test_kiutils_roundtrip(self):
        """kiutils (PyPI kiutils) : SymbolLib/Footprint from_file + to_file."""
        try:
            from kiutils.symbol import SymbolLib
            from kiutils.footprint import Footprint
        except ImportError:
            self.skipTest("pip install kiutils requis")
        with tempfile.TemporaryDirectory() as d:
            sym_path, files = build_sample_lib(d)
            sym = SymbolLib().from_file(sym_path)
            self.assertGreaterEqual(len(sym.symbols), 2)
            fp = Footprint().from_file(os.path.join(d, "mylib.pretty", "MyConn.kicad_mod"))
            self.assertEqual(len(fp.pads), 2)


if __name__ == "__main__":
    unittest.main()
