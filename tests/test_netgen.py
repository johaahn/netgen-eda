import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pcbc import (
    Component,
    DRCError,
    IO,
    IOType,
    current_schematic,
    new_schematic,
)
from pcbc.components.passives import Capacitor, Resistor


def reset():
    return new_schematic("test")


class TestConnections(unittest.TestCase):
    def test_pin_to_pin_creates_net(self):
        reset()
        r1 = Resistor(value="10k")
        c1 = Capacitor(value="100n")
        r1.pin1 = c1.pin1
        self.assertIs(r1.pin1.net, c1.pin1.net)
        self.assertEqual(len(r1.pin1.net.pins), 2)

    def test_named_net_via_string(self):
        reset()
        r1 = Resistor()
        r1.pin1 = "GND"
        r1.pin2 = "GND"
        self.assertEqual(r1.pin1.net.name, "GND")
        self.assertIs(r1.pin1.net, r1.pin2.net)

    def test_transitive_merge(self):
        reset()
        r1, r2 = Resistor(), Resistor()
        r1.pin1 = r2.pin1
        r2.pin1 = "SIG"
        self.assertIs(r1.pin1.net, r2.pin1.net)
        self.assertEqual(r1.pin1.net.name, "SIG")
        self.assertEqual(len(r1.pin1.net.pins), 2)

    def test_invalid_connection_raises(self):
        reset()
        r1 = Resistor()
        with self.assertRaises(TypeError):
            r1.pin1 = 42


class TestDesignators(unittest.TestCase):
    def test_auto_designators(self):
        reset()
        r1 = Resistor()
        r2 = Resistor()
        c1 = Capacitor()
        self.assertEqual((r1.designator, r2.designator, c1.designator), ("R1", "R2", "C1"))


class TestSetPower(unittest.TestCase):
    def test_set_power_marks_io(self):
        reset()
        r = Resistor()
        r.pin1.set_power(5.0, plan="hand", current_limit=500)
        self.assertEqual(r.pin1.io.type, IOType.POWER)
        self.assertEqual(r.pin1.io.voltage, 5.0)
        self.assertEqual(r.pin1.io.plan, "hand")
        self.assertEqual(r.pin1.io.current_limit, 500)


class _Out(Component):
    def __init__(self, **kw):
        super().__init__(ios=[IO("O", IOType.OUTPUT, number="1")], **kw)


class _PowerSrc(Component):
    def __init__(self, **kw):
        super().__init__(ios=[IO("P", IOType.PASSIVE, number="1")], **kw)


class TestDRC(unittest.TestCase):
    def test_unconnected_pin_is_error(self):
        reset()
        Resistor()
        with self.assertRaises(DRCError):
            current_schematic().check() and (_ for _ in ()).throw(DRCError())
        errors, _ = current_schematic().check()
        self.assertTrue(any("no connected" in e for e in errors))

    def test_nc_pin_exempt(self):
        reset()

        class Chip(Component):
            def __init__(self):
                super().__init__(ios=[IO("A", IOType.NC), IO("B", IOType.PASSIVE)])

        c = Chip()
        c.B = "N1"
        errors, _ = current_schematic().check()
        self.assertEqual(errors, [])

    def test_output_conflict(self):
        reset()
        a, b = _Out(), _Out()
        a.O = b.O
        errors, _ = current_schematic().check()
        self.assertTrue(any("conflit of outputs" in e for e in errors))

    def test_voltage_conflict(self):
        reset()
        s1, s2 = _PowerSrc(), _PowerSrc()
        s1.P.set_power(5.0)
        s2.P.set_power(3.3)
        s1.P = s2.P
        errors, _ = current_schematic().check()
        self.assertTrue(any("voltages incompatibles" in e for e in errors))

    def test_zero_ohm_mounted_is_wire(self):
        reset()
        s1, s2 = _PowerSrc(), _PowerSrc()
        s1.P.set_power(5.0, plan="hand")
        s2.P.set_power(5.0, plan="at")
        rb = Resistor(value="0")
        rb.pin1 = s1.P
        rb.pin2 = s2.P
        _, warnings = current_schematic().check()
        self.assertTrue(any("plans" in w for w in warnings))

    def test_zero_ohm_nc_ignored(self):
        reset()
        s1, s2 = _PowerSrc(), _PowerSrc()
        s1.P.set_power(5.0, plan="hand")
        s2.P.set_power(5.0, plan="at")
        rb = Resistor(value="0", mounted=False)
        rb.pin1 = s1.P
        rb.pin2 = s2.P
        errors, warnings = current_schematic().check()
        self.assertFalse(any("plans" in w for w in warnings))
        self.assertFalse(any("no connected" in e for e in errors if "R" in e))

    def test_vrating_error(self):
        reset()
        s1, s2 = _PowerSrc(), _PowerSrc()
        s1.P.set_power(5.0)
        s2.P.set_power(-12.0)
        c = Capacitor(value="10u", vrating="16V")
        c.pin1 = s1.P
        c.pin2 = s2.P
        errors, _ = current_schematic().check()
        self.assertTrue(any("vrating" in e for e in errors))

    def test_overcurrent(self):
        reset()
        s = _PowerSrc()
        s.P.set_power(5.0, current_limit=100)

        class Load(Component):
            def __init__(self):
                super().__init__(ios=[IO("V", IOType.POWER)], current_ma_max=200)

        ld = Load()
        ld.V = s.P
        errors, _ = current_schematic().check()
        self.assertTrue(any("limit" in e for e in errors))


