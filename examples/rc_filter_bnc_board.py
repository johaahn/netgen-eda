"""Filtre RC BNC : schéma -> netlist -> carte (contexte courant) -> routage -> DRC
-> Gerber, en un seul script. Les nets/composants manipulés sont les objets de la
netlist (PinRef/Net/Component), pas des strings.

Lancer depuis examples/ :  PYTHONPATH=.. python rc_filter_bnc_board.py
Ou par étages :  PYTHONPATH=.. python -m pcbc rc_filter_bnc_board.py
"""

from netgen_eda import board, new_schematic, write_netlist
import netgen_eda as ng
from pcbc import design, placement, routing

from userlib.connectors import BNC
from userlib.parts import Capacitor0603_100n, Resistor0603_10k

J1 = J2 = R1 = C1 = gnd = None


@design
def bnc_design():
    global J1, J2, R1, C1, gnd
    sch = new_schematic("rc_filter_bnc")
    J1 = BNC(role="input")
    J2 = BNC(role="output")
    R1 = Resistor0603_10k(value="10k")
    C1 = Capacitor0603_100n(value="100n")

    gnd = sch.net("GND")                 # rail de masse = objet Net
    J1.signal = R1.pin1                  # connexions par broches (objets PinRef)
    R1.pin2 = J2.signal
    C1.pin1 = R1.pin2
    C1.pin2 = gnd
    J1.shield = gnd
    J2.shield = gnd

    write_netlist("rc_filter_bnc.net")   # netlist générée avant toute la carte


@placement
def bnc_placement():
    board("rc_filter_bnc_board.json", width_mm=50, height_mm=30)

    # empreintes géométriques : les pads référencent les broches (PinRef) du schéma
    bnc_in_fp = {"w_mm": 8, "h_mm": 8, "pads": [
        {"net": J1.signal, "x": 0, "y": -3, "size_mm": 1.6},
        {"net": J1.shield, "x": 0, "y": 3, "size_mm": 1.6},
    ]}
    bnc_out_fp = {"w_mm": 8, "h_mm": 8, "pads": [
        {"net": J2.signal, "x": 0, "y": -3, "size_mm": 1.6},
        {"net": J2.shield, "x": 0, "y": 3, "size_mm": 1.6},
    ]}
    r_fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"net": R1.pin1, "x": -0.95, "y": 0, "size_mm": 0.8},
        {"net": R1.pin2, "x": 0.95, "y": 0, "size_mm": 0.8},
    ]}
    c_fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"net": C1.pin1, "x": -0.95, "y": 0, "size_mm": 0.8},
        {"net": C1.pin2, "x": 0.95, "y": 0, "size_mm": 0.8},
    ]}

    # options par net, passés comme objets
    ng.net_options(J1.signal, width_mm=0.3, length_group="BUS")
    ng.net_options(R1.pin2,   width_mm=0.3, length_group="BUS")
    ng.net_options(gnd, plane="AGND", layer="bottom")

    # connecteurs fixés (objets Component), le reste en placement automatique
    ng.preplace(J1, 5, 15, footprint=bnc_in_fp)
    ng.preplace(J2, 45, 15, footprint=bnc_out_fp)
    ng.auto_place(footprints={R1: r_fp, C1: c_fp})

    # vias de descente des pads GND vers le plan AGND (calculés depuis le placement)
    from netgen_eda.board.drc import _pad_positions
    gnd_vias = [
        {"x": pad["x"], "y": pad["y"], "drill_mm": 0.3, "pad_mm": 0.6}
        for ref, entry in ng.current_board().state.data["placement"].items()
        for pad in _pad_positions(ref, entry) if pad["net"] == gnd.name
    ]
    ng.route_net(gnd, vias=gnd_vias)


@routing
def bnc_routing():
    ng.route_all(grid_mm=0.5)
    # length matching du groupe BUS : allonge le net le plus court (trombone)
    from netgen_eda.board import add_trombone, net_length_mm
    state = ng.current_board().state
    bus = state.data["rules"]["length_groups"][0]
    lengths = {n: net_length_mm(state, n) for n in bus["nets"]}
    shortest = min(lengths, key=lengths.get)
    if lengths[max(lengths, key=lengths.get)] - lengths[shortest] > bus["tolerance_mm"]:
        add_trombone(state, shortest, lengths[max(lengths, key=lengths.get)] - lengths[shortest])
    violations = ng.check()
    for v in violations:
        print("DRC:", v.rule, v.message)
    errors = [v for v in violations if v.severity == "error"]

    if not errors:
        ng.checkpoint("routed_v1")
        ng.gerber("gerber/")
        ng.save()
        print("OK: netlist + gerber générés")


def main():
    bnc_design()
    bnc_placement()
    bnc_routing()


if __name__ == "__main__":
    main()
