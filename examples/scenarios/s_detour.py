"""Scénario : détour vs ligne droite."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, scenario
from pcbc import routing
from netgen_eda.board import connect_net
from netgen_eda.board.drc import _pad_positions, net_length_mm


@routing
def s_detour():
    st = two_pads(60, 30)
    st.route_net("BLK", segments=[{"from": [10, 0], "to": [10, 20], "layer": "top", "width_mm": 0.2},
                                   {"from": [50, 10], "to": [50, 30], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    pads = [p for ref, e in st.data["placement"].items() for p in _pad_positions(ref, e) if p["net"] == "SIG"]
    straight = math.hypot(pads[0]["x"] - pads[1]["x"], pads[0]["y"] - pads[1]["y"])
    assert net_length_mm(st, "SIG") >= straight - 1e-6
    return st


def main():
    scenario("détour vs ligne droite", s_detour)


if __name__ == "__main__":
    main()
