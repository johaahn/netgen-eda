from netgen_eda import display, new_schematic, write_netlist

from userlib.connectors import Alim2P, BNC
from userlib.ics import ADA4004_2
from userlib.parts import Capacitor0603, Resistor0603

new_schematic("filtre_actif_ada4004")

J1 = BNC(role="input")
J2 = BNC(role="output")
J3 = Alim2P()
J3.pin1.set_power(5.0, plan="main")
J3.pin2.set_power(0.0)

U1 = ADA4004_2()
ADA4004_2.decoupling_alimentation(U1)
U1.VCC = J3.pin1
U1.VSS = J3.pin2

R1 = Resistor0603(value="10k", tol="1%")
C1 = Capacitor0603(value="100n", tol="10%", vrating="50V")
R2 = Resistor0603(value="15k", tol="1%")
C2 = Capacitor0603(value="1n", tol="5%", vrating="50V")

J1.signal = C1.pin1
C1.pin2 = U1.IN1P
R1.pin1 = U1.IN1P
R1.pin2 = J3.pin2
U1.IN1M = U1.OUT1

R2.pin1 = U1.OUT1
R2.pin2 = U1.IN2P
C2.pin1 = U1.IN2P
C2.pin2 = J3.pin2
U1.IN2M = U1.OUT2

U1.OUT2 = J2.signal
J1.shield = J3.pin2
J2.shield = J3.pin2

display()
write_netlist("filtre_actif_ada4004.net")
