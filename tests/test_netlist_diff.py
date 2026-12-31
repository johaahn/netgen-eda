import contextlib
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import netlist_diff as nd

LEGACY_OLD = """$PACKAGES
'lib:Resistor' ! 'R_0603' ; R1
'lib:Cap' ! 'C_0603' ; C1

$NETS
'/VCC' ; U1.1  U2.1
'/SIG' ; U1.11  U1.2  R1.1
'/OLD' ; R1.2  C1.1
'/N10' ; U2.10
'/N2' ; U2.2
$END
"""

LEGACY_NEW = """$PACKAGES
'lib:Resistor' ! 'R_0603' ; R1
'lib:Cap' ! 'C_0603' ; C1

$NETS
'/VCC' ; U1.1  U2.1
'/SIG' ; U1.10  U1.2  R1.1
'/NEW' ; U2.3
'/N10' ; U2.10
'/N2' ; U2.2
$END
"""

SEXPR = """(export (version "D")
  (components
    (comp (ref "U1") (value "MCU") (footprint "lib:QFP"))
  )
  (nets
    (net (code "1") (name "/A") (node (ref "U1") (pin "2")) (node (ref "U1") (pin "11")))
    (net (code "2") (name "/B") (node (ref "U1") (pin "1")))
  )
)
"""


class TestParse(unittest.TestCase):
    def test_parse_legacy(self):
        nets = nd.parse_netlist(LEGACY_OLD)
        self.assertEqual(set(nets), {"/VCC", "/SIG", "/OLD", "/N10", "/N2"})
        self.assertEqual(nets["/SIG"], frozenset({"U1.11", "U1.2", "R1.1"}))

    def test_parse_sexpr(self):
        nets = nd.parse_netlist(SEXPR)
        self.assertEqual(nets["/A"], frozenset({"U1.2", "U1.11"}))
        self.assertEqual(nets["/B"], frozenset({"U1.1"}))

    def test_parse_empty(self):
        self.assertEqual(nd.parse_netlist(""), {})


class TestDiff(unittest.TestCase):
    def setUp(self):
        self.old = nd.parse_netlist(LEGACY_OLD)
        self.new = nd.parse_netlist(LEGACY_NEW)
        self.out = nd.diff(self.old, self.new)
        self.lines = {l[3:].split("  ")[0]: l for l in self.out.splitlines()}

    def test_added_net(self):
        self.assertEqual(self.lines["/NEW"], "++ /NEW  U2.3")

    def test_removed_net(self):
        self.assertEqual(self.lines["/OLD"], "-- /OLD  C1.1  R1.2")

    def test_changed_net_grouped_marks(self):
        # uniquement les différences, groupées + d'abord puis -
        self.assertEqual(self.lines["/SIG"], "== /SIG  +U1.10  -U1.11")

    def test_unchanged_net(self):
        self.assertEqual(self.lines["/VCC"], "   /VCC  U1.1  U2.1")

    def test_natural_sort_nets(self):
        names = [l[3:].split("  ")[0] for l in self.out.splitlines()]
        self.assertLess(names.index("/N2"), names.index("/N10"))

    def test_natural_sort_pins(self):
        # /SIG inchangé dans new contient U1.2 et U1.10 : 2 avant 10
        old = {"/N": frozenset({"U1.11", "U1.2"})}
        out = nd.diff(old, old)
        self.assertEqual(out, "   /N  U1.2  U1.11")

    def test_changes_only_hides_unchanged(self):
        out = nd.diff(self.old, self.new, changes_only=True)
        self.assertNotIn("/VCC", out)
        self.assertIn("++ /NEW", out)
        self.assertIn("-- /OLD", out)
        self.assertIn("== /SIG", out)

    def test_single_file_all_added(self):
        out = nd.diff({}, self.new)
        for line in out.splitlines():
            self.assertTrue(line.startswith("++ "), line)

    def test_identical_no_marks(self):
        out = nd.diff(self.old, self.old, changes_only=True)
        self.assertEqual(out, "")


class TestCli(unittest.TestCase):
    def test_cli_two_files(self):
        with tempfile.TemporaryDirectory() as d:
            old_p = os.path.join(d, "old.net")
            new_p = os.path.join(d, "new.net")
            with open(old_p, "w") as f:
                f.write(LEGACY_OLD)
            with open(new_p, "w") as f:
                f.write(LEGACY_NEW)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = nd.main([old_p, new_p, "-c"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("== /SIG  +U1.10  -U1.11", out)
            self.assertNotIn("/VCC", out)

    def test_cli_one_file_sexpr(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "new.kicad_net")
            with open(p, "w") as f:
                f.write(SEXPR)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = nd.main([p])
            self.assertEqual(rc, 0)
            out = buf.getvalue().splitlines()
            self.assertEqual(out, ["++ /A  U1.2  U1.11", "++ /B  U1.1"])


if __name__ == "__main__":
    unittest.main()
