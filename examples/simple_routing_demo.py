"""Demo e2e simple of router : 2 resistances + 1 capa on a board 4 layers,
a net doit contourner a obstacle (mur) and a other sauter of layer (via).
Run from examples/ :  PYTHONPATH=.. python simple_routing_demo.py
Or by stages :  PYTHONPATH=.. python -m pcbc simple_routing_demo.py
Prints routing net by net + the DRC final (0 error attendu).
"""
from pcbc import new_schematic, write_netlist, Component, IO, IOType
import pcbc as ng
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
    # obstacle : a mur vertical in the middle on L1 and L4 -> OUT doit happen by via
    ng.route_net("BLK", segments=[{"from": [20, 0], "to": [20, 20], "layer": "L1", "width_mm": 0.2},
                                 {"from": [20, 0], "to": [20, 20], "layer": "L4", "width_mm": 0.2}])


@routing
def demo_routing():
    res = ng.route_all(grid_mm=0.5)
    print("route_all:", {k: v for k, v in res.items() if not k.startswith("_")})
    viol = ng.check()
    errors = [v for v in viol if v.severity == "error"]
    print("DRC: %d error(s)" % len(errors))
    for v in errors[:10]:
        print("  ", v.severity, v.rule, v.net, v.message[:80])
    assert not errors, "the demo e2e doit finish without error DRC"
    print("OK: demo e2e without error")


def main():
    demo_design()
    demo_placement()
    demo_routing()


if __name__ == "__main__":
    main()