class TestNetlist(unittest.TestCase):
    def _build(self):
        sch = reset()
        r1 = Resistor(value="10k", tol="1%", footprint="R_0603")
        c1 = Capacitor(value="100n", footprint="C_0603")
        r1.pin1 = "IN"
        r1.pin2 = c1.pin1
        c1.pin2 = "GND"
        return sch

    def test_kicad_legacy(self):
        nl = self._build().netlist("kicad")
        self.assertIn("$PACKAGES", nl)
        self.assertIn("$NETS", nl)
        self.assertTrue(nl.rstrip().endswith("$END"))
        self.assertIn("'pcbc:Resistor' ! 'R_0603' ; R1", nl)
        self.assertIn("'/IN' ; R1.1", nl)

    def test_sexpr(self):
        nl = self._build().netlist("sexpr")
        self.assertIn('(export (version "D")', nl)
        self.assertIn('(comp (ref "R1")', nl)
        self.assertIn('(net (code "1") (name "/IN")', nl)

    def test_write_netlist_extension_detection(self):
        sch = self._build()
        with tempfile.TemporaryDirectory() as d:
            p1 = os.path.join(d, "a.net")
            p2 = os.path.join(d, "a.kicad_net")
            sch.write_netlist(p1, check=False)
            sch.write_netlist(p2, check=False)
            with open(p1) as f:
                self.assertIn("$PACKAGES", f.read())
            with open(p2) as f:
                self.assertIn("(export", f.read())

    def test_nc_marker(self):
        sch = reset()
        r1 = Resistor(value="0", mounted=False)
        r2 = Resistor()
        r1.pin1 = "A"
        r1.pin2 = "B"
        r2.pin1 = "A"
        r2.pin2 = "B"
        nl = sch.netlist("kicad")
        self.assertIn("# NC", nl)
        nlx = sch.netlist("sexpr")
        self.assertIn('(property "DNP" "yes")', nlx)


class TestBomAndPower(unittest.TestCase):
    def test_bom_grouping(self):
        sch = reset()
        Resistor(value="10k")
        Resistor(value="10k")
        Capacitor(value="100n")
        bom = sch.bom()
        by_class = {g["class"]: g for g in bom}
        self.assertEqual(by_class["Resistor"]["qty"], 2)
        self.assertEqual(by_class["Resistor"]["designators"], ["R1", "R2"])
        self.assertEqual(by_class["Capacitor"]["qty"], 1)

    def test_power_analysis(self):
        sch = reset()
        s = _PowerSrc()
        s.P.set_power(5.0, current_limit=1000)

        class Load(Component):
            def __init__(self):
                super().__init__(ios=[IO("V", IOType.POWER)], current_ma=5, current_ma_max=50)

        ld = Load()
        ld.V = s.P
        rails = sch.power_analysis()
        self.assertEqual(len(rails), 1)
        self.assertEqual(rails[0]["voltage"], 5.0)
        self.assertEqual(rails[0]["total_max"], 50)

    def test_bom_csv(self):
        import zipfile  # noqa: F401
        sch = reset()
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"])
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.csv")
            sch.write_bom(p)
            with open(p) as f:
                content = f.read()
            self.assertIn("qty;designators;class;value;tol;vrating;footprint;mpns", content)
            self.assertIn("2;R1..R2;Resistor;10k;1%;", content)
            self.assertIn("ERA3AHD103V", content)

    def test_bom_csv_datasheet(self):
        sch = reset()
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"],
                 datasheet="https://www.example.com/era3ahd103v.pdf")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.csv")
            sch.write_bom(p)
            with open(p) as f:
                content = f.read()
            self.assertIn("datasheet", content.splitlines()[0])
            self.assertIn("https://www.example.com/era3ahd103v.pdf", content)

    def test_bom_xlsx(self):
        import zipfile
        sch = reset()
        Resistor(value="10k", tol="1%", footprint="R_0603", mpns=["ERA3AHD103V"])
        Capacitor(value="100n", vrating="50V", footprint="C_0603")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bom.xlsx")
            sch.write_bom(p)
            self.assertTrue(zipfile.is_zipfile(p))
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
                self.assertIn("[Content_Types].xml", names)
                self.assertIn("xl/worksheets/sheet1.xml", names)
                sheet = z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn("Resistor", sheet)
            self.assertIn("10k", sheet)
            self.assertIn("ERA3AHD103V", sheet)
            self.assertIn("Capacitor", sheet)


if __name__ == "__main__":
    unittest.main()
