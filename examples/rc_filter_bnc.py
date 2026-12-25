from netgen_eda import display, new_schematic, write_netlist

from userlib.connectors import BNC
from userlib.parts import Capacitor0603_100n, Resistor0603_10k

new_schematic("rc_filter_bnc")

J1 = BNC(role="input")
J2 = BNC(role="output")
R1 = Resistor0603_10k(value="10k")
C1 = Capacitor0603_100n(value="100n")

J1.signal = R1.pin1
R1.pin2 = J2.signal
C1.pin1 = R1.pin2
C1.pin2 = "GND"
J1.shield = "GND"
J2.shield = "GND"

display()
write_netlist("rc_filter_bnc.net")
