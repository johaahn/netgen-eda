"""Scénario : net perpendiculaire entre les pads."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, clean, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_perpendicular():
    st = two_pads()
    st.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 12], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)
    return st


def main():
    scenario("net perpendiculaire entre", s_perpendicular)


if __name__ == "__main__":
    main()
