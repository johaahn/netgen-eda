import os

import netgen_eda as ng
from netgen_eda import Component, IO, IOType, new_schematic
from pcbc import design, placement, routing

STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pcbc_demo_state.json")


@design
def demo_schematic():
    sch = new_schematic("pcbc_demo")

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
    R1 = R("IN", "OUT")


@placement
def demo_board():
    ng.board(STATE, width_mm=20, height_mm=10, layers=2)

    def rfp(a, b):
        return {"w_mm": 2, "h_mm": 1, "pads": [
            {"net": a, "x": -0.95, "y": 0, "size_mm": 0.8},
            {"net": b, "x": 0.95, "y": 0, "size_mm": 0.8},
        ]}

    jfp = lambda net: {"w_mm": 2, "h_mm": 2,
                        "pads": [{"net": net, "x": 0, "y": 0, "size_mm": 1.2}]}
    ng.preplace("J1", 2, 5, footprint=jfp("IN"))
    ng.preplace("R1", 10, 5, footprint=rfp("IN", "OUT"))
    ng.preplace("J2", 18, 5, footprint=jfp("OUT"))


@routing
def demo_route():
    ng.route_all(grid_mm=0.5)


if __name__ == "__main__":
    demo_schematic()
    demo_board()
    demo_route()
