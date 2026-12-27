"""Démo e2e simple du routeur : 2 résistances + 1 capa sur une carte 4 couches,
un net doit contourner un obstacle (mur) et un autre sauter de couche (via).
Lancer depuis examples/ :  PYTHONPATH=.. python simple_routing_demo.py
Ou par étages :  PYTHONPATH=.. python -m pcbc simple_routing_demo.py
Affiche le routage net par net + le DRC final (0 erreur attendu).
"""
from netgen_eda import new_schematic, write_netlist, Component, IO, IOType
import netgen_eda as ng
from pcbc import design, placement, routing


@design
def demo_design():
    sch = new_schematic("simple_routing_demo")

    class R(Component):
        ref_prefix = "R"
        def __init__(self, a, b):
            super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                  IO("B", IOType.PASSIVE, number="2")])
            self.A = a
            self.B = b

    class J(Component):
        ref_prefix = "J"
        def __init__(self, a):
            super().__init__(ios=[IO("A", IOType.PASSIVE, number="1")])
            self.A = a

    J1 = J("IN")
    J2 = J("OUT")
    R1 = R("IN", "MID")
    R2 = R("MID", "OUT")
    write_netlist("simple_routing_demo.net")


@placement
def demo_placement():
    ng.board("simple_routing_demo_board.json", width_mm=40, height_mm=20, layers=4)

    def rfp(a, b):
        return {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": a, "x": -0.95, "y": 0, "size_mm": 0.8},
            {"net": b, "x": 0.95, "y": 0, "size_mm": 0.8},
        ]}
    jfp = lambda net: {"w_mm": 2, "h_mm": 2, "pads": [{"net": net, "x": 0, "y": 0, "size_mm": 1.2}]}
    ng.preplace("J1", 2, 10, footprint=jfp("IN"))
    ng.preplace("R1", 8, 10, footprint=rfp("IN", "MID"))
    ng.preplace("R2", 32, 10, footprint=rfp("MID", "OUT"))
    ng.preplace("J2", 38, 10, footprint=jfp("OUT"))
    # obstacle : un mur vertical au milieu sur L1 et L4 -> OUT doit passer par via
    ng.route_net("BLK", segments=[{"from": [20, 0], "to": [20, 20], "layer": "L1", "width_mm": 0.2},
                                 {"from": [20, 0], "to": [20, 20], "layer": "L4", "width_mm": 0.2}])


@routing
def demo_routing():
    res = ng.route_all(grid_mm=0.5)
    print("route_all:", {k: v for k, v in res.items() if not k.startswith("_")})
    viol = ng.check()
    errors = [v for v in viol if v.severity == "error"]
    print("DRC: %d erreur(s)" % len(errors))
    for v in errors[:10]:
        print("  ", v.severity, v.rule, v.net, v.message[:80])
    assert not errors, "le demo e2e doit finir sans erreur DRC"
    print("OK: demo e2e sans erreur")


def main():
    demo_design()
    demo_placement()
    demo_routing()


if __name__ == "__main__":
    main()
